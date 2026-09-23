# Evidence basis

## Package source

This consolidated local-only candidate was reconstructed from:

- `AI_ENGINEERING_WORKSPACE_V7_CONSOLIDATED_INSTALLER_COMPATIBILITY_CANDIDATE.zip`
- SHA-256: `7254B54845E66837D24360CAFAF616A6FB92728E225467FE88726EF31A0FDA12`

The source package was treated as implementation input, not proof that its architecture matched the owner's intent.

## Owner-machine evidence used

- Windows offline acceptance and transactional installation passed for the source package: evidence SHA-256 `C7BD60D847EDD9950AE14E3E3E74F2990C6ABBFDD53680B999F37E6A1F76B080`.
- Echo Music read-only baseline capture: evidence SHA-256 `EF1AA39522275794748746598828B87203EA094DFB742AA6DF4AC8C8FC6E0FF1`.
- The owner confirmed these installed local model tags:
  - `qwen2.5-coder:14b`
  - `qwen3.5:9b-q4_K_M`
- The owner rejected the mixed-routing architecture and required one local-only Workspace with no credentials or remote dependency.

## Confirmed Echo Music baseline condition

The current repository is intentionally not treated as clean. The read-only capture identified existing modified/untracked work in:

- `App.kt`
- `MainActivity.kt`
- `CustomEqualizerAudioProcessor.kt`
- `EmbeddedArtworkFetcher.kt`

Phase 8 is therefore guarded until those existing changes are reconciled into one verified baseline.

## Construction boundary

This environment did not execute the owner's Windows process tree, live Ollama models, current Echo Music checkout, Android SDK, ADB server, or phone. The packaged owner-acceptance launcher performs the first four applicable local gates and stops on failure.
