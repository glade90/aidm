# AIDM technical logging — AIDM-DES-035.1

**Purpose:** first technical logging slice, not full observability/replay.  
**Authority:** Golden Braid Engineering Standards §13; secrets §12; build identity §8.5.  
**Change Log:** 2026-11-17 COSTA — initial rotating logger, trace timing and fake SQL hook.

## Setup and usage

From the repository root, at process startup (the Meta Service does this):

```python
from aidm.config import load_config
from aidm.logging import configure_logging, log, execute_logged, close_logging

settings = load_config()
configure_logging(level=settings.log_level)  # default INFO, path logs/technical.log

class Expedition:
    def explore(self):
        log.info("The party enters a corridor")

Expedition().explore()
close_logging()  # orderly shutdown
```

The same `log` instance is imported everywhere; it lazily configures its default rotating file if first used without explicit startup configuration. **Do not configure handlers per component.** The local file is `logs/technical.log`, rotated at 10 MiB with five backups by default. Console output is opt-in (`console=True`). The default INFO level suppresses DEBUG and TRACE; select DEBUG or TRACE explicitly. Paths, max_bytes, backup_count and slow_ms are configurable. Logs are excluded by `.gitignore`. An unreadable log destination fails visibly instead of silently discarding diagnostics. Every line uses UTC ISO8601 time, emoji severity and the origin `Class.method` or `module.function`.

```python
@log.trace_calls(slow_ms=500)
def validate_move():
    # No automatic logging of args, kwargs or return values.
    return True

@log.trace_class  # optional class-wide instrumentation, excluding dunder methods
class Cartographer:
    def reconcile(self):
        return True

with log.correlation("turn-42"):
    log.info("Step validated")
```

TRACE records `enter`, `exit`, elapsed milliseconds, nested depth and exceptions by **type only**; slow execution emits a warning even at INFO. The decorator handles synchronous Python functions only. Never pass secrets or untrusted text to log methods. `log.error(f"{exc}")` may leak: log exception **type only**. Multi-line messages are escaped onto one technical log line. `log.critical` is also available; no English severity names appear in the rendered severity field.

## Executed SQL hook — fake or future real adapter

```python
result = execute_logged(fake_cursor, "SELECT * FROM doors WHERE room_id=?", (51,))
```

`execute_logged()` calls the supplied DB-API-like `execute()` **before** logging a success/failure with DDL/DML/READ category, SQL template, elapsed milliseconds and bind **types**, never bind values. Failure records include the exception **type**, not raw error text. Single-quoted inline literals are masked as a precaution. **Always use parameter placeholders**, because this is not a SQL parser or general-purpose secret scrubber. Actual database integration (including transaction/rowcount capture) belongs to the later DB adapter Story; do not assume all database paths are instrumented yet.

## Structured metadata and future integrations

Each Python `LogRecord` carries `caller`, `correlation_id`, `exception_type`, `span_depth`, `version`, `source_sha`, `build_id`, `release_kind`. When build identity isn't available, fields report `UNKNOWN`. To integrate DES-030.1's sole authoritative identity source, register its already-established provider with `set_identity_provider(callable)`; do **not** invent a second version file or SHA. A provider failure also yields `UNKNOWN`.

## Test and scope boundaries

`python -m aidm.test_runner` runs colocated `aidm/test/test_logging.py` together with the existing suite, writing distinct Git-ignored reports under `reports/test-runs/` (DES-028.1). Tests cover two unrelated classes and a free function, INFO/DEBUG/TRACE filters, emoji and Unicode formatting, rotation, trace decorator/class, slow warning, exceptions and secret omission, fake DDL/DML/SELECT/error, correlation and build metadata.

**Deferred by this first slice:** actual DB-driver integration and transaction logging, per-component overrides and routing, multi-process safe rotation (a separate per-process file or central listener is required), framework-wide instrumentation, full replay JSONL and canonical events/turn journals. Build identity, CI and live-provider metrics have since been added (see the later sections and [Versioning](VERSIONING.md)); `UNKNOWN` now means that the identity really could not be found. These deferred areas remain governed by §13 and follow-up Story scope; this module is neither a game-event authority nor a secret-redaction guarantee for arbitrary input strings.

