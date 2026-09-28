# Presentation migration receipt

Purpose: reorganize `main` into a readable book-like structure without deleting historical evidence or flattening natural engineering folders.

## Exact subtree reuse

- old `00_INDEX/` → `06_PROOF/RECONSTRUCTION/INDEXES/`
  - tree SHA: `d69dc7f7fae9bf688234fb8b9711b4578cabcab9`
- old `90_RECONSTRUCTION_META/` → `06_PROOF/RECONSTRUCTION/METADATA/`
  - tree SHA: `9ffea35a3aac246a9f2ebc984bc7aec902931a44`
- old `08_FACTORY/00_DONOR_RESEARCH/` → base content of `03_FACTORY/01_DONOR_RESEARCH/`
  - original tree SHA: `e78d08d6818c531f928552e593c050eabfa8691b`
- old `08_FACTORY/ROUND_1/` → base content of `03_FACTORY/02_ROUND_1/`
  - original tree SHA: `50970dd5d7481b553a9e25929997667b978bb6f5`
- old `tools/` → `07_TOOLS/RECONSTRUCTION/`
  - tree SHA: `61c9ddb1784d580e3956bdd6a935ae769315a0bb`

Factory donor and Round-1 trees receive only new explanatory README files; their previous technical blobs stay unchanged.

## Workspace handling

V1–V7 remain in their natural version context under `01_WORKSPACE/`. README files are added at chapter boundaries; existing Accepted/Packages/Gate/R-series/evidence content stays grouped as engineering evidence.

## Preserved superseded guide files

The old root README and exhaustive roadmap are preserved unchanged under `06_PROOF/RECONSTRUCTION/`.

The intermediate Workspace README from the first cleanup pass is also preserved there by its original blob identity.

## Safety rules

- no historical branch deletion;
- no historical branch rewrite;
- no failed state promoted to accepted;
- no Echo/Agent/Gate file extracted merely for visual simplicity;
- no post-R1 history fabricated;
- final verification must prove every historical/pre-cleanup blob remains reachable from the new `main` tree or preserved in Git history as an intentionally superseded presentation document.
