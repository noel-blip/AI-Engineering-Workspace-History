# Changelog

## R1.5 Final Role Contract Certification
- Replaced remaining generic role gates with production-shaped Scout and Implementer contracts.
- Qwen3.5 4B Scout: three distinct constrained read-only triage/handoff tasks.
- Qwen3.5 9B Implementer: three distinct bounded repairs, fast-first and deep only when needed.
- Deterministic controller verification replaces unnecessary model verification chatter.
- Valid R1.4 coexistence becomes a host scheduling policy rather than model disqualification.
- Sealed R1.4 evidence reused after CRC/manifest/model-digest verification.
- Verified unload and final /api/ps-empty cleanup retained.

# Changelog

## R1.4 — Final Role Certification Closure

- Reuses the sealed R1.3 run rather than rerunning valid evidence.
- Fixes Qwen4 deep structured-reasoning truncation with explicit deep budgets.
- Prevents a failed deep capability escalation from being collapsed back into a weak fast-path quality verdict.
- Replaces generic Qwen9 repair repeats with the actual future Factory role pipeline: validated handoff → deep patch decision → bounded write → fast receipt verification.
- Replaces variable-duration coexistence with fixed-window continuous-pressure coexistence.
- Removes GENERAL_FALLBACK from the required-role PASS gate; it remains an advisory routing capability.
- Classifies strong but hardware-constrained models as resource-limited specialists rather than intelligence failures when evidence supports that distinction.
- Disables automatic model pulling in the final closure.
- Preserves final verified model unload and Round-1 stop rule.
