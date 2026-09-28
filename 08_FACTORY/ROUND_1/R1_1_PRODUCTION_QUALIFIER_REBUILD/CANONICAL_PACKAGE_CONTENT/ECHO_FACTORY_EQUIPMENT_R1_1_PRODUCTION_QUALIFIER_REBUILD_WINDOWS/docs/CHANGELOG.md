# Changelog

## 2.0.0-rebuild — R1.1 Production Qualifier Rebuild

Full rebuild after the seven-hour R1 baseline.

- Added streamed CMD observability and visible model pulls.
- Added active slowdown supervision and optimized recovery before hard timeout.
- Added task-specific thinking/context/output profiles.
- Added controlled model residency, cold-load evidence and memory recovery gates.
- Added strict Qwen and Mistral tool-call adapters beside Ollama-native calls.
- Rewrote ambiguous evidence and repair benchmarks.
- Excluded generated caches from source blast-radius scoring.
- Added component vision scoring and capability-based N/A handling.
- Replaced monolithic long-context stress with progressive resource-aware tiers.
- Added production-shaped repeatability and coexistence stages.
- Added checkpoint/resume, including packaging-only recovery so a ZIP failure never repeats model qualification.
- Added exact source/config provenance in every run.
- Added true raw request/stream/final/supervisor/resource evidence.
- Added transactional CRC-verified evidence ZIP publishing; partial ZIPs are never exposed as completed results.
- Added bounded total call budgets so recovery happens inside the task envelope rather than multiplying hard-timeout waits.
- Removed automatic permanent brain certification; report now produces role finalists for evidence review.
