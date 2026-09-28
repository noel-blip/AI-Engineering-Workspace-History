# Workspace history materialization audit V1

## Result

- **35 distinct exact accepted states**, represented by 36 exact materializations (S044 and S068 are two artifacts of the same accepted baseline).
- **47 partial or acceptance-unconfirmed artifacts**. Copies themselves are byte-exact; the uncertainty is release completeness, historical identity or acceptance.
- **1 DEFERRED_EXPENSIVE full tree**, 0 other unmaterialized candidates.
- Earliest exact accepted state: **v1.5.3 / S001**.
- Latest exact accepted state: **V7 R8 / M_R8**, complete managed release, **192 files**. The whole current runtime/cache tree is deferred.

The audit is read-only against originals. No original was edited, moved, renamed, deleted, overwritten or repackaged. Only selected Workspace sources were opened. No web, whole-PC scan, FB140 work, direct Echo repository operation, installer execution, Git initialization, commit or push occurred. Echo evidence already contained in Workspace snapshots was preserved as provenance.

## What “exact” means

Exact full snapshots preserve every encountered relative path, directory (including empty directories), and file byte from the chosen source, including Documentation in its existing location. ZIP internal wrappers were retained. Archive hashes were compared with historical expectations where provided. Individual source-read hashes matched copied-file hashes. Source folder membership/size/mtime was checked before and after; original ZIP hashes were checked before and after extraction.

This certifies byte/relative-structure identity, not NTFS ACLs, alternate streams or hard-link topology. Historical acceptance is separately cited. No acceptance suite or runtime verification was rerun. Early unmanifested complete backups are exact copies of audit-identified accepted snapshots, not newly certified release manifests.

Managed R8/R7/R5 trees contain every release-manifest-controlled file plus the original manifest. They preserve all controlled Documentation paths and bytes. Unmanaged runtime history is not silently copied backward into an older release. Per-file original sources are included in SOURCE_PROVENANCE and TREE_FINGERPRINTS.

## Evidence and decisions

### Foundations and v1.5 -> v1.6

The pre-v1.5.3 original backup and v1.0/documentation ZIPs were copied. They do not provide independently accepted snapshots for each v0.x milestone, v1.0, v1.4, v1.5.0 or v1.5.1. The v1.5.3-.6 full before-next ZIPs match the historical archive hashes. v1.5.7, v1.6.0-.5 and v2.0.0-2.5.1 sources are preserved. Before-next names are interpreted with internal/audit identity: they name the upcoming update, not their own contents.

### v3 -> v4

Installed v3.4.1-.4 snapshots were copied. Failed/blocked v3 candidates are not fabricated into accepted states. The before-v3.4.1 backup identifies installed v2.5.1, illustrating why simple version sorting is wrong. The before-v4.0.0 backup supports v3.4.4 as the installed predecessor. The exact v4 Strict candidate is preserved. The audit's semver-inferred parent fields remain explicitly unresolved as source ancestry.

### v4 -> v5 -> v6

v4.0.5 accepted/applied was included even though the preliminary timeline filter missed it. Most v4 update sources and both v5 packages contain partial overlays, not complete installed trees. No overlay was applied to an assumed base. v6.0.2/6.1/6.2/6.3 snapshots were copied. v6.0.2's rollback predecessor exposes a v4 Strict manifest label, while history documents v5 overlays; it must not be rewritten as a proven clean-v4 parent. The complete mixed predecessor remains unresolved.

### V7

Original V7 backup trees were copied selectively from the existing ledger. A candidate's construction PASS, a backup timestamp and an installed owner acceptance are separate facts. The baseline package and its matching controlled backup are accepted with the existing 100-test owner report. The legacy-attempt, current-signature, review-authorization and concrete-review backups have explicit later historical owner-result reports; their manifest matches are retained. Other backup trees remain acceptance-unconfirmed rather than being promoted from names.

### September / latest R8

R5, R7 and R8 have direct success receipts. Their recorded test totals are 367, 436 and 439 respectively. Exact update manifests and rollback preimages prove **pre-R5 baseline -> R5 -> R7 -> R8** as installation transitions. This is not a fictional R1 -> R2 -> ... -> R8 accepted chain: R1-R4 and R6 packages lack the indexed success receipts needed for acceptance here.

The current R8 manifest and all 191 controlled files matched; with its original manifest the materialized tree has 192 files. R7 and R5 were recovered using unchanged exact files plus the corresponding original rollback preimages, with every desired hash checked. The pre-R5 managed tree is also byte-recoverable, but independent acceptance is unresolved and it remains in the partial/unconfirmed category.

The complete current folder hit the bounded metadata limit at **10,001 files / 324,845,623 bytes observed**, before full enumeration completed. Its total size is therefore unknown. It was marked DEFERRED_EXPENSIVE; the managed release was fully recovered without copying the potentially huge runtime/cache branch.

## Usage controls and continuation

Reused WORKSPACE_SOURCE_LEDGER and the existing Decision Timeline. No new machine-wide scan. Limits: 10,000 files and 768 MiB per candidate, 2 GiB initial aggregate copy budget. Small managed-tree recovery and rollback sources add only bounded candidate material. On continuation, saved inventories and hashes were reused: completed states were neither recopied nor rehashed. Final checks validate report references, counts, saved fingerprint formulas, and exact update pre/post seals.

## Files

- MATERIALIZED_STATES.csv: one row per preserved candidate/source, status, scope, count, bytes, fingerprint and acceptance evidence.
- SOURCE_PROVENANCE.csv: original artifact and managed per-file source mappings; source SHA fields refer to the source kind in that row.
- TREE_FINGERPRINTS.json: deterministic algorithm, full file inventories, hashes and original-source maps.
- PARENT_RELATIONSHIPS.csv: rollback/installed predecessor, explicit update precondition and source-ancestry uncertainty are separate relation types.
- UNRESOLVED_OR_DEFERRED.csv: release/acceptance gaps, parent ambiguity and deferred branch. Multiple issues can refer to one state; issue count is not state count.
- MACHINE_SUMMARY.json: counts, scope, duplicate identity, verification and blockers.

## Before Git reconstruction

Resolve exact complete v4/v5 bases and mixed lineage; resolve v6 -> V7 source ancestry; connect remaining V7 backups to exact acceptance evidence; choose the managed-release versus full-snapshot Git scope. Early unavailable states must remain gaps. R8 supplies a hash-verified managed endpoint, but no Git history was created.
