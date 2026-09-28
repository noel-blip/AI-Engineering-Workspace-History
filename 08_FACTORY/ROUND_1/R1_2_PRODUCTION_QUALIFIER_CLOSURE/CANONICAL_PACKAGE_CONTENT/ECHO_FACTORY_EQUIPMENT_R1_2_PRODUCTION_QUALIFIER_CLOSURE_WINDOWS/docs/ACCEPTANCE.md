# R1.2 acceptance gates

Offline release is blocked unless package self-check and the complete unit test suite pass.

Runtime Round-1 production sign-off additionally requires `FINAL_CERTIFICATION.json` to contain:

`"ROUND1_PRODUCTION_GRADE_PASSED": true`

That field cannot become true unless all goal checks pass, including final model residency cleanup.
