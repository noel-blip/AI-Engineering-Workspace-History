# Step 10 duplicate extracted-tree rule

Some Round-1 package extractions are preserved in more than one local location.

Step 10D does not delete duplicates and does not pick an arbitrary tree.

For every duplicated extracted package directory, the importer now:

1. fingerprints every distinct preserved tree using relative directories plus every file's size and SHA-256;
2. proceeds only when all tree fingerprints are identical;
3. chooses a deterministic canonical read source;
4. records the number of preserved copies and the common tree fingerprint in the import receipt;
5. fails closed if any duplicate tree differs.

The original duplicate source trees remain untouched.

The Round-1 reconstruction path is also marked `-text` in `.gitattributes` so Git does not normalize historical file bytes on add/checkout.
