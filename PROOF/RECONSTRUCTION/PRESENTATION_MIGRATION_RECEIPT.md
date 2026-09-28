# Presentation migration receipt

Purpose: reorganize `main` into a readable book-like structure without deleting historical evidence or flattening natural engineering folders.

## Exact subtree moves/reuse

The following pre-cleanup trees are reused by identity:

- old `00_INDEX/` → `PROOF/RECONSTRUCTION/INDEXES/`
  - tree SHA: `d69dc7f7fae9bf688234fb8b9711b4578cabcab9`
- old `90_RECONSTRUCTION_META/` → `PROOF/RECONSTRUCTION/METADATA/`
  - tree SHA: `9ffea35a3aac246a9f2ebc984bc7aec902931a44`
- old `08_FACTORY/00_DONOR_RESEARCH/` → `FACTORY/DONOR_RESEARCH/`
  - original tree SHA: `e78d08d6818c531f928552e593c050eabfa8691b`
- old `08_FACTORY/ROUND_1/` → `FACTORY/ROUND_1/`
  - original tree SHA: `50970dd5d7481b553a9e25929997667b978bb6f5`
- old `tools/` → `TOOLS/RECONSTRUCTION/`
  - tree SHA: `61c9ddb1784d580e3956bdd6a935ae769315a0bb`

## Workspace handling

The V1–V7 technical trees remain under `WORKSPACE/`. Human README files are added at chapter boundaries; existing historical blobs remain in their natural Accepted/Packages/Gate/R-series/evidence locations.

## Root documents

The old root README and exhaustive roadmap are preserved unchanged under `PROOF/RECONSTRUCTION/` before the root copies are replaced by current human-facing guides.

## Safety rules

- no historical branch deletion;
- no historical branch rewrite;
- no failed state promoted to accepted;
- no Echo/Agent/Gate file extracted merely for visual simplicity;
- no post-R1 history fabricated;
- final verification must prove every pre-cleanup blob remains reachable on the new `main` tree.
