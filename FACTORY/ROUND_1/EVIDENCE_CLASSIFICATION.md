# Factory Round-1 evidence classification

Status: **OUTCOMES + PROVENANCE RESOLVED / EXACT ARTIFACT IMPORT PENDING**

## R1 — Local Brain Qualifier

Package:
`ECHO_FACTORY_EQUIPMENT_R1_LOCAL_BRAIN_QUALIFIER_WINDOWS.zip`

Run result:
`20260919_201442.zip`

**Classification: INITIAL_PROVISIONAL_QUALIFIER / NOT_FINAL_CERTIFICATION**

The original result archive is present and ZIP-verified:

- size: 294,023 bytes
- SHA-256: `892b781d9864967b064307607ff8326eb52530c34df62a4dbe618da72c47700a`
- entries: 251

Its `FINAL_REPORT.md` explicitly states that scores were **provisional** and that final Factory certification required evidence review.

The initial provisional roster included promising role assignments—especially qwen3.5 4B for implementation/cheap-scout work and Gemma 4 12B for review—but this output must not be represented as a final accepted equipment roster. Later R1.1–R1.5 runs exist precisely because the first qualifier did not establish production-grade certification.

## R1.1 — Production Qualifier Rebuild

**FAILED_PRODUCTION_QUALIFICATION_INFRA_UNRESOLVED**

- `HARNESS_GOAL_ACHIEVED=NO`
- unresolved infrastructure failures remained
- result evidence explicitly distinguished infrastructure failure from model-quality failure

## R1.2 — Production Qualifier Closure

**FAILED_PRODUCTION_QUALIFICATION_INFRA_AND_ROLE_GAPS**

- `HARNESS_GOAL_ACHIEVED=false`
- `ROUND1_PRODUCTION_GRADE_PASSED=false`
- unresolved infrastructure remained
- candidate terminal classification incomplete
- required Factory-role primary coverage incomplete
- cleanup/provenance gates passed

## R1.3 — Production Certification Closure

**FAILED_PRODUCTION_SIGNOFF_ROLE_COVERAGE_GAP**

- imported the verified R1.2 baseline
- unresolved qualifier transport failures closed
- all candidates terminally classified
- donor-mechanism compatibility passed
- required role-primary coverage still failed

Evidence-backed roster included qwen3.5 9B as certified primary for Investigator, Reviewer and Visual Runtime, with Gemma 4 12B as Reviewer secondary.

## R1.4 — Final Role Certification Closure

**TERMINAL_ROLE_CERTIFICATION_ATTEMPT_NOT_PRODUCTION_PASS**

- `HARNESS_GOAL_ACHIEVED=false`
- `ROUND1_PRODUCTION_GRADE_PASSED=false`
- transport/evidence closure passed
- required role-primary coverage still failed
- fair-limit policy established: accept genuine model/hardware limitations rather than rewriting the benchmark to force a pass

`LATEST_R1_4_RESULT.zip` and `baseline_r1_4_20260921_204145.zip` are byte-identical, but their historical roles remain distinct: result evidence versus sealed baseline.

## R1.5 — Final Role Contract Certification

**ROUND1_TERMINAL_CLOSURE_WITH_KNOWN_ROLE_LIMITATION**

R1.5 remains deliberately non-green:

- `HARNESS_GOAL_ACHIEVED=false`
- `ROUND1_PRODUCTION_GRADE_PASSED=false`

But it explicitly closes Round 1 after production-shaped role contracts.

Final role evidence:

- Investigator — qwen3.5 9B primary — PASS
- Implementer — qwen3.5 9B primary — PASS
- Reviewer — qwen3.5 9B primary; Gemma 4 12B secondary — PASS
- Visual Runtime — qwen3.5 9B primary — PASS
- Cheap Scout — **no certified primary** — FAIL

The final policy freezes the best viable roster and accepts the remaining limitation rather than weakening the benchmark.

## Baseline provenance

Three sealed baseline archives are separately preserved:

- `baseline_r1_2_20260920_151729.zip`
- `baseline_r1_3_20260920_220831.zip`
- `baseline_r1_4_20260921_204145.zip`

The seven discovered copies of `R1_BASELINE_AUDIT.md` are **byte-identical**:

- SHA-256: `137220240799e57a516196b75b60c38d5e4ce6f458000d885dc7bc2fed681213`

They are one logical historical document preserved in multiple local locations. The reconstruction imports one canonical byte copy and records the duplicate-copy provenance rather than manufacturing seven semantic states.

## Remaining Step-10 work

Only exact artifact materialization and post-import verification remain.
