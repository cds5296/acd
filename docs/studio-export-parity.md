# Native Studio 5000 L5X acceptance target

ACD-to-L5X export targets **100% byte-for-byte parity** with the matching native Studio 5000 L5X. Acceptance requires a complete conversion and identical bytes for every fixture in the declared support matrix. An unavailable input, unsupported mode, conversion failure, incomplete preview or missing reference remains an open coverage item.

Record the exact converter revision or source digest, ACD and reference SHA-256, Studio software revision, controller firmware revision, export options, export context and comparator invocation. Generate output through the normal converter entry point. Report the default input contract with the built-in catalog first. Record explicitly selected binary layouts and external catalogs in separate result columns, with the catalog digest.

Run `python tools/check_studio_parity.py native.L5X actual.L5X` to check the byte condition. The command returns 0 for equality and 1 for a difference. It reports both hashes and the first differing zero-based byte offset, including a difference in length. Also verify the converter's completeness status.

Retain the original bytes. XML names, attributes, duplicates, scoped references, sibling and executable order, comments, blank lines, value bytes, numeric spelling, CDATA boundaries, whitespace, BOM, line endings, and generated fields all participate. A diagnostic comparison may align objects or classify equivalent values to explain a failure. Every raw difference still counts.

Generated timestamps require a reproducible export context. If that context cannot be reproduced, record the exact difference. Keep successful XML import, controller runtime behavior, and byte equality as separate checks. Record Studio import and runtime evidence when a change affects executable or safety behavior.
