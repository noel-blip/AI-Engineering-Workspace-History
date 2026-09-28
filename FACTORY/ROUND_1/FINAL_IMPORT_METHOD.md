# Step 10 final completion runner

This runner replaces the earlier incremental Step-10D importer.

It is provenance-preserving:

- original package ZIPs are canonical package artifacts;
- a browsable package-content tree is derived from each exact ZIP;
- every distinct surviving local extraction is preserved separately as an exact logical-tree archive;
- differing local extractions do not cause loss or arbitrary selection;
- package, run result and baseline provenance remain separate;
- all source verification happens in an external staging directory before repository installation;
- only generated output from prior failed Step-10 import attempts is cleaned;
- the runner commits/pushes the exact import, verifies scope, writes the closure audit, commits/pushes closure, and reports STEP10_GOAL_ACHIEVED=TRUE.

A disagreement between preserved extractions is recorded as evidence rather than treated as a reason to rewrite or discard either copy.
