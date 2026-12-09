# Delivery workflow

Before implementation, confirm the owner-authorized scope (`local-only`, `push-only`, `PR`, or `merge`) and have the Orchestrator verify the downstream task graph. Dashboard/native local-only defaults are not owner authorization. If scope or graph is missing, stop and block for intake.

For repository work, fetch and pin live `origin/master` and check for existing equivalents before editing. Keep implementation, review, publication, CI, and merge as separate gates: request an independent named Reviewer for the exact SHA in the same worktree before any push; Developer publishes only the approved SHA; `cicd` verifies the exact PR head with native checks; only the Orchestrator merges when authorized. Implementation Done is not delivered. The separate delivery tracker stays open until merge and required master push checks pass.

Use the linked [delivery checklist](docs/DELIVERY.md) to record the handoffs and recover stale-base or missing-graph work. Do not change global Hermes sources, another profile, repository settings/protections, credentials, or CI privileges as part of this workflow.
