# R1.5 CMD operator output

CMD remains the operator interface.

Expected sequence:
- PRECHECK package integrity;
- PRECHECK offline acceptance;
- baseline import/provenance;
- Scout model load;
- three Scout tasks with START / TOOL / HEART / ESCALATE / PASS or PARTIAL;
- verified Scout unload;
- Implementer model load;
- three repairs with START / TOOL / HEART / ESCALATE / deterministic verification;
- verified Implementer unload;
- host scheduling policy generation from sealed R1.4 coexistence evidence;
- role certification;
- FINAL MODEL RESIDENCY CLEANUP;
- result ZIP and LATEST_R1_5_RESULT.zip.

Long-running inference must emit HEART lines. Hard timeout remains a circuit breaker after active supervision, not the primary response.
