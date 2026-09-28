# Acceptance matrix

## Construction-environment acceptance

The packaged `OFFLINE_ACCEPTANCE_REPORT.json` records the exact executed count, duration, platform, and result.

Coverage includes:

- release-manifest set/hash enforcement;
- local-only configuration and five-role routing;
- implementation/review model separation;
- Ollama JSON-Schema request generation from Workspace contracts;
- schema grounding in the system prompt;
- exact raw response-envelope and response-content preservation;
- one bounded same-model protocol-repair retry and fail-closed second failure;
- role-specific local-model ADOPT decision/implementation acceptance fixtures;
- task-level Git/status/file-hash baseline guards before provider calls;
- explicit ADOPT authorization, no-content rules, dirty/untracked-only enforcement, and identical before/after hash sealing;
- independent review of HEAD-to-owner adopted diffs;
- mixed MODIFY plus ADOPT sandbox scope validation;
- target-only closure of tracked dirty and untracked adopted files without byte changes;
- complete six-phase adoption fixture with clean final owner state;
- evidence boundaries, resumable checkpoints, contracts, approval, rollback, builds, APK metadata, device restoration, evidence archives, and Windows launchers;
- dynamic Phase 8 clean-tree gating.

## Required owner-laptop acceptance

1. Release verification and full Windows offline suite.
2. Real schema-constrained structured acceptance for both configured Ollama models.
3. Transactional replacement installation and installed-tree verification.
4. Installed Echo Music read-only preflight.
5. Start the guarded baseline reconciliation and inspect the sealed contract before approval.
6. Sandbox Gradle/APK verification.
7. Grouped device verification when the sealed contract has complete executable steps.
8. Target-only baseline commit and verified evidence archive.
9. Only then Phase 8.

No missing gate may be replaced by a screenshot-only or model-authored PASS.