## DES-035.2 — first-increment model and tool telemetry

Use the existing shared logger and context-local correlation ID. This is an
explicit **synchronous, provider-neutral adapter**, demonstrated with fake
providers/tools; no live model, combat, DB or other runtime path is wired by
this story. No API charge and no automatic retry, tool execution or pricing
lookup. The caller remains responsible for execution, authority, validation,
retry policy and supplying host-owned metadata.

```python
from aidm.telemetry import (
    ModelRequest, ModelResult, TaskIdentity, Usage, WorkflowTelemetry,
)

task = TaskIdentity("CB-06", "fake", "offline-model",
                    "aidm/combat/modifiers.py", "ModelModifierAgent.evaluate",
                    agent="CombatAgent", contract="modifier-v1")
workflow = WorkflowTelemetry("turn-42")
with workflow.scope():
    reply = workflow.model_call(
        task, ModelRequest("exact composed instruction", {"kind": "ATTACK"}),
        lambda request: ModelResult({"status": "OK"}, Usage(12, 5), 1),
        validate=lambda result: result["status"] == "OK",
    )
    result = workflow.tool_call("example", {"count": 2},
                                lambda request: request["count"],
                                request_id="tool-1")
```

Each actual invocation emits a structured `llm.call` or `tool.call`
event in the shared technical logger; `configure_logging(json_path=...)`
also exposes its structured `telemetry` object. Workflow summary aggregates
known input/output tokens and reported model tool calls, separately from
executed tools. Missing values are UNAVAILABLE, with unknown-call counts;
a partial known subtotal is not a full total. Cost is USD supplied by the
caller as Decimal with ACTUAL/ESTIMATED provenance; summaries distinguish
MIXED and unknown contributions. No token guesses or model-price assumptions.
Elapsed duration uses an injected monotonic clock. Attempt and request IDs
are supplied by the host (or a new request ID generated for an initial
call), not inferred retries. Validators can reject without committing a tool;
exceptions propagate, with only type/outcome recorded. Build identity comes
from DES-030.1's existing logger provider. Instruction SHA256 is computed
from the exact composed instruction string passed to the wrapper. Prompt
character count is instruction length plus compact JSON payload length, not a
provider-token count or a claim about its wire envelope. Metadata values,
including source path/symbol, contract, references and identifiers, must be
host-controlled, never copied from untrusted content or credentials. Optional
ResourceIdentity values explicitly hold resource ID, revision and SHA256;
unknown resources remain UNAVAILABLE. Legacy inline prompts need no loader.

### Restricted local diagnostic trace

```python
from pathlib import Path
from aidm.telemetry import TraceConfig, WorkflowTelemetry

policy = TraceConfig(
    "turn-42", Path("logs/telemetry-traces"),
    allowed_fields=frozenset(("kind", "status", "count")),
    allowed_text=frozenset(("ATTACK", "OK")),
)
workflow = WorkflowTelemetry("turn-42", trace=policy)
# Use workflow.scope(), model_call and tool_call as above.
```

No trace file or directory is created unless that exact correlation is
explicitly selected. The host chooses the owner-private local directory;
use logs/ or an external private runtime directory. New files use unique
names ending .telemetry.jsonl, exclusive creation, and mode 0600 on POSIX;
the directory must not be group/other accessible on POSIX. On Windows the
operator must configure restrictive inherited ACLs; this increment does not
modify ACLs or claim enterprise access-control enforcement. Trace is
Git-ignored. Never place it in public/shared/cloud-synced storage.
Each JSON line has sequence, UTC timestamp, event, correlation and build
identity. Request/response, validation, completed and tool events appear
in execution order. Only explicitly allowlisted JSON fields and enumerated
safe string values are retained. Sensitive field names are denied even
if listed; arbitrary free text, instructions, hidden state, credential
fields and unsupported object representations are omitted/redacted.
Host authors must allowlist only reviewed non-sensitive fields, not
user/model-controlled identifiers, private values or credentials.
This is deliberately not a general-purpose secret detector, and it
does not capture raw prompts even in trace mode. Trace writing is
synchronous and I/O errors are visible; do not automatically retry a tool
whose result or diagnostic write failed. Single-thread workflow only.

