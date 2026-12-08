import io
import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
from unittest.mock import Mock, patch

from scripts.docker_publish import (
    IMAGES,
    Registry,
    changed_paths,
    eligible,
    plan_images,
    promotion_command,
    publish,
    validate_tag_source,
)


class PublishPlannerTests(unittest.TestCase):
    SOURCE = "a" * 40
    REQUIRED = {
        "API contract", "Backend tests", "Frontend unit tests",
        "Frontend typecheck and build", "Mocked Chromium end-to-end",
        "Docker Compose smoke",
    }

    def attrs(self, **updates):
        return dict(repository="bashbers/minilog", event="push", branch="master",
                    sha=self.SOURCE, conclusion="success",
                    workflow_path=".github/workflows/verify.yml",
                    required_jobs=self.REQUIRED, successful_jobs=self.REQUIRED) | updates

    def test_bootstrap_publishes_both_images(self):
        self.assertEqual(plan_images({}, None, None), {"frontend": "bootstrap", "backend": "bootstrap"})

    def test_frontend_change_does_not_retag_backend(self):
        self.assertEqual(plan_images({"frontend": ["frontend/src/App.tsx"]}, "b" * 40, "c" * 40),
                         {"frontend": "image input changed"})

    def test_backend_change_does_not_retag_frontend(self):
        self.assertEqual(plan_images({"backend": ["backend/src/minilog/main.py"]}, "b" * 40, "c" * 40),
                         {"backend": "image input changed"})

    def test_shared_release_input_affects_both(self):
        changes = {name: ["docker-compose.images.yml"] for name in IMAGES}
        self.assertEqual(plan_images(changes, "b" * 40, "c" * 40),
                         {name: "shared input changed" for name in IMAGES})

    def test_docs_only_change_skips_both(self):
        changes = {name: ["docs/DEPLOYMENT.md"] for name in IMAGES}
        self.assertEqual(plan_images(changes, "b" * 40, "c" * 40), {})

    def test_partial_run_retry_uses_each_image_last_source(self):
        # Frontend latest advanced; backend latest remains at its old source.
        changes = {"backend": ["backend/src/minilog/main.py"]}
        self.assertEqual(plan_images(changes, "d" * 40, "c" * 40),
                         {"backend": "image input changed"})
        # Unchanged image may have a different source/digest; do not assume common SHA.
        self.assertEqual(plan_images({"frontend": [], "backend": ["backend/src/minilog/main.py"]},
                                     "d" * 40, "e" * 40),
                         {"backend": "image input changed"})

    def test_eligibility_fails_closed_for_untrusted_sources_and_missing_jobs(self):
        self.assertTrue(eligible(**self.attrs()))
        for field, value in (("repository", "attacker/minilog"), ("event", "pull_request"),
                             ("branch", "feature"), ("conclusion", "failure"),
                             ("workflow_path", "other.yml"), ("sha", "bad")):
            with self.subTest(field=field):
                self.assertFalse(eligible(**self.attrs(**{field: value})))
        self.assertFalse(eligible(**self.attrs(successful_jobs=self.REQUIRED - {"Docker Compose smoke"})))

    def test_change_detection_captures_git_args_and_propagates_failures(self):
        runner = Mock(side_effect=[Mock(stdout=""), Mock(stdout="backend/src/minilog/main.py\n")])
        source, candidate = "b" * 40, "c" * 40
        self.assertEqual(changed_paths(source, candidate, runner), ["backend/src/minilog/main.py"])
        self.assertEqual(runner.call_args_list[0].args[0], ["git", "merge-base", "--is-ancestor", source, candidate])
        self.assertEqual(runner.call_args_list[1].args[0], ["git", "diff", "--name-only", f"{source}...{candidate}"])
        runner.side_effect = subprocess.CalledProcessError(128, ["git", "merge-base"], stderr="not ancestor")
        with self.assertRaises(subprocess.CalledProcessError):
            changed_paths(source, candidate, runner)
        runner.reset_mock()
        with self.assertRaisesRegex(ValueError, "full commit SHA"):
            changed_paths("invalid", candidate, runner)
        runner.assert_not_called()

    def test_existing_sha_tag_is_verified_and_conflict_rejected(self):
        self.assertTrue(validate_tag_source(self.SOURCE, self.SOURCE))
        with self.assertRaisesRegex(ValueError, "different source"):
            validate_tag_source(self.SOURCE, "b" * 40)
        with self.assertRaisesRegex(ValueError, "not current master"):
            validate_tag_source(self.SOURCE, self.SOURCE, current_master="b" * 40)

    def test_promotion_preserves_single_manifest_and_index_shapes(self):
        image = "docker.io/scraplab/minilog-frontend"
        digest = "sha256:" + "6" * 64
        media_types = (
            "application/vnd.oci.image.manifest.v1+json",
            "application/vnd.oci.image.index.v1+json",
        )
        for media_type in media_types:
            with self.subTest(media_type=media_type):
                command = promotion_command(image, digest, media_type)
                self.assertIn("--prefer-index=false", command)
                self.assertEqual(command[-1], f"{image}@{digest}")
        with self.assertRaisesRegex(ValueError, "unsupported"):
            promotion_command(image, digest, "text/plain")

    def test_registry_distinguishes_404_from_auth_and_transport_failures(self):
        registry = object.__new__(Registry)
        registry.repository = "scraplab/minilog-frontend"
        registry.token = "fixture-token"

        class Response:
            headers = {"Docker-Content-Digest": "sha256:" + "1" * 64,
                       "Content-Type": "application/vnd.oci.image.index.v1+json"}
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return json.dumps({"manifests": [{"platform": {"os": "linux", "architecture": "amd64"}}]}).encode()

        registry.opener = lambda *args, **kwargs: Response()
        index_manifest = registry.manifest("latest")
        self.assertEqual(index_manifest["digest"], "sha256:" + "1" * 64)
        self.assertEqual(index_manifest["platforms"], [{"os": "linux", "architecture": "amd64"}])
        Response.headers = {"Docker-Content-Digest": "sha256:" + "2" * 64,
                            "Content-Type": "application/vnd.oci.image.manifest.v1+json"}
        Response.read = lambda self: json.dumps({"config": {}, "layers": []}).encode()
        single_manifest = registry.manifest("sha-tag")
        self.assertEqual(single_manifest["content_type"], "application/vnd.oci.image.manifest.v1+json")
        self.assertEqual(single_manifest["platforms"], [])
        def missing(*args, **kwargs):
            raise urllib.error.HTTPError("url", 404, "missing", {}, io.BytesIO())
        registry.opener = missing
        self.assertIsNone(registry.manifest("sha-" + self.SOURCE))
        def forbidden(*args, **kwargs):
            raise urllib.error.HTTPError("url", 403, "denied", {}, io.BytesIO())
        registry.opener = forbidden
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            registry.manifest("latest")
        def network(*args, **kwargs):
            raise urllib.error.URLError("offline")
        registry.opener = network
        with self.assertRaisesRegex(RuntimeError, "network error"):
            registry.manifest("latest")

    def test_successful_publication_summary_records_trusted_workflow_eligibility(self):
        digests = {name: "sha256:" + ("1" if name == "frontend" else "2") * 64 for name in IMAGES}
        registry_state = {name: {"latest": None, "sha-tag": None} for name in IMAGES}
        calls = []

        class FixtureRegistry:
            def __init__(self, name, username, password):
                self.name = name.split("/")[-1].removeprefix("minilog-")
            def manifest(self, ref):
                value = registry_state[self.name]["latest" if ref == "latest" else "sha-tag"]
                return {"digest": value, "content_type": "application/vnd.oci.image.index.v1+json"} if value else None

        def runner(args, **kwargs):
            calls.append(args)
            if args[:4] == ["git", "merge-base", "--is-ancestor"]:
                return Mock(stdout="")
            if args[:3] == ["git", "diff", "--name-only"]:
                return Mock(stdout="")
            if args[:3] == ["gh", "api", "repos/bashbers/minilog/commits/master"]:
                return Mock(stdout=self.SOURCE)
            if args[:3] == ["docker", "buildx", "build"]:
                name = "frontend" if "frontend" in args[-1] else "backend"
                registry_state[name]["sha-tag"] = digests[name]
                return Mock(stdout="")
            if args[:4] == ["docker", "buildx", "imagetools", "create"]:
                image_ref = args[-1]
                name = "frontend" if "frontend" in image_ref else "backend"
                registry_state[name]["latest"] = digests[name]
                return Mock(stdout="")
            if args[:3] == ["docker", "image", "inspect"]:
                if "--format" in args and "revision" in args[-1]:
                    return Mock(stdout=self.SOURCE)
                if "--format" in args:
                    return Mock(stdout="linux/amd64")
            return Mock(stdout="")

        with patch.dict(os.environ, {"DOCKERHUB_USERNAME": "fixture", "DOCKERHUB_TOKEN": "not-logged"}):
            with tempfile.TemporaryDirectory() as temp:
                output = os.path.join(temp, "images.tsv")
                summary = os.path.join(temp, "summary.md")
                report = publish(sha=self.SOURCE, current_master=self.SOURCE, sources={},
                                 registry_factory=FixtureRegistry, runner=runner,
                                 summary_path=summary, output_path=output, eligibility=self.attrs())
                with open(output, encoding="utf-8") as file:
                    rows = file.read().splitlines()
                with open(summary, encoding="utf-8") as file:
                    summary_text = file.read()
        self.assertIn(
            "Eligibility: trusted `bashbers/minilog` `push` on `master`; Verify workflow "
            "`.github/workflows/verify.yml` conclusion `success`; required jobs succeeded:",
            summary_text,
        )
        for job in sorted(self.REQUIRED):
            self.assertIn(f"`{job}`", summary_text)
        self.assertEqual(set(report["plan"]), {"frontend", "backend"})
        self.assertEqual(len(rows), 2)
        builds = [call for call in calls if call[:3] == ["docker", "buildx", "build"]]
        self.assertEqual(len(builds), 2)
        self.assertTrue(all("--platform" in cmd and "linux/amd64" in cmd for cmd in builds))
        promotions = [call for call in calls if call[:4] == ["docker", "buildx", "imagetools", "create"]]
        self.assertEqual(len(promotions), 2)
        for promotion in promotions:
            index = calls.index(promotion)
            self.assertEqual(calls[index - 1][:3], ["gh", "api", "repos/bashbers/minilog/commits/master"])
        self.assertTrue(all(any("@sha256:" in arg for arg in call) for call in calls if call[:2] == ["docker", "pull"]))

    def test_existing_immutable_tag_is_reused_by_digest_without_rebuilding(self):
        digest = "sha256:" + "3" * 64
        old_digest = "sha256:" + "4" * 64
        state = {"frontend": {"latest": old_digest, "sha-tag": digest},
                 "backend": {"latest": old_digest, "sha-tag": None}}
        calls = []

        class ExistingRegistry:
            def __init__(self, repository, *args):
                self.name = repository.split("/")[-1].removeprefix("minilog-")
            def manifest(self, ref):
                value = state[self.name]["latest" if ref == "latest" else "sha-tag"]
                return {"digest": value, "content_type": "application/vnd.oci.image.index.v1+json"} if value else None

        def runner(args, **kwargs):
            calls.append(args)
            if args[:4] == ["git", "merge-base", "--is-ancestor"]:
                return Mock(stdout="")
            if args[:3] == ["git", "diff", "--name-only"]:
                return Mock(stdout="frontend/src/App.tsx\n" if args[3].startswith("b") else "")
            if args[:3] == ["gh", "api", "repos/bashbers/minilog/commits/master"]:
                return Mock(stdout=self.SOURCE)
            if args[:3] == ["docker", "image", "inspect"]:
                if "revision" in args[-1]:
                    return Mock(stdout="b" * 40 if any(old_digest in arg for arg in args) else self.SOURCE)
                return Mock(stdout="linux/amd64")
            if args[:4] == ["docker", "buildx", "imagetools", "create"]:
                image = args[-2]
                name = "frontend" if "frontend" in image else "backend"
                state[name]["latest"] = digest
            return Mock(stdout="")

        with patch.dict(os.environ, {"DOCKERHUB_USERNAME": "fixture", "DOCKERHUB_TOKEN": "not-logged"}):
            with tempfile.TemporaryDirectory() as temp:
                report = publish(sha=self.SOURCE, current_master=self.SOURCE, sources={},
                                 registry_factory=ExistingRegistry, runner=runner,
                                 output_path=os.path.join(temp, "images.tsv"), eligibility=self.attrs())
        self.assertEqual(report["images"]["frontend"]["decision"], "reused existing immutable tag", report)
        self.assertFalse(any(call[:3] == ["docker", "buildx", "build"] for call in calls))
        self.assertTrue(any(f"docker.io/scraplab/minilog-frontend@{digest}" in call for call in calls))

    def test_workflow_invokes_image_smoke_script_through_bash(self):
        import pathlib
        import re
        workflow = (pathlib.Path(__file__).parents[1] / ".github" / "workflows" /
                    "publish-dockerhub.yml").read_text(encoding="utf-8")
        command = re.search(
            r"(?m)^\s+run: (.*smoke_images\.sh /tmp/published-images\.tsv)$", workflow
        )
        self.assertIsNotNone(command, "workflow must retain the published-image smoke step")
        self.assertEqual(command.group(1), "bash scripts/smoke_images.sh /tmp/published-images.tsv")

    def test_failed_image_smoke_logs_and_always_removes_disposable_volume(self):
        import pathlib
        script = pathlib.Path(__file__).parents[1] / "scripts" / "smoke_images.sh"
        with tempfile.TemporaryDirectory() as temp:
            fake_bin = os.path.join(temp, "bin")
            os.makedirs(fake_bin)
            calls_path = os.path.join(temp, "docker-calls")
            env_file = os.path.join(temp, "github-env")
            docker = os.path.join(fake_bin, "docker")
            with open(docker, "w", encoding="utf-8") as file:
                file.write('''#!/bin/sh
printf '%s\\n' "$*" >> "$DOCKER_CALLS"
case "$*" in
  *"config --format json"*) python3 -c 'import json,os; print(json.dumps({"services":{"api":{"image":os.environ["MINILOG_BACKEND_IMAGE"],"expose":["8000"]},"web":{"image":os.environ["MINILOG_FRONTEND_IMAGE"]}},"volumes":{"minilog-data":{"name":"fixture-volume"}}}))' ;;
  *" up "*) exit 31 ;;
esac
''')
            os.chmod(docker, 0o755)
            digest_front = "sha256:" + "4" * 64
            digest_back = "sha256:" + "5" * 64
            image_file = os.path.join(temp, "images.tsv")
            with open(image_file, "w", encoding="utf-8") as file:
                file.write(f"frontend\tdocker.io/scraplab/minilog-frontend\t{digest_front}\n")
                file.write(f"backend\tdocker.io/scraplab/minilog-backend\t{digest_back}\n")
            env = os.environ | {"PATH": fake_bin + os.pathsep + os.environ["PATH"],
                                "DOCKER_CALLS": calls_path, "GITHUB_ENV": env_file,
                                "GITHUB_RUN_ID": "fixture"}
            result = subprocess.run(["bash", str(script), image_file], env=env,
                                    capture_output=True, text=True, timeout=30)
            with open(calls_path, encoding="utf-8") as file:
                calls = file.read()
            with open(env_file, encoding="utf-8") as file:
                github_env = file.read()
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertIn("logs --no-color", calls)
        self.assertIn("down --volumes --remove-orphans", calls, f"stdout={result.stdout}; stderr={result.stderr}; calls={calls}")
        self.assertIn(f"MINILOG_FRONTEND_IMAGE=docker.io/scraplab/minilog-frontend@{digest_front}", github_env)
        self.assertIn(f"MINILOG_BACKEND_IMAGE=docker.io/scraplab/minilog-backend@{digest_back}", github_env)

    def test_overtaken_master_after_build_prevents_latest_promotion(self):
        digest = "sha256:" + "7" * 64
        state = {"frontend": {"latest": None, "sha-tag": digest},
                 "backend": {"latest": None, "sha-tag": None}}
        calls = []
        class StaleRegistry:
            def __init__(self, repository, *args):
                self.name = repository.split("/")[-1].removeprefix("minilog-")
            def manifest(self, ref):
                value = state[self.name]["latest" if ref == "latest" else "sha-tag"]
                return {"digest": value, "content_type": "application/vnd.oci.image.manifest.v1+json"} if value else None
        def runner(args, **kwargs):
            calls.append(args)
            if args[:3] == ["gh", "api", "repos/bashbers/minilog/commits/master"]:
                return Mock(stdout="b" * 40)
            if args[:3] == ["docker", "image", "inspect"]:
                if "revision" in args[-1]: return Mock(stdout=self.SOURCE)
                return Mock(stdout="linux/amd64")
            return Mock(stdout="")
        with patch.dict(os.environ, {"DOCKERHUB_USERNAME": "fixture", "DOCKERHUB_TOKEN": "not-logged"}):
            with tempfile.TemporaryDirectory() as temp:
                with self.assertRaisesRegex(ValueError, "not current master"):
                    publish(sha=self.SOURCE, current_master=self.SOURCE, sources={},
                            registry_factory=StaleRegistry, runner=runner,
                            output_path=os.path.join(temp, "images.tsv"), eligibility=self.attrs())
        self.assertFalse(any(call[:4] == ["docker", "buildx", "imagetools", "create"] for call in calls))

    def test_failed_build_propagates_and_never_promotes_latest(self):
        class EmptyRegistry:
            def __init__(self, *args): pass
            def manifest(self, ref): return None
        calls = []
        def runner(args, **kwargs):
            calls.append(args)
            if args[:3] == ["docker", "buildx", "build"]:
                raise subprocess.CalledProcessError(1, args, stderr="build failed")
            return Mock(stdout="")
        with patch.dict(os.environ, {"DOCKERHUB_USERNAME": "fixture", "DOCKERHUB_TOKEN": "not-logged"}):
            with self.assertRaises(subprocess.CalledProcessError):
                publish(sha=self.SOURCE, current_master=self.SOURCE, sources={},
                        registry_factory=EmptyRegistry, runner=runner,
                        eligibility=self.attrs())
        self.assertFalse(any(call[:4] == ["docker", "buildx", "imagetools", "create"] for call in calls))


if __name__ == "__main__":
    unittest.main()
