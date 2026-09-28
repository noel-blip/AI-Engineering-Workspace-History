# Step 9 duplicate return-evidence rule

Some historical `RETURN_TO_CHATGPT_*.zip` bundles are preserved in more than one local location.

Step 9C does not delete duplicates and does not choose between differing evidence.

The importer now:

1. deduplicates aliases that resolve to the same filesystem path;
2. hashes every distinct preserved copy;
3. proceeds only when all copies are byte-identical;
4. verifies every available SHA-256 sidecar;
5. chooses a deterministic read source, preferring a copy with a valid sidecar;
6. records duplicate count and selection rule in the import receipt.

If two copies with the same basename differ in SHA-256, the import fails closed for manual provenance classification.