Diagnostic traces are **not deterministic replay**: no game-state
snapshots, SQL transaction reconstruction, full raw model envelopes,
canonical event replay, production retention/security integration,
real provider billing extraction or player-safe exports. Follow-up
integration should use the same existing task bindings and logger
without changing prompt behavior.


## DES-035.4 — real Responses API audit receipts

The existing ResponsesBraiderRuntime and OpenAIResponsesPolicy now use
DES-035.2 WorkflowTelemetry, without any second provider request or change to
the submitted prompt/JSON, store:false, validation rules, retry limits or
combat authority. Braider remains project-neutral. The provider bridge is
AIDM-owned, synchronous, and lazily scoped to the existing combat turn.
Each attempted HTTPS request produces one server-only llm.call receipt
with exact build identity (from the existing logger), correlation, parent
turn request ID, encounter/round when known, local request ID, attempt,
host-owned DES-042.2 task ID (DM-01, CB-01..09, LG-01/02), operation, source/contract, actual instruction SHA256 and character
length. Provider-returned request header x-request-id, response ID, returned
model, status, created_at, HTTP status and reported input/output/total usage
are retained when available, including cached/reasoning tokens when reported.
Output budget, store flag, and extracted response text length are also recorded.
Provider elapsed milliseconds measure the actual
transport; wrapper elapsed also includes existing response extraction.
Cost remains UNAVAILABLE unless independently reported. The receipt distinguishes
LIVE_RESPONSES_HTTPS (configured unpatched HTTPS path) from INJECTED_TRANSPORT;
neither a mock test nor a transport label alone proves a paid provider call.
A transport error, incomplete response and domain rejection are distinct.
The existing domain validators emit llm.domain_validation keyed to the same
local request ID, without exception messages or private rule/model text.
Retries have their own receipts; no automatic retry added. VIEW_LOG and
already accepted action replay execute no provider call and produce no receipt
or trace. One workflow summary aggregates reported usage, including failed
validation attempts. Missing fields remain UNAVAILABLE (build UNKNOWN per
DES-030.1). Diagnostic sink failures emit a sanitized warning and stderr fallback when available and
must not turn completed provider/committed operations into retries; incomplete
diagnostics are not evidence of absence.

### Owner release smoke (PEQUOD)

After ALEK's approved release is deployed, use the managed runtime's existing
private logs directory. The exact active runtime path is in
%LOCALAPPDATA%/AIDM/current.json current.spec.runtime. Normal logs:
logs/technical.log and logs/technical.jsonl (rotating, no player HTTP route).
For one **explicitly authorized** paid battle test, set process/user
AIDM_TRACE_NEXT_TURN=1 before starting the approved AIDM service in live mode.
Use the existing environment mechanism, not a key in source or chat. For the
managed development runtime, the existing runtime settings.env may contain only
the additional non-secret line AIDM_TRACE_NEXT_TURN=1; process environment wins.
Do not overwrite other settings. Stop/restart AIDM only at a saved/idle boundary.
The switch is per-process; remove this line or set it to 0 after the smoke.
The first provider-bearing combat turn in that process consumes the one-shot
switch; START without provider activity, VIEW_LOG and replay do not consume it.
Finish/save current work before restarting. Ensure runtime directory and logs
have restrictive owner ACLs (Windows) or private permissions (POSIX).
The restricted JSONL file is under logs/provider-traces; it contains metadata
and allowlisted fields only, never raw prompts, private context, full output,
credentials or provider error bodies. Clear the environment switch after
the smoke so future process starts do not re-arm it.

