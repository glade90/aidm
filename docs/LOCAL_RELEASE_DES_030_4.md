# DES-030.4 — Local release and runtime workflow

This is the normal-user PEQUOD workflow from ALEK's DES-030.3 v1.0. It is independent of the optional protected Reader workflow. It does not certify that an ordinary Windows account is SQL-enforced read-only, change SQL grants, run migrations, or expose a public server.

## Prerequisites (once)

Use the normal development checkout and normal-user Python 3.12 (not the protected Reader interpreter). Git must already authenticate noninteractively using the operator's configured transport. The existing loopback/Tailscale mapping remains unchanged; optionally set AIDM_PRIVATE_URL to its private HTTPS tailnet address. Use existing environment settings (AIDM_LIVE_LLM, AIDM_LLM_MODEL and OPENAI_API_KEY when live); never put secrets in a command or approval. For the reviewed B1 fixtures, set AIDM_REVIEW_FILE to the existing private review JSON and AIDM_ODBC_DRIVER if different from Driver 17. The ODBC system driver is an existing prerequisite; the Python adapter is provisioned automatically. Offline synthetic smoke does not need SQL or an API key.

## Approved checkpoint

ALEK supplies an owner-reviewed approval JSON and the unmodified ci-receipt.md artifact from the successful canonical Windows run for the exact accepted commit. The approval is a local operator attestation, not an online verification of a GitHub artifact's signature. Independently verify the GitHub run and accepted stories before supplying it.

DES-030.8: a documentation-only or VERSION-only PR may have a green lightweight CI gate without a Windows regression receipt. **Never deploy from that gate or from the base's receipt.** After a VERSION checkpoint merges, the exact merged SHA must pass full Windows regression. If needed, manually dispatch `AIDM Windows regression` on main with `target_sha` set to the exact accepted SHA. Download `aidm-regression-<run-id>-<attempt>` and verify the successful full job, the receipt's tested and expected SHA, clean source and focused/Python/Node success. The stable PR gate continues to bear the historical check name; the Windows job is named `Full Windows deterministic regression`. No lightweight route uploads a deployment receipt.

A VERSION + documentation change can receive combined lightweight PR validation, but this does not change the controller's stricter internal checkpoint provenance: PEQUOD still requires a VERSION-only accepted commit. Use a separate version-only checkpoint for deployment. The formal release owner GO and annotated exact tag requirements are unchanged. If the current main base has only lightweight CI, dispatch full regression for that exact base before requesting a version shortcut.

Example (placeholder SHA; replace with actual reviewed values):

```json
{
  "sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "version": "0.3.1",
  "kind": "internal",
  "accepted_stories": ["AIDM-DES-030.4"],
  "ci_receipt": "ci-receipt.md"
}
```

The internal checkpoint must be a version-only accepted commit on origin/main (0.3.1–0.3.12). No automatic commit, tag, push or public release occurs. A formal v0.4.0 deployment additionally requires kind=formal, owner_go=true and an exact annotated tag. Publication and formal release acceptance remain separate.

From the normal developer checkout, run one command:

```text
python -m aidm.local_release deploy --approval C:\path\approval.json --confirm-idle
```

Only use --confirm-idle after confirming the existing service has no active expedition or encounter that needs preservation. Existing game state is in memory; this prototype cannot transparently migrate an active session. SQL and private review data are not changed. An unrelated listener is never force-killed; the controller reports a blocked port. Initial adoption requires the legacy unmanaged service to have been stopped normally.

Other modes (same entry point):

```text
python -m aidm.local_release dry-run --approval C:\path\approval.json
python -m aidm.local_release status
python -m aidm.local_release start
python -m aidm.local_release restart --confirm-idle
python -m aidm.local_release stop --confirm-idle
python -m aidm.local_release rollback --confirm-idle
```

Dry-run checks cached accepted-source provenance and approval without fetching, installing or writing state. Deploy fetches main noninteractively, verifies provenance and stages a separate clean detached checkout. Per-build virtual environments reuse the pinned manifest fingerprint; restart does not fetch or install. No developer working tree is reset. Runtime logs, isolated builds, receipts and managed process state live in %LOCALAPPDATA%/AIDM (override --root outside the checkout). The default port is 8000; use the same configured port consistently. A private per-run stop marker and heartbeat are used instead of killing PIDs. A stale deployment lock is a fail-closed condition: confirm no controller operation is active before removing that lock.

With a review file configured, `deploy`, `start`, `restart` and `rollback` first check its spatial data and stop with `SPATIAL_...` and a `diagnostics` list if any battle lacks reviewed movement; the running build is not touched. After a start the controller confirms that all six movement battles are offered, and `status` reports `movement_battles`. A live-model runtime without a review file is refused. See [DES-018.7.4](MANDATORY_MOVEMENT_DES_018_7_4.md).

The controller verifies /health, /status, exact SHA and version and browser asset availability without starting combat or making paid provider calls. The current pointer changes only after smoke passes. On candidate failure it attempts verified restoration of the previously running build; failure to confirm shutdown or recovery reports DEGRADED. No schema or live-session rollback is implied. Console JSON and per-operation receipts include status, target, active identity where known, CI reference and rollback outcome. The optional private URL is configuration, not proof of reachability. No secrets or private game data are included.

## Development candidate and BON test

Before a version-only iteration checkpoint exists, test a clean isolated story checkout with its actual SHA and VERSION, normal-user Python 3.12 and pinned requirements-local.txt. A normal-user launch of a candidate is possible using aidm.local_runtime with --expected-sha, --expected-version, --runtime-dir (outside source) and optionally --review. Do not set --internal-checkpoint on an unaccepted development candidate. This is not a release promotion.

BON scope: desktop and Android private browser header shows actual runtime version, seven-character SHA and classification; compare with /status. Refresh/reconnect after a version change; unavailable/invalid status clears the old version to UNKNOWN. No repeated combat UAT. COSTA owns exact-source Windows CI and normal-user PEQUOD operational acceptance (clean install, repeat start, busy port, failed candidate, rollback and receipt). Do not merge based only on this document.
