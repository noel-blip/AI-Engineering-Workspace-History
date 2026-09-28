# Evidence basis

## Package source

This consolidated candidate was built from the guarded baseline-adoption release:

- `AI_ENGINEERING_WORKSPACE_V7_LOCAL_ONLY_GUARDED_BASELINE_ADOPTION_CANDIDATE.zip`
- SHA-256: `9AE0535DAF6DE1819A78F41BA0D459674D831E0ABAFE00BC68DF5432C8E5CAF2`

The owner-laptop run for that release recorded 98/98 offline tests and then blocked during the real implementation-model protocol probe. No replacement installation occurred and Echo Music was not targeted.

## Real failure evidence

- `V7_LOCAL_MODEL_FAILURE_EVIDENCE.zip`
- SHA-256: `298CF50159EA7393E10EDE460895F455931C2DD8D2145ADE558B559C7A559F3A`

The evidence proves:

- the `qwen2.5-coder:14b` decision-shaped probe passed;
- the `qwen3.5:9b-q4_K_M` request asked for a root `changes` array;
- the implementation response envelope was 1450 bytes with SHA-256 `9cadb72de5cdf0ed0b5d9612266b6ad40fd2b2660ba4249d89dfecdcd51c5a7b`;
- deterministic validation blocked because the response omitted the required root key `changes`;
- the predecessor did not preserve the raw envelope or response content, so the exact malformed object is not recoverable from the evidence package.

## Echo baseline evidence

- Exact dirty diff/content capture SHA-256: `EF1AA39522275794748746598828B87203EA094DFB742AA6DF4AC8C8FC6E0FF1`.
- Exact Git HEAD/status/four-file hash checkpoint SHA-256: `20219EBF04B9972FA4308704A1503AB44C71C0675F4E11C138C0E52F9DB796D2`.

The checkpoint proves:

- Git HEAD `3ff05fc21552aec3d044fc2ef84c75a1588fb70d`;
- modified `App.kt`, `MainActivity.kt`, and `CustomEqualizerAudioProcessor.kt`;
- untracked `EmbeddedArtworkFetcher.kt`;
- exact SHA-256 and size for all four files.

The diff capture proves that three files contain the existing artwork/Dolby implementation state and that `MainActivity.kt` contains the Collector/Online navigation changes plus one temporary high-refresh diagnostic.

## Confirmed Workspace defects resolved here

The guarded predecessor used JSON mode rather than an actual JSON Schema and preserved only a hash/byte-count envelope record on protocol failure. This candidate adds schema-constrained generation, one bounded same-model repair retry, and complete local raw-response evidence while retaining deterministic validation.

## Construction boundary

This environment did not execute the owner's Windows process tree, live Ollama models, live Echo checkout, Android SDK, ADB server, or phone. Those remain explicit owner-machine gates.
