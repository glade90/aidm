# Patch 0.3.5.6 — intention simplification and local turn trace

Owner direction: no redesign of Meta, DM, CB01, CB02, CombatEngine or Geometry.
No SQL changes. Preserve the exact 0.3.5.5 mechanics and existing safety boundaries.

## Simplification

- DM remains the existing semantic router/read-only responder, but at a whole-party
  declaration it no longer vetoes an intended order with its own clarification.
  CB01 owns combat clarification. DM INFORMATION/UNKNOWN are read-only.
- Delete the special stationary-attack shortcut and actor-name regex draft gate.
  A new explicit CB01 row may replace its provisional row; automatic repair and
  inheritance cannot rewrite a prior explicit choice. Unaffected rows remain.
- Remove duplicate whole-plan validation in the planner; final acceptance and
  authoritative engine checks remain. Do not auto-accept a clarified order.
- Simplify versioned prompts and remove the obsolete ACTION_AFTER_REPAIR route
  prohibition. Keep current legal weapon/target, source authority, no secret
  enemy plans, pre-initiative validation and one attack economy.
- Share database-backed pronoun projection for DM, CB01 and CB05/LG02.
  Clarifications use names; ordinary queries and narration have verified facts.
- Suppress the stale pending prompt on information replies. The browser no
  longer appends a second question to the server's player-facing reply.

## Trace log — owner-corrected design

In the PEQUOD Control Panel (separate glade90/pequod repository, PR7), check
**AIDM HTML trace log** immediately below **AIDM live LLM (configured key/model
required)**. The checkbox defaults OFF. It applies on AIDM Start, Restart,
Deploy or Rollback using the existing service launch path; changing the box
does not stop or reconfigure a running game. The controller explicitly supplies
AIDM_HTML_TRACE=1 or 0. AIDM reads this host-owned environment setting at startup;
development mode only. No chat checkbox, browser request flag or dotenv opt-in.

Since 1 January 2027 (DES-001.4.2) the same setting adds lines marked "Referee" to
the combat journal: what each roll needed, an opponent's armour class and saving
throws, and why an effect prevented something or ended. They go to the journal
panel only, never into a DM message or a model request.

### DES-035.6 — session archive and selective export

The original monolithic report is superseded. When host tracing is armed,
every valid completed operation (including START, RESET, VIEW_LOG, read-only
information and errors) creates a numbered standalone HTML file. Malformed
HTTP requests remain outside the admitted-operation trace. The operation's
actual HTTP outcome and DM response are recorded separately from the worker
outcome; if the HTTP wait times out, the comment is exportable only after the
worker completes. An unfinished request is never silently re-executed.

Windows: `%LOCALAPPDATA%\AIDM\diagnostics\turn-traces`
POSIX: `~/.local/state/aidm/diagnostics/turn-traces`

Each trace session has its own private timestamp-and-random-ID directory:
`index.html`, `summary.json`, and `comment-000001.html`, etc. Admission order
determines numbering. The index and summary are small regenerable metadata;
completed comment HTML is immutable and self-contained. There is no network
dependency for offline viewing: embedded graphs, counters and CSS, expandable
recorded Python/LLM flow, timings, before/after snapshots, original input and
actual response, correlation/request IDs, retries, validations and errors.
Snapshots and call output are taken at existing authoritative boundaries;
this is not a full Python profiler or deterministic replay. RESET captures
the original encounter before and the resulting authoritative encounter after.

The live trace panel retains DES-035.5's graph, call hierarchy and comment
navigation. **Start New Trace** rotates the diagnostic capability only,
without making a game request, restarting the server or resetting the battle.
The prior trace remains selectable in the export session list. Numbering
starts again at one; an in-flight worker remains assigned to its original
trace. The page supports:
- Export Summary: lightweight metadata-only JSON (comment and correlation IDs,
  operations, HTTP/worker outcomes and timing, observed Python and physical
  provider call counts, retries, errors, validation and omitted-section counts).
- Export Selected: one HTML file or a ZIP of exactly the selected completed
  comments, with a matching index and summary.
- Export Entire Trace: ordered ZIP of all completed comments, index and summary.

Trace files contain private encounter and model payloads. The host startup
switch remains OFF by default; no browser flag can enable it. Export endpoints
are available only when armed and require an unguessable per-trace capability
sent in a header, never a URL, log entry or archive. Capabilities are scoped to
the admitted game session, retained in the current browser page and server
process (not persistent browser storage); after reload/restart previous files
remain accessible to the host operator via their private local directories.
Legacy direct API tracing without a capability is disk-only and game-session
isolated. No directory listing or file-path addressing is provided. The
summary excludes raw messages, prompts, responses, graphs and capabilities.
Verify restrictive owner-only Windows ACLs on the directory and parents, as
in DES-035.4. Review exports before sharing; avoid secrets in messages. Capture
caps and credential omission apply to all exports; no external scripts or
remote image requests. Retention is operator-managed. Unchecked launch writes
no new trace. One-shot JSONL audit remains independent.

