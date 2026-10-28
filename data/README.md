# Nuclide data

Nucleaview obtains the complete ground-state table from the official IAEA LiveChart of Nuclides API.

- API guide: https://www-nds.iaea.org/relnsd/vcharthtml/api_v0_guide.html
- Request: https://nds.iaea.org/relnsd/v1/data?fields=ground_states&nuclides=all
- API group: ground_states

During development, the first launch downloads the source CSV and imports it into a local SQLite cache. Subsequent launches use the cache. Native builds created by scripts/build_app.py bundle a generated SQLite database into the app, allowing end users to start offline. To refresh the data manually, run:

    python scripts/update_nuclide_database.py

The SQLite database is intentionally generated locally and is not committed to Git. It is time-dependent reference data and can be rebuilt from the source request; each cache stores the source URL, import time, row count, and SHA-256 digest in its metadata table.

## Data interpretation limitations

The LiveChart ground_states table provides up to three listed decay modes and their reported branching percentages. Nucleaview preserves the raw source fields. The current decay-tree loader derives daughter nuclides for supported alpha and beta / electron-capture modes only; it does not silently guess daughters for spontaneous fission, isomeric transitions, or other modes whose daughter cannot be represented by the current graph model. Unknown half-lives remain unknown and are not treated as stable.

For scientific use, verify important conclusions against the underlying ENSDF evaluations and cite the IAEA Nuclear Data Section / ENSDF evaluators. The API guide identifies the underlying ENSDF and other evaluated sources and describes its blank-value and unit conventions.
