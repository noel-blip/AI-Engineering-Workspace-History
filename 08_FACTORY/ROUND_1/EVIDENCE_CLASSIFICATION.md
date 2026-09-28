# Factory Round-1 evidence classification

Status: **R1.1–R1.5 RESOLVED / ORIGINAL R1 OUTPUT + BASELINE-AUDIT PROVENANCE PENDING**

This ledger is based on the exact Step-10 result archives, not on version numbering.

## Original R1

Package:
`ECHO_FACTORY_EQUIPMENT_R1_LOCAL_BRAIN_QUALIFIER_WINDOWS.zip`

**Classification: INITIAL_QUALIFIER_PACKAGE_RESULT_ARTIFACT_PENDING**

The exact package is present and hashed. The original run-result archive is not yet linked in the Step-10 artifact inventory because it used a timestamp-style filename rather than an R1-prefixed name.

Historical project records identify the likely output archive as `20260919_201442.zip`. Step 10C verifies that locally before promoting the original R1 outcome into the artifact-backed ledger.

## R1.1 — Production Qualifier Rebuild

Result archive:
`LATEST_R1_1_RESULT.zip`

**Classification: FAILED_PRODUCTION_QUALIFICATION_INFRA_UNRESOLVED**

Evidence:

- `HARNESS_GOAL_ACHIEVED=NO`
- unresolved infrastructure failures remained across several candidate/model tasks
- the report explicitly refused to convert infrastructure failures into model-quality zeros

R1.1 therefore produced useful evidence but did not close Round 1.

## R1.2 — Production Qualifier Closure

Result archive:
`LATEST_R1_2_RESULT.zip`

**Classification: FAILED_PRODUCTION_QUALIFICATION_INFRA_AND_ROLE_GAPS**

Final certification:

- `HARNESS_GOAL_ACHIEVED=false`
- `ROUND1_PRODUCTION_GRADE_PASSED=false`
- unresolved infrastructure remained
- not all candidates had terminal evidence classification
- not all required Factory roles had certified primaries
- model cleanup and provenance sealing passed

This run created the sealed R1.2 baseline later consumed by R1.3.

## R1.3 — Production Certification Closure

Result archive:
`LATEST_R1_3_RESULT.zip`

**Classification: FAILED_PRODUCTION_SIGNOFF_ROLE_COVERAGE_GAP**

Final certification:

- `HARNESS_GOAL_ACHIEVED=false`
- `ROUND1_PRODUCTION_GRADE_PASSED=false`
- R1.2 baseline import passed
- unresolved qualifier transport failures: closed
- all candidates terminally classified: passed
- donor-mechanism model compatibility: passed
- required roles all having certified primaries: failed

Certified roster evidence included:

- qwen3.5 9B incumbent — certified primary for Investigator, Reviewer and Visual Runtime
- Gemma 4 12B — certified secondary for Reviewer
- qwen2.5-coder 14B — failed resource
- qwen3.5 4B — qualified resource-limited
- Ministral 3 14B — failed performance

This run fixed the evidence/transport ambiguity but did not complete role coverage.

## R1.4 — Final Role Certification Closure

Result archive:
`LATEST_R1_4_RESULT.zip`

**Classification: TERMINAL_ROLE_CERTIFICATION_ATTEMPT_NOT_PRODUCTION_PASS**

Final certification:

- `HARNESS_GOAL_ACHIEVED=false`
- `ROUND1_PRODUCTION_GRADE_PASSED=false`
- no unresolved qualifier transport failures
- all candidates terminally classified
- donor-mechanism model compatibility passed
- required roles all having certified primaries still failed

Updated candidate disposition:

- qwen3.5 9B incumbent — certified primary for Investigator, Reviewer and Visual Runtime
- qwen2.5-coder 14B — qualified resource-limited specialist
- qwen3.5 4B — qualified resource-limited
- Gemma 4 12B — certified secondary Reviewer
- Ministral 3 14B — failed performance

R1.4 also explicitly established that genuine model/hardware limitations should be accepted rather than rewriting the benchmark to force a pass.

Its result archive is byte-identical to the separately named `baseline_r1_4_20260921_204145.zip`; the baseline role remains distinct from release/package classification.

## R1.5 — Final Role Contract Certification

Result archive:
`LATEST_R1_5_RESULT.zip`

**Classification: ROUND1_TERMINAL_CLOSURE_WITH_KNOWN_ROLE_LIMITATION**

Final certification remains deliberately non-passing:

- `HARNESS_GOAL_ACHIEVED=false`
- `ROUND1_PRODUCTION_GRADE_PASSED=false`

But the run explicitly closes Round 1 after fair production-shaped role contracts.

Final role contracts:

- Investigator — primary qwen3.5 9B — PASS
- Implementer — primary qwen3.5 9B — PASS
- Reviewer — primary qwen3.5 9B; secondary Gemma 4 12B — PASS
- Visual Runtime — primary qwen3.5 9B — PASS
- Cheap Scout — no certified primary — FAIL

Additional closure facts:

- donor-mechanism model compatibility passed
- host-scheduling policy recorded
- R1.4 coexistence evidence was correctly treated as a scheduling constraint, not a model-intelligence/role gate
- final model cleanup passed
- provenance sealing passed
- the final policy says to accept/freeze the best viable roster rather than rewrite the benchmark to force a pass
- the qualifier should reopen only if a material defect invalidates the R1.5 role-contract evidence

## Current Step-10 interpretation

R1.5 is **not** an all-green production-grade certification.

It is the **evidence-proven terminal closure of Round 1**, documenting the best viable local equipment roster and the remaining Cheap Scout gap.

## Remaining Step-10 provenance work

1. Prove whether all seven preserved `R1_BASELINE_AUDIT.md` copies are byte-identical.
2. Locate and inspect the original timestamped R1 result archive `20260919_201442.zip`.
3. Import exact R1/R1.1–R1.5 packages, result archives and baselines with their distinct roles preserved.
4. Run final Round-1 completeness verification.
