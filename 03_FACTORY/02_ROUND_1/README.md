# Factory Round 1 — local-brain/equipment qualification

This chapter qualifies local models for real Factory roles. It is separate from the Workspace V7 R-series.

## Sequence

1. `R1_INITIAL_QUALIFIER/`
2. `R1_1_PRODUCTION_QUALIFIER_REBUILD/`
3. `R1_2_PRODUCTION_QUALIFIER_CLOSURE/`
4. `R1_3_PRODUCTION_CERTIFICATION_CLOSURE/`
5. `R1_4_FINAL_ROLE_CERTIFICATION_CLOSURE/`
6. `R1_5_FINAL_ROLE_CONTRACT_CERTIFICATION/`

`BASELINES/` preserves the reference baselines used across the sequence.

## Terminal result at R1.5

Proven role coverage:

- Investigator — qwen3.5 9B primary
- Implementer — qwen3.5 9B primary
- Reviewer — qwen3.5 9B primary; Gemma 4 12B secondary
- Visual Runtime — qwen3.5 9B primary
- Cheap Scout — no certified primary

Therefore R1.5 is a **terminal closure**, not a production-grade pass.

The preserved extraction variants, classification files and import-method documents explain why apparently duplicate trees were kept instead of silently discarded.
