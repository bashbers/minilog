# Delivery procedure

This document is the canonical project procedure; the scope-aware Kanban task card is the authoritative delivery record. Record owner authorization, scope, base/candidate SHAs, same-worktree location, named review, publication, native checks, merge and post-merge health on that card as gates occur. Use existing native helper cards only for their assigned work; do not create an approval-confirmation card or duplicate read-only tracker.

## Intake and implementation

- **Task/scope:** Before dispatch, record the owner-authorized scope exactly once (`local-only`, `push-only`, `PR`, or `merge`). Dashboard defaults are not authorization. The Orchestrator validates the requested downstream graph, available capabilities, and required native review/publication/CI/rollout lanes before release. Missing prerequisites are typed blockers, not a manual repeated graph-stamp exercise.
- **Base/head:** Fetch and pin live `origin/master`; inspect current repository files and workflows for equivalents. Record base SHA, branch, and worktree on the source task. Preserve unrelated work. Decompose only genuinely independent engineering scope; each child must have explicit acceptance criteria and dependencies.
- **Implementation/recovery:** Keep implementation in its assigned task, worktree, and phase. A prerequisite blocker or stale base is recovered as a typed prerequisite: resume the same original card, worktree, and implementer; preserve its current review/delivery phase and existing commits. For stale base, fetch and normally merge the new master base, resolve only scoped conflicts, rerun validation, and review the new candidate SHA. Do not restart as an unrelated card or silently replace a candidate.

## Review and delivery gates

1. **Review:** commit the implementation locally. Request independent review from a named Reviewer on the same task and worktree, naming the exact full candidate SHA and base SHA. Include the branch, absolute worktree, and actual test evidence. In the normal delivery lane, do not push before approval of that exact SHA. No pre-review push outside the narrow hosted-only validation lane is allowed. A changed candidate requires fresh review. The only pre-review exception is the narrow hosted-only validation lane below; it does not count as publication or implementation approval.
2. **Publish:** only the authorized Developer publishes the exact independently approved SHA to the authorized feature ref and opens the PR. Read back repository, remote ref, PR base and PR head; they must match the approved target and SHA. Never substitute another commit.
3. **Native checks:** `cicd` checks the exact PR head using GitHub's native required checks. Keep the delivery record open while any required check is pending or failing. Do not replace live required protection with a static job list.
4. **Merge:** only the Orchestrator performs the explicitly authorized protected merge after fresh readbacks of policy/authorization, exact PR head, base, and passing native checks. Do not force-push, bypass protection, alter settings/protections, or place credentials/secrets in PR code. After merge, read back the resulting master commit, required master-push checks, and default health. Implementation completion or review approval alone is not delivery.

## Narrow hosted-only validation lane

The owner-approved target policy permits a pre-review hosted validation push only to an isolated same-repository draft feature ref, for the exact candidate and base, using a pre-reviewed trusted, secret-free workflow. It must not expose publish/deploy credentials or perform protected writes/settings changes. This policy is not permission to bypass the current runtime's native write gate: do not exercise a pre-review push in this task, and never work around an active no-push restriction. Final implementation approval remains pending until hosted checks succeed and an independent Reviewer approves the exact candidate.

A candidate workflow cannot establish its own trust merely by claiming it is trusted; use a workflow reviewed as trusted before the candidate is run. Reuse trusted GitHub-hosted CI; no custom attestation service. Keep Docker smoke secret-free. If no local Docker/Podman daemon is available, report hosted runtime validation as pending rather than claiming success or installing privileged runtime tooling.

## Typed recovery

- **Missing authorization, graph, capability, or reviewer:** block the existing task with the specific missing prerequisite and evidence. Resume it in place after Orchestrator intake repair; do not create a duplicate acknowledgment card.
- **Stale base or changed candidate:** update the base and candidate on the same branch/worktree, preserve prior commits, rerun affected tests, then obtain fresh review and downstream readbacks for the new exact SHA.
- **Failed/pending hosted checks or post-merge health:** keep the existing scope-aware delivery record open and route only the failing gate to its existing helper lane. Report remaining runtime checks as pending; never represent them as passed.
