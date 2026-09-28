# Step 9 nested-Git preservation rule

`REAL_BENCH_01` contains historical nested Git metadata at `FACTORY_FIXTURE_BASE/.git`.

An outer Git repository cannot store that nested `.git` directory as ordinary browsable files without changing Git semantics. Step 9 therefore preserves the complete original logical tree inside a deterministic, store-only ZIP representation.

The importer verifies the archive's logical file/directory fingerprint against the original discovery fingerprint. No file, directory, or byte is omitted from the archived tree.

All pre-Round-1 package artifacts that do not contain nested Git metadata remain directly browsable.
