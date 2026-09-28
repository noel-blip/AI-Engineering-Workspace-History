# Step 10 - Factory Round-1 reconstruction closure

Date: 2026-09-28

## Verdict

**STEP 10 CLOSED - GOAL_ACHIEVED.**

The complete preserved Round-1 qualification lineage from the original R1 qualifier through R1.5 has been classified and archived without converting failed or limited qualification states into false passes.

## Imported lineage

- package states: **6/6**
- run-result archives: **6/6**
- sealed baselines: **3/3**
- baseline audit: one logical document representing all verified identical preserved copies
- original timestamped R1 result: preserved and linked to R1
- import commit: c414413c211530cc19bf6132cbce7731b93834b9
- import changed files: **326**
- unrelated changed files: **0**

## Extracted-package provenance

The original package ZIP is canonical for each package.

A browsable canonical package-content view is derived directly from that exact ZIP. Independently preserved local extraction directories remain provenance evidence and are preserved as exact logical-tree archives by unique tree fingerprint.

- R1: 2 preserved extracted copies, 2 unique logical-tree variant(s).
- R1_1: 2 preserved extracted copies, 2 unique logical-tree variant(s).
- R1_2: 2 preserved extracted copies, 2 unique logical-tree variant(s).
- R1_3: 2 preserved extracted copies, 2 unique logical-tree variant(s).
- R1_4: 2 preserved extracted copies, 2 unique logical-tree variant(s).
- R1_5: 2 preserved extracted copies, 2 unique logical-tree variant(s).

No differing extraction was silently discarded or declared authoritative.

## Qualification interpretation

R1 was an initial provisional qualifier.

R1.1-R1.4 progressively closed infrastructure, evidence and role-certification defects but did not achieve production-grade Round-1 sign-off.

R1.5 is the **terminal Round-1 closure with known role limitation**:

- Investigator: qwen3.5 9B primary - PASS
- Implementer: qwen3.5 9B primary - PASS
- Reviewer: qwen3.5 9B primary; Gemma 4 12B secondary - PASS
- Visual Runtime: qwen3.5 9B primary - PASS
- Cheap Scout: no certified primary - FAIL

Therefore:

- HARNESS_GOAL_ACHIEVED=false
- ROUND1_PRODUCTION_GRADE_PASSED=false

That limitation is preserved as evidence. The benchmark was not weakened to manufacture a pass.

## Historical invariants

- historical branch heads unchanged
- accepted tags: **31/31**
- package/result/baseline provenance kept separate
- no historical acceptance inferred from numbering

## Success condition

Required: preserve the exact Round-1 package/result/baseline journey, resolve conflicting extraction provenance without discarding evidence, retain the real qualification outcomes, and prove no unrelated historical state was modified.

Result: **GOAL_ACHIEVED**

## Next boundary

Post-Round-1 Factory continuation.
