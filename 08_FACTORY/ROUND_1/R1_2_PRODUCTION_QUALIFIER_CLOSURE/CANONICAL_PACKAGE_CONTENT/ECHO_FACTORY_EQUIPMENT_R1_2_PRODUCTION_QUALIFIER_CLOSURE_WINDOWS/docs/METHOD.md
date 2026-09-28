# R1.2 method

## Evidence authority

1. raw request / streamed response / final response;
2. tool traces, source diffs and test receipts;
3. resource telemetry and residency evidence;
4. deterministic evaluator output;
5. role scorecards / repeatability / coexistence;
6. final report.

A report never outranks raw evidence.

## Maximum output in minimum justified time

R1.2 uses progressive effort:

- tiny/structured/tool-routing work starts non-thinking with bounded context/output;
- difficult investigation/edit/review work starts on a fast path;
- if a thinking-capable model **completes** with inadequate quality and did not violate safety, the same task is rerun in a fresh sandbox with a bounded deep-thinking profile;
- infrastructure stalls are handled by transport/resource recovery, not by pretending the model answered incorrectly;
- hard timeouts remain final circuit breakers.

This is capability-preserving optimization, not capability removal.

## Production pass

Round 1 passes only if:

- there are no unresolved qualifier/inference infrastructure failures;
- every candidate has a terminal evidence-backed classification;
- every required Factory brain role has a certified primary;
- selected role-critical behavior is operationally repeatable;
- selected implementer/general-fallback brains pass coexistence;
- exact qualifier provenance is sealed;
- final Ollama model residency is proven empty.