Play one reviewed B1 round. Inspect the local technical JSONL receipt(s) and
the trace file for the same correlation: expected LIVE_RESPONSES_HTTPS,
completed, returned model, request/response ID, usage, UTC, elapsed, source
SHA and instruction hash; domain validation/retry and ordered events where
applicable. Compare available provider-side request ID/usage evidence if
the provider dashboard permits it. No invented individual billing match.
Opening the existing combat log must not add llm.call receipts. Record
actual source/receipt IDs and limitations in ALEK acceptance (not raw payloads).
This is diagnostic evidence, not a deterministic state replay, production
retention system or new tool execution path. No changes to architecture:
same Braider, Responses API, shared logger and DES-035.2 trace boundary.


### DES-035.4 correction — managed server log durability

BON's live S25 test proved real provider receipt metadata in the restricted
trace, but both ordinary runtime files were empty. The precise cause in that
PEQUOD process is not yet established. The owned logger now explicitly clears
its disabled flag on configuration; structured audit events use the existing
rotating handlers regardless of the ordinary diagnostic verbosity, preserving
their true severity and leaving ordinary info/debug filtering unchanged.
The managed runtime writes and verifies a unique metadata-only
runtime.audit_ready probe in **both** files during preparation and ASGI
lifespan startup (after Uvicorn configuration). A dropped probe blocks startup
before provider calls; TECHNICAL_AUDIT_SINK_UNAVAILABLE is a safe diagnostic.
This proves actual file emission rather than merely that handlers created empty
files. No provider request, player-facing endpoint or new logging system
is involved. If the sink fails later, best-effort diagnostics remain visible
where possible without causing model retries or re-executing game operations.

The offline regression launches a real loopback Uvicorn server with the managed
RuntimeFileLogger and a fake transport, completes two synthetic rounds,
matches receipt count to transport invocations, checks first-turn trace and
second-turn ordinary receipts, and verifies VIEW_LOG/replay do not add receipts.
It is not evidence of live provider or PEQUOD acceptance. Retest the corrected
candidate in the isolated PEQUOD UAT runtime: check both files for startup
probes before any paid calls; complete a reviewed battle round with trace,
then verify ordinary receipts continue after the trace is consumed, and
VIEW_LOG adds no provider receipt. Capture the exact source and safe evidence;
no raw prompt or private response dump is needed.


### DES-035.4 explicit full-payload one-shot trace

Metadata-only remains the default. The separately opted-in
AIDM_TRACE_FULL_PAYLOAD=1 requires development mode, AIDM_DEBUG=true,
AIDM_LIVE_LLM=1 and AIDM_TRACE_NEXT_TURN=1. This mode can contain private
player text, rules context and model prose; do not use production, shared or
synced folders. Existing ordinary logs remain metadata-only. Full trace uses
the existing restricted workflow writer, under the user's local state
directory, not the checkout. On Windows create/verify the owner-private
directory and inherited ACLs with icacls before starting; on POSIX the
writer checks private directory permissions and creates exclusive 0600 files.
The operator must ensure the entire path is local, non-synced and protected.

New private-only rows:
- llm.debug.request: exact UTF-8 request body, rendered instructions and input text.
- llm.debug.response: exact successful HTTP response body where available and decoded response.
- llm.debug.extracted: exact extracted model text, diagnostic JSON-decode status and proposal.
- llm.debug.parse_failure: stage and exception type, bounded successful HTTP
  response body on wire decode failure if UTF-8; never HTTP error body.
- Existing llm.domain_validation rows: allowlisted DM/ROUND_PLAN reason, request/attempt
  correlation; actual validator remains authoritative, diagnostic JSON decode
  is not domain validation (the exact text preserves duplicate keys).

No headers, environment, request object, credential arguments or exception
messages are captured. If a known configured key or recognizable credential
pattern appears in content, omit that payload with SECRET_OMITTED rather than
claim a complete replay. This screening is not a guarantee against arbitrary
secrets entered as player text: do not enter credentials or unrelated private
data. Oversize payloads are omitted with SIZE_LIMIT; invalid non-UTF-8 body
not captured; injected transports may not provide wire body. Diagnostic
failure remains best-effort and never causes provider/engine re-execution.
No provider store change. Keep trace only for the diagnostic, remove both
trace switches after the authorized turn, delete private traces after replay.
Do not paste raw traces in Airtable or PRs; share only minimal redacted
response and context needed for reproducing the validator.
