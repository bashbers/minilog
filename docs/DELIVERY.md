# Delivery checklist

Use this checklist for repository changes that need delivery beyond the local worktree. Keep implementation, review, publication, CI, merge, and post-merge health as separate tracked handoffs.

## Intake and implementation

- [ ] **Task/scope:** Record the owner-authorized task and explicit scope (`local-only`, `push-only`, `PR`, or `merge`). A dashboard/native `local-only` default is not owner authorization. Have the Orchestrator verify the downstream task graph before implementation; if authorization or graph is missing, stop and block for intake.
- [ ] **Base/head:** Fetch `origin/master`, record its full SHA as the base, and check current repository files/workflows for an equivalent change before editing. Record the worktree, branch, and eventual full candidate SHA.
- [ ] **Review:** In the same worktree, ask an independent named Reviewer to review the exact candidate SHA and base. Do not publish until the Reviewer approves that exact SHA.

## Delivery gates

- [ ] **Approval:** Record reviewer identity, approved full SHA, base SHA, branch/worktree, and independent validation evidence. If the branch becomes stale relative to live `master`, fetch and integrate the new base with a normal merge, resolve only scoped conflicts, create a new candidate SHA, and request a fresh review.
- [ ] **PR:** Developer publishes only the exact approved SHA to the authorized feature ref and opens the authorized PR. Read back the remote ref and PR head to confirm exact SHA, repository, and target.
- [ ] **Checks:** `cicd` runs/validates native required checks against the exact PR head. Keep delivery tracking open while checks are pending or failing; do not treat implementation Done or local review approval as delivery.
- [ ] **Merge:** Only the Orchestrator performs an explicitly authorized merge after exact-head checks pass. Verify the resulting master commit and required master push checks.
- [ ] **Default health:** Confirm the default branch and required production/repository health checks are green after merge; report any remaining failure as undelivered.

## Recovery

- **Missing downstream graph:** Do not infer publication, CI, merge, or delivery responsibilities. Stop before implementation and block for the Orchestrator to verify/create the task graph and confirm owner scope.
- **Stale base:** Re-fetch live `origin/master`; merge it normally into the same worktree, preserve existing commits, resolve scoped conflicts, rerun tests, and request review of the new exact SHA. Never publish an approval for an older head.
- **Missing approval or mismatched SHA:** Keep the delivery task open; obtain review/publication handoff for the exact current SHA. Do not substitute a newer or different commit silently.
