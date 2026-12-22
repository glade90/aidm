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
    this.pendingRecovery = null; // Original turn identity, not a retry payload.
    this.recoveryUnavailable = false;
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
    if (this.uncertainAction) return this.recoveryRequired();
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

  async reconcileCombat() {
    const original = this.pendingRecovery;
    if (!original) return this.recoveryRequired();
    const result = await this._send("", {
      kind: "VIEW_LOG", encounter_id: original.encounterId,
      log_since_sequence: 0, reconcile_correlation_id: original.correlationId,
    });
    if (this.pendingRecovery === original && result.recovered) {
      this.actionUncertain = false;
      this.uncertainAction = false;
      this.pendingRecovery = null;
      this.recoveryUnavailable = false;
    } else if (result.recoveryState === "UNAVAILABLE") {
      this.recoveryUnavailable = true;
    }
    return result;
  }

  async viewCombatLog() {
    if (this.pendingRecovery && !this.recoveryUnavailable) {
      return this.reconcileCombat();
    }
    if (!this.combatState) {
      return {
        status: "NEEDS_PLAYER_INPUT", message: "Start a combat encounter first.",
        combat: null, simulated: false,
      };
    }
    const result = await this._send("", {
      kind: "VIEW_LOG", encounter_id: this.combatState.encounter_id,
      log_since_sequence: 0,
    });
    if (result.combat && result.status !== "ERROR" && result.status !== "BLOCKED") {
      // An uncorrelated read can display a journal, but cannot prove what
      // happened to a declaration whose exact receipt is unavailable.
      if (!this.pendingRecovery) {
        this.actionUncertain = false;
        this.uncertainAction = false;
      } else {
        // Next explicit journal request can check the original receipt again
        // if it was temporarily unavailable (e.g. a disconnected network).
        this.recoveryUnavailable = false;
      }
    }
    return result;
  }

  recoveryRequired() {
    return {
      status: "BLOCKED",
      message: "A previous combat outcome may still be completing. View the full combat log before another action.",
      combat: null, simulated: false,
    };
  }

  async send(message, speakerActorId = null) {
    if (speakerActorId !== null && !this.combatState?.available_speakers?.some(a => a.actor_id === speakerActorId)) {
      return { status: "BLOCKED", message: "Select an authorised player character or Party.",
        combat: this.combatState, simulated: false };
    }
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
    const declaration = ["PARTY_DECLARATION", "PARTY_CLARIFICATION", "ACTOR_CLARIFICATION",
      "REPLACEMENT_TARGET"].includes(decision.input_kind);
    const result = await this._send(message, {
      kind: declaration ? "DECLARE" : "ACTION",
      encounter_id: this.combatState.encounter_id,
      ...(decision.actor_id !== null && decision.actor_id !== undefined ? { actor_id: decision.actor_id } : {}),
      decision_token: decision.decision_token,
      expected_encounter_version: this.combatState.state_version,
      client_action_id: this.idFactory("action"),
      log_since_sequence: this.combatState.log_next_cursor,
    }, speakerActorId);
    if (result.status === "ERROR" || (result.status === "BLOCKED" && !result.combat)) {
      this.actionUncertain = true;
      this.uncertainAction = true;
      this.pendingRecovery = {
        correlationId: result.correlationId,
        encounterId: this.combatState.encounter_id,
        speakerActorId,
      };
      this.recoveryUnavailable = false;
    }
    return result;
  }

  async _send(message, combat, speakerActorId = null) {
    const correlationId = this.idFactory("turn");
    if ((combat === null || ["ACTION", "DECLARE"].includes(combat.kind))
        && (typeof message !== "string" || !message.trim())) {
      return {
        status: "NEEDS_PLAYER_INPUT", message: "Please enter a message.",
        correlationId, sessionId: this.sessionId, simulated: false,
      };
    }

    let diagnostic = null;
    try {
      // Receipt checks are not new gameplay turns or new diagnostic tabs.
      if (!combat?.reconcile_correlation_id) diagnostic = this.traceObserver?.(correlationId, message || combat?.kind);
    } catch { /* optional */ }
    try {
      // The ONLY game network call made by this client.
      const response = await this.fetcher(this.endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...(diagnostic ? {"X-AIDM-Trace-Key": diagnostic.key,
          ...(diagnostic.sessionKey ? {"X-AIDM-Trace-Session-Key":diagnostic.sessionKey} : {})} : {}) },
        body: JSON.stringify({
          ...((combat === null || ["ACTION", "DECLARE"].includes(combat.kind)) ? { message } : {}),
          session_id: this.sessionId, correlation_id: correlationId,
          ...(speakerActorId !== null ? { speaker_actor_id: speakerActorId } : {}),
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
      const original = combat?.reconcile_correlation_id;
      let recoveryState = null;
      let recovered = false;
      if (original) {
        const recovery = body.recovery;
        if (!recovery || recovery.correlation_id !== original
            || !["PENDING", "RESOLVED", "UNAVAILABLE"].includes(recovery.state)) {
          return this.badReply(correlationId);
        }
        recoveryState = recovery.state;
        if (recoveryState === "RESOLVED") {
          // The receipt must be for the same encounter and cannot roll back
          // a newer version or cursor already verified by this browser.
          if (!combatView || body.status === "ERROR"
              || combatView.encounter_id !== combat.encounter_id
              || combatView.state_version < this.combatState.state_version
              || combatView.log_next_cursor < this.combatState.log_next_cursor) {
            return this.badReply(correlationId);
          }
          recovered = true;
        } else if (combatView !== null || body.status !== "BLOCKED") {
          return this.badReply(correlationId);
        }
      }

      // Validate a receipt against the immutable original speaker, not the
      // current selector (or the read-only VIEW_LOG request's absent claim).
      const expectedSpeaker = original ? this.pendingRecovery?.speakerActorId ?? null : speakerActorId;
      const playerSpeaker = body.player_speaker ?? null;
      const responseSpeaker = body.response_speaker ?? null;
      const validSpeaker = (speaker) => speaker && typeof speaker.actor_id === "string"
        && typeof speaker.name === "string" && combatView?.party_status?.some(
          actor => actor.actor_id === speaker.actor_id && actor.name === speaker.name);
      if ((playerSpeaker !== null && (!validSpeaker(playerSpeaker) || playerSpeaker.actor_id !== expectedSpeaker))
          || ((!original || recovered) && expectedSpeaker !== null
              && !["ERROR", "BLOCKED"].includes(body.status) && playerSpeaker === null)
          || (responseSpeaker !== null && (!validSpeaker(responseSpeaker)
              || combatView?.available_speakers?.some(a => a.actor_id === responseSpeaker.actor_id)
              || (original && !recovered)))) {
        return this.badReply(correlationId);
      }
      if (combatView !== null && body.status !== "ERROR") {
        if (combat && ["ACTION", "DECLARE", "VIEW_LOG"].includes(combat.kind)
            && combatView.encounter_id !== combat.encounter_id) {
          return this.badReply(correlationId);
        }
        this.combatState = combatView;
      }

      return {
        status: body.status, message: approvedText,
        correlationId, sessionId: this.sessionId,
        simulated: body.simulated === true, combat: body.status === "ERROR" ? null : combatView,
        recoveryState, recovered,
        ...(playerSpeaker ? { playerSpeaker } : {}),
        ...(responseSpeaker ? { responseSpeaker } : {}),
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
