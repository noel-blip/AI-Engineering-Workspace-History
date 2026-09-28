# R1.1 audit → R1.2 closure

R1.1 reduced the original ~6h55m baseline to roughly ~2h19m and substantially improved evidence quality, but it did not pass production-grade Round 1.

R1.2 closes the audit findings:

1. final pass logic now requires role coverage, stable repeatability, required coexistence, no unresolved infrastructure, provenance, and verified final unload;
2. exact fenced JSON tool-call syntax is supported without fuzzy prose execution;
3. evidence discipline uses the explicit claim "at least one runtime/device test was performed" against a counter of zero;
4. tool qualification measures protocol correctness, evidence acquisition and a genuinely dependent chain;
5. context qualification reports hardware-usable coverage instead of awarding 100 after only a small tier;
6. repeatability includes quality, latency variance, recovery count, memory pressure and hard-failure status;
7. finalists are reranked after repeatability;
8. cheap scout has explicit size and latency gates;
9. slowdown recovery is cause-specific and blind identical retries are prohibited;
10. physical-memory headroom is protected before paging becomes catastrophic;
11. coexistence workload remains active for the model inference duration;
12. final model residency is verified empty using Ollama `/api/ps`.

The closure deliberately distinguishes model weakness, hardware/resource limits, and qualifier/runtime faults.
