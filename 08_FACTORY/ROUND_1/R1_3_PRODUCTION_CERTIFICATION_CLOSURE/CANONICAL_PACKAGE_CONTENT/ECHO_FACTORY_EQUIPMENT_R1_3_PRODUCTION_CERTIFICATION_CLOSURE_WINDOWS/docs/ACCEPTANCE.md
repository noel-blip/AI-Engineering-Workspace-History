# R1.3 Acceptance

The package is accepted for a real run only when:

- all Python compiles;
- package self-check passes;
- all offline acceptance tests pass;
- embedded R1.2 baseline SHA/CRC/manifest are valid;
- package manifest is complete and exact;
- Windows launchers use CRLF;
- extracted ZIP independently passes the same checks.

Round 1 itself passes only when the **real Windows/Ollama run** reports `ROUND1_PRODUCTION_GRADE_PASSED=YES` and evidence review finds no material qualifier defect invalidating that conclusion.

Resource/performance failures of fair tests may terminally reject a model without failing the qualifier. The round requires enough certified role coverage, not universal model success.
