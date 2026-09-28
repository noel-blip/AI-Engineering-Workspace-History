# Step 10 divergent extracted-tree preservation rule

The original R1 package has two preserved extracted-directory copies with identical file content but different directory topology:

- both contain 265 files
- both contain 12,261,965 file bytes
- one records 93 directories
- one records 92 directories
- therefore their full logical-tree SHA-256 values differ

This is real provenance information. Step 10D does not collapse the variants and does not decide that one is historically authoritative.

The exact original package ZIP remains the canonical package artifact.

For extracted copies:

1. every preserved tree is fingerprinted;
2. file-content fingerprints are compared independently from directory topology;
3. if file content differs, import fails closed;
4. if only directory topology differs, every unique logical-tree variant is preserved as its own exact deterministic ZIP archive;
5. each variant's file count, byte count, directory count and logical-tree SHA-256 are recorded in the import receipt.

This preserves all surviving evidence without fabricating a canonical extraction.
