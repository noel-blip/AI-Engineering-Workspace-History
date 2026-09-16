# Fresh Model Handoff

Current status: Gate 4 remains blocked before owner approval. `G4_STAGE5_FIX` passed acceptance/install/preflight but Stage 5 rejected the exact historical failed DECIDE state because recovery required `attempt: 2`; the historical `G4_FOUR_PIECE_FIX` provider did not persist that field.

Current release: `AI-ENGINEERING-WORKSPACE-V7-GATE4-LEGACY-RETRY-ATTEMPT-OMISSION-RECOVERY-CANDIDATE-20260803`.

Do not approve any active or newly generated contract without byte-for-byte review. Run the single owner launcher from a fresh extraction. The expected recovery basis is `exact-legacy-state-boundary-signature`; the same task, 49 checkpoints, and 207 facts must survive.
