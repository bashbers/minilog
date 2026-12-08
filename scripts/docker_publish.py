"""Fail-closed control plane for publishing verified Minilog images."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping

IMAGES = {
    "frontend": ("docker.io/scraplab/minilog-frontend", "frontend"),
    "backend": ("docker.io/scraplab/minilog-backend", "backend"),
}
FRONTEND_PREFIXES = ("frontend/",)
BACKEND_PREFIXES = ("backend/",)
SHARED_PREFIXES = (".github/workflows/", "scripts/", "docker-compose", "Makefile")
HEX_SHA = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))


def eligible(*, repository: str, event: str, branch: str, sha: str,
             conclusion: str, workflow_path: str, required_jobs: Iterable[str],
             successful_jobs: Iterable[str]) -> bool:
    """Fail closed on any untrusted workflow_run attribute or missing job."""
    if (repository != "bashbers/minilog" or event != "push" or branch != "master"
            or conclusion != "success" or workflow_path != ".github/workflows/verify.yml"
            or not HEX_SHA.fullmatch(sha)):
        return False
    return set(required_jobs) == set(successful_jobs)


def changed_paths(source: str, candidate: str,
                  runner: Callable = subprocess.run) -> list[str]:
    if not HEX_SHA.fullmatch(source) or not HEX_SHA.fullmatch(candidate):
        raise ValueError("published source revision is not a full commit SHA")
    runner(["git", "merge-base", "--is-ancestor", source, candidate], check=True,
           capture_output=True, text=True)
    return runner(["git", "diff", "--name-only", f"{source}...{candidate}"], check=True,
                  capture_output=True, text=True).stdout.splitlines()


def plan_images(changes_since: Mapping[str, Iterable[str]], frontend_revision: str | None,
                backend_revision: str | None) -> dict[str, str]:
    """Select images from their own last-published source, including bootstrap."""
    plan: dict[str, str] = {}
    for image, revision, prefixes in (
        ("frontend", frontend_revision, FRONTEND_PREFIXES),
        ("backend", backend_revision, BACKEND_PREFIXES),
    ):
        paths = tuple(changes_since.get(image, ()))
        shared = any(path.startswith(SHARED_PREFIXES) for path in paths)
        if revision is None:
            plan[image] = "bootstrap"
        elif shared:
            plan[image] = "shared input changed"
        elif any(path.startswith(prefixes) for path in paths):
            plan[image] = "image input changed"
    return plan


def validate_tag_source(expected_revision: str, tag_revision: str | None,
                        *, current_master: str | None = None) -> bool:
    if current_master is not None and current_master != expected_revision:
        raise ValueError("candidate is not current master")
    if tag_revision is not None and tag_revision != expected_revision:
        raise ValueError("immutable SHA tag already identifies a different source")
    return tag_revision == expected_revision


class Registry:
    """Docker Hub manifest reader; only an actual HTTP 404 means tag absent."""

    def __init__(self, repository: str, username: str, password: str, opener=urllib.request.urlopen):
        self.repository = repository
        self.opener = opener
        query = urllib.parse.urlencode({
            "service": "registry.docker.io",
            "scope": f"repository:{repository}:pull,push",
        })
        credentials = urllib.request.Request(
            f"https://auth.docker.io/token?{query}",
            headers={"Authorization": "Basic " + __import__("base64").b64encode(
                f"{username}:{password}".encode()).decode()},
        )
        with opener(credentials, timeout=30) as response:
            token_payload = json.loads(response.read())
        self.token = token_payload.get("token") or token_payload["access_token"]

    def manifest(self, reference: str) -> dict | None:
        request = urllib.request.Request(
            f"https://registry-1.docker.io/v2/{self.repository}/manifests/{reference}",
            method="GET", headers={"Authorization": f"Bearer {self.token}", "Accept": ACCEPT},
        )
        try:
            with self.opener(request, timeout=30) as response:
                digest = response.headers.get("Docker-Content-Digest", "")
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip()
                if not DIGEST.fullmatch(digest):
                    raise RuntimeError("Registry response omitted a valid manifest digest")
                if content_type not in {
                    "application/vnd.oci.image.index.v1+json",
                    "application/vnd.docker.distribution.manifest.list.v2+json",
                    "application/vnd.oci.image.manifest.v1+json",
                    "application/vnd.docker.distribution.manifest.v2+json",
                }:
                    raise RuntimeError("Registry returned an unsupported manifest media type")
                manifest = json.loads(response.read() or b"{}")
                platforms = [item.get("platform", {}) for item in manifest.get("manifests", [])]
                if content_type in {"application/vnd.oci.image.index.v1+json",
                                    "application/vnd.docker.distribution.manifest.list.v2+json"}:
                    if not platforms or any((item.get("os"), item.get("architecture")) != ("linux", "amd64")
                                            for item in platforms):
                        raise RuntimeError("Registry index must contain linux/amd64 only")
                return {"digest": digest, "content_type": content_type, "platforms": platforms}
        except urllib.error.HTTPError as error:
            status = error.code
            error.close()
            if status == 404:
                return None
            raise RuntimeError(f"Registry manifest lookup failed with HTTP {status}") from error
        except urllib.error.URLError as error:
            raise RuntimeError("Registry manifest lookup failed due to network error") from error


def promotion_command(image: str, digest: str, content_type: str) -> list[str]:
    """Promote the exact registry representation without synthesizing an index."""
    if content_type not in {
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    }:
        raise ValueError("unsupported registry manifest media type")
    return ["docker", "buildx", "imagetools", "create", "--prefer-index=false",
            "--tag", f"{image}:latest", f"{image}@{digest}"]


def _run(command: list[str], *, runner: Callable = subprocess.run, input_text: str | None = None):
    result = runner(command, check=True, capture_output=True, text=True, input=input_text)
    return result.stdout.strip()


def publish(*, sha: str, current_master: str, sources: dict[str, str | None],
            registry_factory=Registry, runner: Callable = subprocess.run,
            summary_path: str | None = None, output_path: str = "/tmp/published-images.tsv",
            eligibility: dict | None = None) -> dict:
    """Build/reuse SHA tags, promote latest only while source remains master."""
    if not HEX_SHA.fullmatch(sha) or current_master != sha:
        raise ValueError("candidate is not current master")
    if eligibility is None or not eligible(**eligibility):
        raise ValueError("workflow_run is not eligible for Docker Hub publication")
    username, password = os.environ["DOCKERHUB_USERNAME"], os.environ["DOCKERHUB_TOKEN"]
    registries = {name: registry_factory(image.removeprefix("docker.io/"), username, password)
                  for name, (image, _) in IMAGES.items()}
    latest_manifests = {name: registries[name].manifest("latest") for name in IMAGES}
    sources = dict(sources)
    for name, (image, _) in IMAGES.items():
        latest = latest_manifests[name]
        if latest:
            _run(["docker", "pull", f"{image}@{latest['digest']}"], runner=runner)
            revision = _run(["docker", "image", "inspect", f"{image}@{latest['digest']}",
                             "--format", '{{ index .Config.Labels "org.opencontainers.image.revision" }}'], runner=runner)
            if not HEX_SHA.fullmatch(revision):
                raise RuntimeError(f"Missing source revision label on {image}@{latest['digest']}")
            sources[name] = revision
        else:
            sources[name] = None
    changes: dict[str, list[str]] = {}
    for image, revision in sources.items():
        if revision is not None:
            if not HEX_SHA.fullmatch(revision):
                raise ValueError(f"{image} published source label is not a full commit SHA")
            runner(["git", "merge-base", "--is-ancestor", revision, sha], check=True,
                   capture_output=True, text=True)
            runner(["git", "merge-base", "--is-ancestor", revision, current_master], check=True,
                   capture_output=True, text=True)
            changes[image] = changed_paths(revision, sha, runner=runner)
    plan = plan_images(changes, sources.get("frontend"), sources.get("backend"))
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as summary:
            summary.write("### Docker Hub publication report\n\n")
            summary.write(f"Verified source: `{sha}`\n\n")
            summary.write(
                f"Eligibility: trusted `{eligibility['repository']}` `{eligibility['event']}` "
                f"on `{eligibility['branch']}`; Verify workflow `{eligibility['workflow_path']}` "
                f"conclusion `{eligibility['conclusion']}`; required jobs succeeded: "
                f"{', '.join(f'`{job}`' for job in sorted(eligibility['required_jobs']))}.\n\n"
            )
            summary.write("Planner decisions (computed from each image's latest published source):\n\n")
            for name in IMAGES:
                summary.write(f"- {name}: {plan.get(name, 'skipped; inputs unchanged')}\n")
            summary.write("\n")
    records: dict[str, dict] = {}
    for name, (image, context) in IMAGES.items():
        registry = registries[name]
        latest = latest_manifests[name]
        tag = f"sha-{sha}"
        existing = registry.manifest(tag)
        if name in plan:
            if existing:
                _run(["docker", "pull", f"{image}@{existing['digest']}"], runner=runner)
                label = _run(["docker", "image", "inspect", f"{image}@{existing['digest']}",
                              "--format", '{{ index .Config.Labels "org.opencontainers.image.revision" }}'], runner=runner)
                validate_tag_source(sha, label)
                digest = existing["digest"]
                immutable_manifest = existing
                decision = "reused existing immutable tag"
            else:
                _run(["docker", "buildx", "build", "--platform", "linux/amd64",
                      "--provenance=false",
                      "--label", f"org.opencontainers.image.revision={sha}",
                      "--tag", f"{image}:{tag}", "--push", context], runner=runner)
                built = registry.manifest(tag)
                if not built:
                    raise RuntimeError(f"Registry read-back missing {image}:{tag} after push")
                _run(["docker", "pull", f"{image}@{built['digest']}"], runner=runner)
                label = _run(["docker", "image", "inspect", f"{image}@{built['digest']}",
                              "--format", '{{ index .Config.Labels "org.opencontainers.image.revision" }}'], runner=runner)
                validate_tag_source(sha, label)
                digest = built["digest"]
                immutable_manifest = built
                decision = plan[name]
            current = _run(["gh", "api", "repos/bashbers/minilog/commits/master", "--jq", ".sha"], runner=runner)
            validate_tag_source(sha, sha, current_master=current)
            _run(promotion_command(image, digest, immutable_manifest["content_type"]), runner=runner)
            latest = registry.manifest("latest")
            if (not latest or latest["digest"] != digest or
                    latest["content_type"] != immutable_manifest["content_type"]):
                raise RuntimeError(f"Latest manifest read-back mismatch for {image}")
        else:
            if not latest:
                raise RuntimeError(f"No latest image found for unchanged {image}; publication cannot smoke")
            digest = latest["digest"]
            _run(["docker", "pull", f"{image}@{digest}"], runner=runner)
            label = _run(["docker", "image", "inspect", f"{image}@{digest}", "--format",
                          '{{ index .Config.Labels "org.opencontainers.image.revision" }}'], runner=runner)
            if not HEX_SHA.fullmatch(label):
                raise RuntimeError(f"Missing source revision label on {image}@{digest}")
            decision = "unchanged; retaining latest digest"
        _run(["docker", "pull", f"{image}@{digest}"], runner=runner)
        platform = _run(["docker", "image", "inspect", f"{image}@{digest}", "--format",
                         "{{.Os}}/{{.Architecture}}"], runner=runner)
        if platform != "linux/amd64":
            raise RuntimeError(f"Expected linux/amd64 for {image}, got {platform}")
        records[name] = {"image": image, "digest": digest, "platform": platform,
                         "source": label, "decision": decision}
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as summary:
                summary.write(f"- Verified {name}: `{image}@{digest}` ({platform}; "
                              f"{decision}; source `{label}`)\n")
    with open(output_path, "w", encoding="utf-8") as output:
        for name, record in records.items():
            output.write(f"{name}\t{record['image']}\t{record['digest']}\n")
    report = {"source": sha, "plan": plan, "images": records}
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sha", required=True)
    parser.add_argument("--current-master", required=True)
    parser.add_argument("--frontend-source")
    parser.add_argument("--backend-source")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--event", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--conclusion", required=True)
    parser.add_argument("--workflow-path", required=True)
    parser.add_argument("--successful-jobs", required=True)
    parser.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"))
    parser.add_argument("--output", default="/tmp/published-images.tsv")
    args = parser.parse_args()
    report = publish(sha=args.sha, current_master=args.current_master,
                     sources={"frontend": args.frontend_source or None,
                              "backend": args.backend_source or None},
                     summary_path=args.summary, output_path=args.output,
                     eligibility={
                         "repository": args.repository, "event": args.event,
                         "branch": args.branch, "sha": args.sha,
                         "conclusion": args.conclusion, "workflow_path": args.workflow_path,
                         "required_jobs": ("API contract", "Backend tests", "Frontend unit tests",
                                           "Frontend typecheck and build", "Mocked Chromium end-to-end",
                                           "Docker Compose smoke"),
                         "successful_jobs": json.loads(args.successful_jobs),
                     })
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
