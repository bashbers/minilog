import pathlib
import unittest


ROOT = pathlib.Path(__file__).parents[1]


class DeploymentDocumentationTests(unittest.TestCase):
    def test_published_image_compose_requires_explicit_published_images(self):
        compose = (ROOT / "docker-compose.images.yml").read_text(encoding="utf-8")
        env = (ROOT / ".env.example").read_text(encoding="utf-8")
        for selector in ("MINILOG_BACKEND_IMAGE", "MINILOG_FRONTEND_IMAGE"):
            self.assertIn(f"${{{selector}:?Set {selector} to an explicit tag or digest}}", compose)
            suffix = "backend" if selector == "MINILOG_BACKEND_IMAGE" else "frontend"
            self.assertIn(f"{selector}=docker.io/scraplab/minilog-{suffix}:latest", env)
        self.assertNotIn("build:", compose)
        self.assertIn("minilog-data:/data", compose)

    def test_image_deployment_is_discoverable_with_exact_compose_file(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        deployment = (ROOT / "docs/DEPLOYMENT.md").read_text(encoding="utf-8")
        command = "docker compose -f docker-compose.images.yml"
        self.assertIn(command, readme)
        self.assertIn(command, deployment)
        self.assertIn("docker-compose.yml", deployment)
        self.assertIn("docker-compose.images.yml", deployment)

    def test_publisher_sha_tag_format_and_upgrade_preserves_state(self):
        publisher = (ROOT / "scripts/docker_publish.py").read_text(encoding="utf-8")
        deployment = (ROOT / "docs/DEPLOYMENT.md").read_text(encoding="utf-8")
        self.assertIn('tag = f"sha-{sha}"', publisher)
        self.assertIn('HEX_SHA = re.compile(r"^[0-9a-f]{40}$")', publisher)
        self.assertIn("sha-<full-source-SHA>", deployment)
        self.assertIn("full 40-character lowercase commit SHA", deployment)
        self.assertIn("same `.env` and Compose project", deployment)
        self.assertIn("never run `down --volumes`", deployment)
        self.assertIn("minilog-data", deployment)

    def test_repository_workflow_guard_links_actionable_delivery_checklist(self):
        guard = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        checklist = (ROOT / "docs/DELIVERY.md").read_text(encoding="utf-8")
        self.assertIn("Dashboard/native local-only defaults are not owner authorization", guard)
        self.assertIn("Orchestrator verify the downstream task graph", guard)
        self.assertIn("fetch and pin live `origin/master`", guard)
        self.assertIn("same worktree", guard)
        self.assertIn("`cicd` verifies the exact PR head", guard)
        self.assertIn("only the Orchestrator merges", guard)
        self.assertIn("Implementation Done is not delivered", guard)
        self.assertIn("docs/DELIVERY.md", guard)
        self.assertIn("Task/scope", checklist)
        self.assertIn("owner-authorized task", checklist)
        self.assertIn("local-only", checklist)
        self.assertIn("credentials", guard)
        for checklist_item in ("Base/head", "Review", "Approval", "PR", "Checks", "Merge", "Default health", "Missing downstream graph", "Stale base"):
            with self.subTest(checklist_item=checklist_item):
                self.assertIn(checklist_item, checklist)


if __name__ == "__main__":
    unittest.main()
