# Relationship semantics

Git parents encode only the readiness report chronological import sequence. They do not assert original source ancestry.

- Source ancestry: retain evidence and limitations in PARENT_RELATIONSHIPS.csv; never infer from chronology, rollback or package name.
- Rollback ancestry: preserve separately typed relationships and original evidence locators in PARENT_RELATIONSHIPS.csv and SOURCE_PROVENANCE.csv.
- Package identity: retain original source identities, hashes, wrappers and managed release identity in SOURCE_PROVENANCE.csv and COMMIT_SOURCE_MAP.json. Package identity does not establish acceptance or parentage.
- Semantic ancestry: v6 informed V7 requirements/problem evidence; V7 rebuilt its production control plane. This is a rebuild boundary, not source inheritance.

The preliminary journey is preserved verbatim as an interpretation artifact. Later readiness decisions govern eligibility and supersede earlier inferences. All audit inputs remain unchanged. R8 has 191 manifest entries; the approved Git projection has 192 files. The original audit discrepancy remains unresolved even though the projection includes RELEASE_MANIFEST.json beyond its entries.
