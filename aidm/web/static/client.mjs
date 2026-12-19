/* AIDM-DES-014.1 — testable, framework-free Meta /api/turn HTTP client.
 * The browser owns no Combat API, rules, world state or persistent game memory.
 * Change Log: 2026-11-20 DAVOS — correct native fetch receiver (browser failure).
 *             2026-11-20 DAVOS — AIDM-DES-025.2 optional combat turns.
 */

const STATUSES = new Set([
  "COMPLETED", "NEEDS_PLAYER_INPUT", "BLOCKED",
  "NEEDS_RULING", "ERROR", "HANDOFF",
]);
const ERROR_MESSAGE = "The Dungeon Master is unavailable. Check the local service and try again.";
const BAD_REPLY_MESSAGE = "The response could not be verified. You can try another turn.";
const RECOVERY_STOPPED = "Automatic combat recovery stopped. Your last verified state is retained. View the full combat log before issuing another action.";
const RECOVERY_DEFAULTS = Object.freeze({
  pollMs: 2000, maxPolls: 60, maxMs: 120000, readTimeoutMs: 10000,
});
const READBACK_STATUSES = new Set(["COMPLETED", "NEEDS_PLAYER_INPUT", "NEEDS_RULING"]);

// A same-encounter read must not regress the last verified public state.
// An unchanged version is legitimate (e.g. a clarification or failed turn).
function verifiedReadback(previous, view, recovering) {
  if (!view || view.encounter_id !== previous.encounter_id
      || !Number.isSafeInteger(view.current_round) || view.current_round < 1
      || !Number.isSafeInteger(view.state_version) || view.state_version < 0
      || !Number.isSafeInteger(view.log_next_cursor) || view.log_next_cursor < 0
      || typeof view.awaiting_player !== "boolean" || typeof view.terminal !== "boolean"
      || view.state_version < previous.state_version
      || view.log_next_cursor < previous.log_next_cursor
      || view.current_round < previous.current_round
      || (previous.terminal && !view.terminal)
      || (Array.isArray(previous.party_status) && !Array.isArray(view.party_status))
      || (view.awaiting_player && (typeof view.next_decision?.decision_token !== "string"
        || !view.next_decision.decision_token))) {
    return false;
  }
  if (recovering && (view.new_log_entries.some((entry, i, rows) =>
        !Number.isSafeInteger(entry?.seq) || entry.seq < 1 || entry.seq > view.log_next_cursor
        || (i > 0 && entry.seq <= rows[i-1].seq))
      || !Array.isArray(view.party_status)
      || view.party_status.some(actor => !actor || typeof actor.name !== "string"
        || !Number.isSafeInteger(actor.hp_current) || actor.hp_current < 0
        || !Number.isSafeInteger(actor.hp_max) || actor.hp_max < actor.hp_current))) {
    return false;
  }
  if (recovering && previous.clock) {
    if (!view.clock || !["clock_version", "completed_combat_rounds", "elapsed_game_seconds"]
      .every(k => Number.isSafeInteger(view.clock[k]) && view.clock[k] >= previous.clock[k])
      || view.clock.encounter_initial_game_seconds !== previous.clock.encounter_initial_game_seconds) {
      return false;
    }
  }
  return true;
}

export function createId(prefix) {
  if (!globalThis.crypto || typeof globalThis.crypto.randomUUID !== "function") {
    throw new Error("Secure browser identifiers are unavailable");
  }
  return `${prefix}-${globalThis.crypto.randomUUID()}`;
}

export class ChatApiClient {
  constructor({
    // Keep the native fetch call bound to its browser/global receiver.
    // Passing globalThis.fetch by reference and then calling this.fetcher()
    // can throw "Illegal invocation" before any POST reaches Uvicorn.
    fetcher = (url, options) => globalThis.fetch(url, options),
    idFactory = createId,
    sessionId,
    endpoint = "/api/turn",
    traceObserver = null,
    recovery = {}, // bounded read-only recovery; injectable timings for offline tests
  } = {}) {
    if (typeof fetcher !== "function" || typeof idFactory !== "function") {
      throw new TypeError("A fetch function and ID factory are required");
    }
    this.fetcher = fetcher;
    this.endpoint = endpoint;
    this.traceObserver = traceObserver;
    this.idFactory = idFactory;
    // The current Meta contract *echoes* the client's session ID; it does
    // not mint or persist one. Never claim this is authoritative game memory.
    this.sessionId = sessionId ?? this.idFactory("session");
    this.combatState = null;
    this.actionUncertain = false; // Must inspect trusted state before retry.
    this.uncertainAction = false; // Unlike RESET, cannot be reconciled by START.
    this.recovering = false;
    this.recovery = { ...RECOVERY_DEFAULTS, ...recovery };
  }

  async startCombat(fixtureId) {
    if (this.uncertainAction) return this.recoveryRequired();
    const result = await this._send("", {
      kind: "START", log_since_sequence: 0,
      ...(fixtureId === undefined ? {} : { fixture_id: fixtureId }),
    });
    if (result.combat && result.status !== "ERROR") {
      this.actionUncertain = false; // START can re-sync after uncertain RESET.
    }
    return result;
  }

