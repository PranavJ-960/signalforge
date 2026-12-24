# Local security boundary

SignalForge is a **single trusted user's local research and paper-simulation application**, not a live trading system. It has no broker integration, authentication, user accounts, tenant separation or order service. Keep the provided listener on `127.0.0.1` and use one worker. Do not publish it to an untrusted network or place it behind a public proxy. Host/origin checks are browser protections, not authentication; another local process can supply valid headers and read, create or delete records.

## Reviewed controls

- Only `localhost` and `127.0.0.1` Host values are accepted. API reads and writes reject foreign or malformed browser origins and cross-site Fetch Metadata. No permissive CORS configuration is installed. The launcher disables forwarded proxy headers.
- Every HTTP response gets a self-only content security policy, frame denial, nosniff and no-referrer headers. API responses disable caching. The frontend escapes user text and loads no remote scripts.
- Bodies are limited to 2,000,000 bytes, including streamed bodies without Content-Length. A 15-second total receive deadline bounds slow bodies. Duplicate/invalid length headers, conflicting framing, inconsistent lengths and ambiguous content headers are rejected. The HTTP server also validates wire framing before ASGI receives a request.
- Nonempty API mutation bodies require uncompressed UTF-8 JSON. Duplicate object keys, malformed JSON and nesting beyond 64 containers are rejected. Numeric configuration does not coerce strings or booleans; finite values, ranges and cross-field combinations are validated. Validation responses cap errors at 20 and omit submitted values.
- CSV parsing uses the standard strict parser: 60-10,000 observations, 32 columns, 64-character nonempty unique headers, 131,072-character fields, rectangular rows, canonical ordered unique dates and finite positive bounded prices. Extra declared columns are discarded. NUL and invalid Unicode are rejected. CSV text is parsed in memory; supplied filenames are never opened or written.
- SQLite uses bound SQL parameters, foreign keys, per-operation connections and transactions. API resource IDs select database records, never paths. Static serving uses Starlette's directory boundary. `SIGNALFORGE_DB` is a trusted startup setting, not an HTTP argument. Keep the database, static files and their parent directories private and trusted.
- Unexpected errors return generic 500 responses; storage failures return generic 503 responses. Security logging records unexpected exception types, not their messages, paths, SQL or request bodies. Expected domain failures use deliberately safe messages. Normal server access logs may contain URLs; never put secrets in URLs.
- CSV exports contain validated dates and computed numbers, without user names or formulas. User metadata is plain text in the JSON report and dashboard, never an export filename or executable markup.

## Resource budgets and persistence

Defaults in `ResourceLimits` are 100 datasets, 500 saved runs, 256 MiB of serialized dataset/result JSON, and two simultaneous research requests per application process. A comparison occupies one request slot and computes its strategies sequentially. Bootstrap samples are capped at 2,000; other windows and input sizes also have finite bounds. The Python launcher limits HTTP concurrency to 32 and keepalive to five seconds.

Quota checks are repeated inside SQLite write transactions. Concurrent writers cannot oversubscribe the record/JSON budgets, and comparison insertion is atomic. Deduplicated datasets remain retrievable at capacity. Listing history projects summaries instead of decoding entire result histories in Python. Lowering limits never deletes old records: reads and run deletion remain available; over-budget writes return 409. Busy calculation slots return 429 with Retry-After. Limits are adjustable only through trusted Python startup code, e.g. `create_app(path, limits=ResourceLimits(max_runs=100))`.

The byte cap measures logical dataset/result JSON, excluding metadata, page overhead, WAL/SHM, backups and other filesystem content. It is **not a physical disk quota**. Deletion may leave free database pages rather than shrink the file. There is no automatic retention, vacuum, dataset deletion or backup cleanup. Protect and manage local storage yourself. No schema migration was needed for these controls.

## Verification and remaining limits

`tests/test_security.py` exercises malformed framing, chunked caps, exact body boundary, receive timeout/disconnect, strict JSON/config/CSV handling, origin/Host rejection, traversal, SQL-like metadata, safe failures/logging, job slots, quota races, rollback and legacy over-budget reads/deletion. The full API suite and real-loopback smoke test cover imports, calculations, comparison, persistence, exports and deletion. See PROGRESS.md for exact commands/results.

This review is not a penetration test or dependency vulnerability certification. No external CVE scan, adversarial public deployment, real-browser security/visual validation or Docker runtime validation was performed. The browser host and Docker are unavailable in this environment. The tested transitive versions are constrained in constraints.txt, but dependencies are not hash-locked and build tools/base image/OS packages remain outside that set. The existing Starlette/httpx test-adapter deprecation remains visible.

There is no authentication, request-rate identity, hard per-job wall-clock deadline, process sandbox or cancellation of a calculation after a client disconnects. Bounded valid jobs can still consume substantial CPU/memory; imports and exports also allocate memory within their configured data bounds. Multiple workers multiply in-memory calculation slots. A hostile local process or a user with filesystem access is outside the trust boundary. A shared service needs a separate architectural security review before deployment.
