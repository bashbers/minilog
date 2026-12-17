import pathlib
import re
import subprocess
import sys
import unittest


ROOT = pathlib.Path(__file__).parents[1]
VERIFY = ROOT / ".github/workflows/verify.yml"


class DeliveryWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = VERIFY.read_text(encoding="utf-8")
        cls.delivery = (ROOT / "docs/DELIVERY.md").read_text(encoding="utf-8")
        cls.agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")

    def test_verify_covers_pull_requests_and_master_pushes_only(self):
        self.assertRegex(self.workflow, r"(?ms)^on:\n  push:\n    branches:\n      - master\n  pull_request:\n")
        self.assertNotRegex(self.workflow, r"(?ms)^  push:\s*(?:\n\s+branches:\n\s+- \*|\n\s+branches-ignore:)")

    def test_all_existing_required_job_names_and_ids_are_stable(self):
        expected = {
            "contract": "API contract",
            "backend": "Backend tests",
            "frontend-unit": "Frontend unit tests",
            "frontend-build": "Frontend typecheck and build",
            "frontend-e2e": "Mocked Chromium end-to-end",
            "docker-compose-smoke": "Docker Compose smoke",
            "docker-publish-planner": "Docker publish planner tests",
        }
        for job, display_name in expected.items():
            with self.subTest(job=job):
                self.assertRegex(self.workflow, rf"(?m)^  {re.escape(job)}:\n    name: {re.escape(display_name)}$")

    def test_verify_is_read_only_secret_free_and_keeps_all_validations(self):
        self.assertIn("permissions:\n  contents: read", self.workflow)
        self.assertNotRegex(self.workflow, r"(?i)secrets\.|DOCKERHUB_(?:TOKEN|USERNAME)|\bGH_TOKEN\b|permissions:\n\s+contents:\s+write")
        for marker in ("make contract", "make backend-test", "make frontend-test", "make frontend-e2e",
                       "docker compose build api", "docker compose build web", "frontend/scripts/compose-smoke.sh",
                       "tests.test_docker_publish tests.test_deployment_docs"):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.workflow)

    def test_frontend_typecheck_and_production_build_each_run_once(self):
        section = self.workflow.split("  frontend-build:\n", 1)[1].split("\n  frontend-e2e:\n", 1)[0]
        self.assertEqual(len(re.findall(r"(?m)^      - name: Run typecheck\b", section)), 1)
        self.assertEqual(len(re.findall(r"(?m)^      - name: Run production build\b", section)), 1)
        self.assertIn("pnpm --dir frontend typecheck", section)
        self.assertIn("if: always()", section)
        self.assertIn("pnpm --dir frontend build", section)
        self.assertNotIn("make frontend-build", section)

    def test_publication_workflow_keeps_protected_cli_separate_from_verify(self):
        publisher = (ROOT / ".github/workflows/publish-dockerhub.yml").read_text(encoding="utf-8")
        self.assertIn("workflows: [Verify]", publisher)
        self.assertIn("branches: [master]", publisher)
        self.assertIn("python3 -m scripts.docker_publish --sha \"$SOURCE_SHA\" --current-master \"$current_master\"", publisher)
        self.assertNotIn("DOCKERHUB_", self.workflow)
        self.assertIn("docker-publish-planner", self.workflow)
        help_result = subprocess.run(
            [sys.executable, "-m", "scripts.docker_publish", "--help"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        )
        for option in ("--sha", "--current-master", "--repository", "--event", "--branch",
                       "--conclusion", "--workflow-path", "--successful-jobs"):
            with self.subTest(option=option):
                self.assertIn(option, help_result.stdout)

    def test_all_release_and_delivery_policy_is_canonical_and_typed(self):
        for phrase in (
            "owner authorization, scope",
            "same task and worktree", "original card", "typed prerequisite",
            "independent review from a named reviewer", "exact full candidate sha", "authorized developer publishes",
            "native required checks", "only the orchestrator", "fresh readbacks",
            "github-hosted", "draft feature ref", "trusted, secret-free workflow",
            "hosted checks succeed", "publish/deploy credentials",
            "this document is the canonical project procedure",
            "scope-aware kanban task card is the authoritative delivery record",
            "No pre-review push outside the narrow hosted-only validation lane",
            "Docker",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase.lower(), self.delivery.lower())
        self.assertIn("candidate workflow cannot establish its own trust", self.delivery.lower())
        self.assertIn("no custom attestation service", self.delivery.lower())

    def test_new_and_legacy_routes_have_distinct_safeguards(self):
        sections = self.policy_sections()
        for name, (text, safeguards) in sections.items():
            with self.subTest(section=name):
                self.assert_safeguards(text, safeguards)

    def policy_sections(self):
        def section(start, end=None):
            self.assertEqual(self.delivery.count(start), 1, start)
            if end is None:
                return self.delivery.split(start, 1)[1]
            self.assertEqual(self.delivery.count(end), 1, end)
            self.assertLess(self.delivery.index(start), self.delivery.index(end))
            return self.delivery.split(start, 1)[1].split(end, 1)[0]

        return {
            "intake": (section("## Intake and implementation", "## Single-card PR review and delivery gates"), (
                "only delivery path is Developer feature PR, named independent Reviewer exact-head and native CI acceptance on the same card, Kanban Done, then Orchestrator protected merge and verified green master",
                "There are no selectable local-only, push-only or PR-only delivery endpoints",
                "Missing authority, access, evidence or capability means fail closed and escalate",
                "Before dispatch, the Orchestrator validates actual authority, capabilities, native review/PR contract, safe PR workflow permissions",
                "Dashboard defaults are not authorization",
            )),
            "new-review": (section("2. **Named same-card review:**", "3. **Done is PR acceptance, not delivery:**"), (
                "Developer requests `reviewer` on this card",
                "Reviewer independently verifies actual remote PR head/base/ref",
                "latest-attempt exact-head PR integration checks",
                "completes only through the native PR contract",
                "Missing, skipped, neutral, stale, failed or ambiguous checks are not success",
                "changed head/base/ref requires rework and fresh review/checks",
            )),
            "new-acceptance": (section("3. **Done is PR acceptance, not delivery:**", "4. **Authorized merge:**"), (
                "Done only for completed independent named approval of the exact candidate and native PR acceptance",
                "No integration-dependent release may depend on this Done alone",
            )),
            "new-merge": (section("4. **Authorized merge:**", "## Completion notification and reconciliation"), (
                "Only the Orchestrator", "explicitly authorized protected merge",
                "successful matching `pr_acceptance` event", "any drift, missing evidence, ambiguous receipt or missed event fails closed",
                "never auto-merge or bypass protection", "required master-push checks and default health",
                "Stop when default is red or unknown",
            )),
            "preconditions": (section("## Preconditions for safe publication and completion", "## Legacy review and delivery gates"), (
                "independently pre-reviewed, trusted, secret-free effective workflow",
                "A candidate workflow cannot establish its own trust",
                "At intake, and again immediately before Reviewer completion, the Orchestrator must verify and record that no integration-dependent task can be promoted by this source card becoming Done",
                "inspect existing downstream dependencies and dispatch state",
                "prohibit linking or dispatching integration-dependent work from this PR card",
                "keep such work undispatched until authorized merge and verified post-merge master health",
                "Any alternative hold must be independently validated as effective and race-safe against automatic promotion and dispatch, and remain effective through completion and missed-event reconciliation",
                "If isolation cannot be guaranteed", "do not complete the PR card; stop and escalate",
                "It does not govern newly issued Minilog repository changes",
            )),
            "legacy-review": (section("## Legacy review and delivery gates", "## Legacy narrow hosted-only validation lane"), (
                "independent review from a named Reviewer on the same task and worktree",
                "exact full candidate SHA", "do not push before approval of that exact SHA",
                "only the authorized Developer publishes", "native required checks", "only the Orchestrator",
            )),
            "legacy-hosted": (section("## Legacy narrow hosted-only validation lane", "## Typed recovery"), (
                "only for existing parked or historically restricted work",
                "does not govern newly issued Minilog repository changes", "pre-reviewed trusted, secret-free workflow",
                "do not exercise a pre-review push in this task",
            )),
            "legacy-recovery": (section("### Legacy recovery", "### Single-card recovery"), (
                "route only the failing gate to its existing helper lane",
            )),
            "new-recovery": (section("### Single-card recovery"), (
                "For newly issued single-card Minilog repository changes",
                "route candidate rework to Developer on the same card", "CI/CD only by exception",
            )),
        }

    def assert_safeguards(self, text, safeguards):
        for phrase in safeguards:
            self.assertIn(phrase.lower(), text.lower(), phrase)

    def test_policy_safeguards_reject_missing_and_legacy_only_text(self):
        sections = self.policy_sections()
        for name, (text, safeguards) in sections.items():
            for phrase in safeguards:
                with self.subTest(section=name, removed=phrase):
                    self.assertIn(phrase, text)
                    with self.assertRaises(AssertionError):
                        self.assert_safeguards(text.replace(phrase, "", 1), safeguards)
        legacy = sections["legacy-review"][0]
        for name in ("intake", "new-review", "new-acceptance", "new-merge"):
            with self.subTest(legacy_substituted_for=name):
                with self.assertRaises(AssertionError):
                    self.assert_safeguards(legacy, sections[name][1])

    def test_isolation_safeguards_reject_substantive_regressions(self):
        original = self.delivery
        paragraph = next(
            paragraph for paragraph in original.split("\n\n")
            if paragraph.startswith("At intake, and again immediately before Reviewer completion")
        )
        mutations = {
            "generic fail-closed only": (paragraph, "If isolation cannot be guaranteed, do not complete the PR card; stop and escalate."),
            "both checkpoints": ("At intake, and again immediately before Reviewer completion", "At intake"),
            "dependency and dispatch inspection": ("inspect existing downstream dependencies and dispatch state, ", ""),
            "linking and dispatch prohibition": ("prohibit linking or dispatching integration-dependent work from this PR card, ", ""),
            "hold through health": ("keep such work undispatched until authorized merge and verified post-merge master health", "keep such work undispatched until completion"),
            "validated race-safe hold": ("Any alternative hold must be independently validated as effective and race-safe against automatic promotion and dispatch, and remain effective through completion and missed-event reconciliation.", "Any alternative hold may be used."),
        }
        for name, (old, new) in mutations.items():
            with self.subTest(mutation=name):
                self.assertEqual(original.count(old), 1)
                self.delivery = original.replace(old, new, 1)
                try:
                    text, safeguards = self.policy_sections()["preconditions"]
                    with self.assertRaises(AssertionError):
                        self.assert_safeguards(text, safeguards)
                finally:
                    self.delivery = original

    def test_agents_is_a_small_pointer_and_keeps_irreducible_authority_rules(self):
        self.assertLessEqual(len(self.agents.splitlines()), 12)
        for phrase in ("docs/DELIVERY.md", "owner authorization", "credentials", "settings"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase.lower(), self.agents.lower())


if __name__ == "__main__":
    unittest.main()