  async resetCombat(fixtureId) {
    if (this.actionUncertain) return this.recoveryRequired();
    if (!this.combatState) {
      return {
        status: "NEEDS_PLAYER_INPUT", message: "Start a combat encounter first.",
        combat: null, simulated: false,
      };
    }
    const oldId = this.combatState.encounter_id;
    const result = await this._send("", {
      kind: "RESET", encounter_id: oldId, log_since_sequence: 0,
      ...(fixtureId === undefined ? {} : { fixture_id: fixtureId }),
    });
    // Do not claim a reset until the server returns a distinct encounter
    // and a fresh player decision. On an uncertain reset, block ACTION until
    // an explicit START re-sync (VIEW_LOG may now have a stale encounter id).
    if (result.combat && result.combat.encounter_id !== oldId
        && result.status !== "ERROR") {
      this.actionUncertain = false;
    } else if (result.status === "ERROR") {
      this.actionUncertain = true;
    }
    return result;
  }

  async viewCombatLog() {
    if (this.recovering) return this.recoveryRequired();
    return this._readCombatLog();
  }

  async _readCombatLog({ automatic = false, readTimeoutMs = null } = {}) {
    const previous = this.combatState;
    if (!previous) {
      return {
        status: "NEEDS_PLAYER_INPUT", message: "Start a combat encounter first.",
        combat: null, simulated: false,
      };
    }
    const request = { kind: "VIEW_LOG", encounter_id: previous.encounter_id, log_since_sequence: 0 };
    // Polling must not create diagnostic history comments or change gameplay.
    // A timed-out read cannot adopt a late response after the recovery window.
    let result;
    if (readTimeoutMs !== null) {
      const abort = new AbortController();
      let timer;
      try {
        result = await Promise.race([
          this._send("", request, { trace: false, adoptCombat: false, signal: abort.signal }),
          new Promise(resolve => {
            timer = setTimeout(() => {
              abort.abort();
              resolve({ status: "ERROR", message: RECOVERY_STOPPED,
                combat: null, simulated: false, readTimedOut: true });
            }, readTimeoutMs);
          }),
        ]);
      } finally {
        clearTimeout(timer);
      }
    } else {
      result = await this._send("", request, { trace: !automatic, adoptCombat: false });
    }
    // Meta explicitly returns BLOCKED/TIMEOUT without a view while the original
    // worker is still running. No status other than a verified read unlocks it.
    if (!READBACK_STATUSES.has(result.status)) return { ...result, combat: null };
    if (this.combatState !== previous || !verifiedReadback(previous, result.combat, this.actionUncertain)) {
      return { ...this.badReply(result.correlationId), combat: null };
    }
    this.combatState = result.combat;
    this.actionUncertain = false;
    this.uncertainAction = false;
    return { ...result, reconciled: true };
  }

  // Only call following a correlated Meta timeout/pending response. Never
  // resend ACTION/DECLARE or generate a new action ID. Stop at a fixed wall
  // time/attempt budget, retaining uncertainty on outage or invalid readback.
  async recoverCombatOutcome() {
    if (!this.uncertainAction || this.recovering) return this.recoveryRequired();
    this.recovering = true;
    const { pollMs, maxPolls, maxMs, readTimeoutMs } = this.recovery;
    const deadline = performance.now() + maxMs;
    try {
      for (let i = 0; i < maxPolls; i++) {
        const remaining = deadline - performance.now();
        if (remaining <= 0) break;
        const result = await this._readCombatLog({
          automatic: true, readTimeoutMs: Math.min(readTimeoutMs, remaining),
        });
        if (result.reconciled) return result;
        const pending = result.status === "BLOCKED" && result.errorCode === "TIMEOUT";
        const timedOut = result.readTimedOut ||
          (result.status === "ERROR" && result.errorCode === "TIMEOUT");
        if (!pending && !timedOut) break;
        if (i + 1 < maxPolls) {
          const delay = Math.min(pollMs, Math.max(0, deadline - performance.now()));
          if (delay > 0) await new Promise(resolve => setTimeout(resolve, delay));
        }
      }
      return { status: "ERROR", message: RECOVERY_STOPPED, combat: null, simulated: false };
    } finally {
      this.recovering = false;
    }
  }

  recoveryRequired() {
    return {
      status: "BLOCKED",
      message: "A previous combat outcome may still be completing. View the full combat log before another action.",
      combat: null, simulated: false,
    };
  }