Technical verification on PEQUOD: run a multi-round fixture with trace
enabled, including information, a failed/retried operation and RESET. Compare
summary counts and times against receipts/journal. Export one comment, a
non-contiguous selection, summary and entire session; extract and open offline,
check contents/exclusions and sizes. Start a new trace mid-battle, compare
HP, initiative, dice receipts, journal and GameClock before/after, and export
the original session again. With host trace off, confirm no archive or export.

### DES-035.7 — initial collapsed trace panel

When host diagnostics are armed, each fresh application load presents only
the collapsed **Show trace** rail (desktop) or toggle (stacked/mobile). The
battlefield and chat remain available. Expand/collapse is an independent
presentation choice for the current page: it does not arm, disarm, rotate or
interrupt collection, and a new combat operation never reopens the panel.
Reopening shows the current comment/history and completed archive/export
controls. With host tracing off the entire diagnostics sidebar remains hidden.
Existing private capability and archive rules above are unchanged.

## Acceptance

Offline regression checks deterministic behavior and capture fidelity with
transport doubles. It cannot prove language understanding. Owner/BON must
exercise the failed Round 4 utterances through the actual 0.3.5.6 production
routing and configured live model, examine the HTML tabs, and repeat varied
legitimate intentions. Do not mark DES-018.7 accepted on mocked output.
Prior delayed-missile precedence, timeout reconciliation and live latency
remain separate open issues. Do not release/merge without the exact-source gate.


## DES-035.8.1 additions: reading a trace for performance

These additions change what a trace records and how it is read; they change no
game, prompt, schema or model-call behaviour. Nothing here is on unless the
host trace is armed, except the one log line described below.

- **Movement stage.** `resolve_routes` is one Python row. Inside it each wave is
  a `resolve_side · wave N` row (actors, whether members were planned
  concurrently, concurrent planning seconds, wall seconds, a summary of every
  combatant's outcome with its reasons). Each movement-step model call is a
  model row labelled `LLM CB-02S · attempt N` (`CB-02S` is a host label for
  `task_operation: MOVEMENT_STEP`; it is not a prompt-registry task). The first
  round trip of a step records the full request; later round trips record only
  the items added since, with "[as in this step's first round trip]" in place
  of the rest. Opaque reasoning carry-over is recorded by length only. A failed
  or incomplete call is an error row that keeps the tokens it spent. Members of
  a wave run on threads named `combat-step_N` and appear under their wave.
  Geometry tool calls made while one step is planned (`stop_point`, slot
  preview) are summarised as `geometry_tool_s`, not itemised, so a movement
  round adds tens of rows rather than hundreds.
- **Row capacity.** The 400-row limit is unchanged. The last 60 rows are
  reserved for model calls: leaf Python rows stop at 340, so a busy round can no
  longer fill the page and hide the model calls that explain its time. The page
  notice states the reserve.
- **Log line.** Every movement stage writes
  `movement_timing step_stage actors= waves= round_trips= input_tokens=
  output_tokens= provider_s= geometry_tool_s= wall_s= unresolved=` whether or
  not a trace is armed. `provider_s` and `geometry_tool_s` add up every
  combatant, so with concurrent members they exceed `wall_s`.
- **Reading a trace.** `python -m aidm.trace_performance <session folder> ...
  [--json out.json] [--markdown out.md]` reads one or more session folders
  (read-only, no network) and reports, per comment and per task, the wall time,
  model time, application time outside model calls, concurrent overlap, tokens
  (including cached and reasoning), incomplete responses, HTTP deadline hits
  and a latency model (fixed seconds plus seconds per output token). When
  several folders are given the latency model is fitted to all of them. Time
  spent on a side-plan thread outside any recorded model call (movement-step
  calls in a build older than DES-035.8.1) is reported as the plan gap.
- **Offline benchmark.** `python scripts/benchmark_combat_round.py --sizes 4x4
  --repeat 3 --profile` times the application's own part of a declared round
  (real HTTP declaration, geometry, lighting, Bookkeeper, dice and settlement,
  with scripted zero-latency models) in daylight and darkness, with the HTML
  trace off and on. It measures the application, never the provider.

The analysis and the figures it produced are in
`docs/PERFORMANCE_REVIEW_035_8_1.md`.