  async send(message) {
    if (!this.combatState) return this._send(message, null);
    if (this.actionUncertain) return this.recoveryRequired();
    if (this.combatState.terminal) {
      return {
        status: "BLOCKED", message: "Combat has ended. View the log for the outcome.",
        combat: this.combatState, simulated: false,
      };
    }
    const decision = this.combatState.next_decision;
    if (!decision || !this.combatState.awaiting_player) {
      return {
        status: "NEEDS_PLAYER_INPUT", message: "No player decision is currently ready. View the log.",
        combat: this.combatState, simulated: false,
      };
    }
    const declaration = ["PARTY_DECLARATION", "PARTY_CLARIFICATION", "ACTOR_CLARIFICATION"].includes(decision.input_kind);
    const result = await this._send(message, {
      kind: declaration ? "DECLARE" : "ACTION",
      encounter_id: this.combatState.encounter_id,
      ...(decision.actor_id !== null && decision.actor_id !== undefined ? { actor_id: decision.actor_id } : {}),
      decision_token: decision.decision_token,
      expected_encounter_version: this.combatState.state_version,
      client_action_id: this.idFactory("action"),
      log_since_sequence: this.combatState.log_next_cursor,
    });
    if (result.status === "ERROR" || (result.status === "BLOCKED" && !result.combat)) {
      this.actionUncertain = true;
      this.uncertainAction = true;
    }
    return { ...result, combat: result.status === "ERROR" ? null : result.combat,
      recoverableTimeout: this.uncertainAction
      && result.errorCode === "TIMEOUT"
      && ((result.status === "ERROR" && result.httpStatus === 504)
          || (result.status === "BLOCKED" && result.httpStatus === 200)) };
  }

  async _send(message, combat, { trace = true, adoptCombat = true, signal } = {}) {
    const correlationId = this.idFactory("turn");
    if ((combat === null || ["ACTION", "DECLARE"].includes(combat.kind))
        && (typeof message !== "string" || !message.trim())) {
      return {
        status: "NEEDS_PLAYER_INPUT", message: "Please enter a message.",
        correlationId, sessionId: this.sessionId, simulated: false,
      };
    }

    let diagnostic = null;
    try { if (trace) diagnostic = this.traceObserver?.(correlationId, message || combat?.kind); } catch { /* optional */ }
    try {
      // The ONLY game network call made by this client.
      const response = await this.fetcher(this.endpoint, {
        method: "POST",
        ...(signal ? { signal } : {}),
        headers: { "Content-Type": "application/json", ...(diagnostic ? {"X-AIDM-Trace-Key": diagnostic.key} : {}) },
        body: JSON.stringify({
          ...((combat === null || ["ACTION", "DECLARE"].includes(combat.kind)) ? { message } : {}),
          session_id: this.sessionId, correlation_id: correlationId,
          ...(combat !== null ? { combat } : {}),
        }),
      });

      let body;
      try {
        body = await response.json();
      } catch {
        return this.badReply(correlationId);
      }
      if (!body || typeof body !== "object") return this.badReply(correlationId);

      // Meta can issue a fresh correlation on invalid 422 input, as that
      // request never reached the typed player-turn handler.
      if (response.status === 422 && body.status === "NEEDS_PLAYER_INPUT") {
        return {
          status: "NEEDS_PLAYER_INPUT",
          message: "Please check your message and try again.",
          correlationId, sessionId: this.sessionId, simulated: false,
        };
      }

      // Never attach a reply to the wrong conversation or turn.
      if (body.session_id !== this.sessionId
          || body.correlation_id !== correlationId
          || !STATUSES.has(body.status)
          || (response.ok && body.status === "ERROR")
          || (!response.ok && body.status === "COMPLETED")) {
        return this.badReply(correlationId);
      }

      const approvedText = (
        typeof body.message === "string" && body.message.trim()
          ? body.message
          : typeof body.error?.message === "string" && body.error.message.trim()
            ? body.error.message
            : BAD_REPLY_MESSAGE
      );

      const combatView = body.combat && typeof body.combat === "object"
        && typeof body.combat.encounter_id === "string"
        && Number.isInteger(body.combat.state_version)
        && Number.isInteger(body.combat.log_next_cursor)
        && Array.isArray(body.combat.new_log_entries)
        ? body.combat : null;
      // A denial may correctly omit a combat view (e.g. wrong encounter).
      // But a purported successful typed combat response must include one.
      if (combat !== null && combatView === null
          && body.status === "COMPLETED") {
        return this.badReply(correlationId);
      }
      if (adoptCombat && combatView !== null && body.status !== "ERROR") this.combatState = combatView;

      return {
        status: body.status, message: approvedText,
        correlationId, sessionId: this.sessionId,
        simulated: body.simulated === true, combat: combatView,
        errorCode: typeof body.error?.code === "string" ? body.error.code : null,
        httpStatus: response.status,
      };
    } catch {
      // Never render raw network errors or backend tracebacks.
      return {
        status: "ERROR", message: ERROR_MESSAGE,
        correlationId, sessionId: this.sessionId, simulated: false,
      };
    } finally {
      try { diagnostic?.finish(); } catch { /* never affect gameplay */ }
    }
  }

  badReply(correlationId) {
    return {
      status: "ERROR", message: BAD_REPLY_MESSAGE,
      correlationId, sessionId: this.sessionId, simulated: false,
    };
  }
}

