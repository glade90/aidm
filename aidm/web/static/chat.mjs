/* AIDM-DES-014.1 — DOM-only chat presentation; no game logic.
 * Every server string is displayed with textContent, never innerHTML.
 * AIDM-DES-025.2 adds source-verified combat log and start/view controls.
 */
import { ChatApiClient } from "./client.mjs";
import { monitorBuildIdentity } from "./build-identity.mjs";
import { mountLiveTrace } from "./live-trace.mjs";
import { mountGeoViewer } from "./geoviewer/viewer.mjs";

// These symbols are presentation-only. The server supplies a validated cue
// derived from real CombatEngine events; the DOM never diagnoses hit/HP/death.
const COMBAT_CUE_SYMBOLS = Object.freeze({
  HIT: "⚔️", MISS: "💨", FALL: "💀", HOLD: "✋",
  ROUND: "🔄", INITIATIVE: "🎲", MORALE: "🛡️",
  VICTORY: "🏆", DEFEAT: "💔", END: "🏁",
});

// Format authoritative values only; never decide a hit or damage in the DOM.
export function formatRoll(face, modifier, total, floorApplied = false) {
  const expression = `${face} ${modifier < 0 ? "-" : "+"} ${Math.abs(modifier)}`;
  return `${floorApplied ? `max(0, ${expression})` : expression} = ${total}`;
}

// Display elapsed campaign time, not a wall clock or a round-derived timer.
// Hours intentionally do not wrap at 24. Unsafe/missing data stays unavailable.
const CLOCK_UNAVAILABLE = "Game time: Unavailable · Battle start: Unavailable · Battle elapsed: Unavailable · Rounds completed: Unavailable";

export function formatGameClock(clock) {
  const fields = ["elapsed_game_seconds", "encounter_initial_game_seconds",
    "completed_combat_rounds", "clock_version"];
  if (!clock || typeof clock !== "object" || Array.isArray(clock)
      || !fields.every(key => Number.isSafeInteger(clock[key]) && clock[key] >= 0)
      || clock.elapsed_game_seconds < clock.encounter_initial_game_seconds) {
    return CLOCK_UNAVAILABLE;
  }
  const format = seconds => [Math.floor(seconds / 3600), Math.floor(seconds % 3600 / 60),
    seconds % 60].map(n => String(n).padStart(2, "0")).join(":");
  return `Game time: ${format(clock.elapsed_game_seconds)} · Battle start: ${format(clock.encounter_initial_game_seconds)} · Battle elapsed: ${format(clock.elapsed_game_seconds - clock.encounter_initial_game_seconds)} · Rounds completed: ${clock.completed_combat_rounds}`;
}

export function mountChat({
  documentRef = globalThis.document,
  client = new ChatApiClient(),
  recoveryDelay = () => new Promise(resolve => setTimeout(resolve, 2000)),
  maxRecoveryPolls = 30,
  confirmReset = (message) => (
    typeof globalThis.confirm === "function" ? globalThis.confirm(message) : true
  ),
  geoViewer = null,   // AIDM-DES-018.2.2 battlefield view; read-only, optional, never part of combat flow
  onCombatView = null, // AIDM-DES-018.2.3 optional observer (the lighting lab panel); never part of combat flow
} = {}) {
  const form = documentRef.getElementById("chat-form");
  const input = documentRef.getElementById("player-message");
  const inputLabel = documentRef.getElementById("player-message-label");
  const speakerSelect = documentRef.getElementById("active-speaker");
  const speakerControl = documentRef.getElementById("speaker-control");
  const button = documentRef.getElementById("send-button");
  const transcript = documentRef.getElementById("transcript");
  const status = documentRef.getElementById("service-status");

  if (!form || !input || !button || !transcript || !status) {
    throw new Error("Chat interface is incomplete");
  }
  const connection = status.parentElement;
  const startButton = documentRef.getElementById("combat-start");
  const resetButton = documentRef.getElementById("combat-reset");
  const selectButton = documentRef.getElementById("battle-select");
  const selectorPanel = documentRef.getElementById("battle-selector");
  const fixtureSelect = documentRef.getElementById("battle-fixture");
  const fixtureStatus = documentRef.getElementById("battle-selection-status");
  const logButton = documentRef.getElementById("combat-log");
  const combatStatus = documentRef.getElementById("combat-status");
  const gameClock = documentRef.getElementById("game-clock");
  const combatBoard = documentRef.getElementById("combat-board");
  const combatEvents = documentRef.getElementById("combat-events");
  const journalToggle = documentRef.getElementById("journal-toggle");
  const journalDetails = documentRef.getElementById("journal-details");
  let journalExpanded = false;
  const partyOutcome = documentRef.getElementById("party-outcome");
  const partyStatus = documentRef.getElementById("party-status");
  const shownEvents = new Set();
  let visibleEncounterId = null;
  let pending = false;
  let speakerEncounterId = null;
  let speakerOptions = [];
  let activeSpeakerId = null;

  function selectedSpeaker() {
    return speakerOptions.find(a => a.actor_id === activeSpeakerId) ?? null;
  }

  function updateInputLabel(view) {
    if (!inputLabel) return;
    const selected = selectedSpeaker();
    if (selected) inputLabel.textContent = selected.name + ":";
    else if (speakerControl && !speakerControl.hidden) inputLabel.textContent = "Party:";
    else {
      const next = view?.next_decision;
      inputLabel.textContent = view?.awaiting_player && typeof next?.input_label === "string"
        ? next.input_label : "Your message";
    }
  }

  function refreshSpeakers(view) {
    if (!speakerSelect || !speakerControl) { updateInputLabel(view); return; }
    if (speakerEncounterId !== view.encounter_id) {
      activeSpeakerId = null;
      speakerEncounterId = view.encounter_id;
    }
    speakerOptions = Array.isArray(view.available_speakers) && !view.terminal
      ? view.available_speakers.filter(a => typeof a.actor_id === "string" && a.actor_id.length
          && typeof a.name === "string" && a.name.length) : [];
    if (!selectedSpeaker()) activeSpeakerId = null;
    const option = (value, label) => {
      const node = documentRef.createElement("option");
      node.value = value;
      node.textContent = label;
      return node;
    };
    speakerSelect.replaceChildren(option("", "Party"),
      ...speakerOptions.map(a => option(a.actor_id, a.name)));
    speakerSelect.value = activeSpeakerId ?? "";
    speakerControl.hidden = speakerOptions.length === 0;
    updateInputLabel(view);
  }
  speakerSelect?.addEventListener("change", () => {
    const requested = speakerSelect.value;
    activeSpeakerId = speakerOptions.some(a => a.actor_id === requested) ? requested : null;
    speakerSelect.value = activeSpeakerId ?? "";
    updateInputLabel(client.combatState);
  });

  function setStatus(text, state = "ready") {
    status.textContent = text;
    if (connection) connection.dataset.state = state;
  }

  function addMessage(role, content, { kind = "normal", note = "", speakerName = null } = {}) {
    const item = documentRef.createElement("li");
    item.className = `message message--${role}`;
    if (kind === "error") item.className += " message--error";

    const speaker = documentRef.createElement("span");
    speaker.className = "speaker";
    speaker.textContent = speakerName ?? (role === "player" ? "You" : "Dungeon Master");
    const paragraph = documentRef.createElement("p");
    paragraph.textContent = content;
    item.appendChild(speaker);
    item.appendChild(paragraph);

    if (note) {
      const detail = documentRef.createElement("span");
      detail.className = "note";
      detail.textContent = note;
      item.appendChild(detail);
    }
    transcript.appendChild(item);
    // .chat-panel, not the <ol>, owns the actual vertical scrollbar.
    // Always follow new player and DM messages to the bottom.
    const transcriptScroller = transcript.parentElement ?? transcript;
    transcriptScroller.scrollTop = transcriptScroller.scrollHeight;
  }

  function setJournalExpanded(expanded) {
    journalExpanded = expanded;
    if (journalDetails) journalDetails.hidden = !expanded;
    if (journalToggle) {
      journalToggle.setAttribute("aria-expanded", String(expanded));
      journalToggle.textContent = expanded ? "Hide combat journal" : "Show combat journal";
    }
  }

  function showClock(clock) {
    if (!gameClock) return;
    const text = formatGameClock(clock);
    // Avoid repeated live-region announcements on read-only turns.
    if (gameClock.textContent !== text) gameClock.textContent = text;
  }

  function showUncertainClock() {
    if (!gameClock) return;
    const last = formatGameClock(client.combatState?.clock);
    gameClock.textContent = last === CLOCK_UNAVAILABLE ? last
      : last + " · Last verified — outcome uncertain";
  }

  function showCombat(view, { fullLog = false } = {}) {
    if (!view) return;
    showClock(view.clock);
    refreshSpeakers(view);
    try {
      geoViewer?.update(view);
    } catch (error) {   // presentation only: a viewer fault must never hide the journal or block play
      globalThis.console?.error?.("GeoViewer update failed", error);
    }
    try {
      onCombatView?.(view);
    } catch (error) {   // an observer fault must never hide the journal or block play
      globalThis.console?.error?.("Combat view observer failed", error);
    }
    if (!combatBoard || !combatEvents) return;
    if (visibleEncounterId !== view.encounter_id) {
      shownEvents.clear();
      combatEvents.replaceChildren();
      if (partyOutcome) partyOutcome.textContent = "";
      visibleEncounterId = view.encounter_id;
      setJournalExpanded(false);
    }
    // A successful cursor-zero VIEW_LOG is authoritative and ordered.
    // Rebuild to recover any previously missed older events without duplicates.
    if (fullLog) {
      shownEvents.clear();
      combatEvents.replaceChildren();
    }
    combatBoard.hidden = false;
    if (partyStatus && Array.isArray(view.party_status)) {
      partyStatus.textContent = view.party_status.map((actor) => {
        const down = actor.hp_current === 0 ? " (down)" : "";
        const marker = actor.hp_current === 0 ? "💀 " : "";
        const status = Array.isArray(actor.conditions) && actor.conditions.length
          ? ` [${actor.conditions.join(", ")}]` : "";
        const spells = Array.isArray(actor.prepared_spells) && actor.prepared_spells.length
          ? ` (prepared: ${actor.prepared_spells.join(", ")})` : "";
        return `${marker}${actor.name}: ${actor.hp_current}/${actor.hp_max} HP${down}${status}${spells}`;
      }).join(" · ");
    }
    if (logButton) logButton.disabled = pending;
    if (fixtureStatus && typeof view.fixture_id === "string") {
      fixtureStatus.textContent = [
        view.fixture_status ?? "UNVERIFIED",
        view.fixture_label ?? "Combat test fixture",
        view.fixture_id,
      ].join(" · ");
    }
    if (combatStatus) {
      const label = view.terminal ? "Encounter ended"
        : view.awaiting_player ? "Waiting for your decision" : "Rules check required";
      const modelLabel = view.intent_mode === "LIVE_LLM"
        ? "Live LLM enabled" : view.intent_mode === "OFFLINE_SCRIPTED"
          ? "Offline scripted intentions" : "Injected intention policy";
      combatStatus.textContent =
        `Round ${view.current_round} · ${view.phase_label} · ${label} · ${modelLabel}`;
    }
    for (const entry of view.new_log_entries ?? []) {
      if (!Number.isInteger(entry.seq) || shownEvents.has(entry.seq)) continue;
      shownEvents.add(entry.seq);
      const item = documentRef.createElement("li");
      const cue = Object.hasOwn(COMBAT_CUE_SYMBOLS, entry.cue)
        ? COMBAT_CUE_SYMBOLS[entry.cue] + " " : "";
      let text = `${cue}R${entry.round} · ${entry.phase}: ${entry.text}`;
      const roll = entry.roll;
      if (roll && Number.isInteger(roll.attack_face)) {
        text += ` | d20 ${formatRoll(roll.attack_face, roll.attack_modifier, roll.attack_total)}`;
      }
      if (roll && Number.isInteger(roll.damage_face)) {
        text += ` | damage die ${formatRoll(roll.damage_face, roll.damage_modifier, roll.damage_total, roll.damage_floor_applied)}`;
      }
      item.textContent = text; // No private HTML/raw journal insertion.
      combatEvents.appendChild(item);
    }
    // Only follow new entries in an open journal. The summary stays visible
    // and the outer page never moves just because a journal entry arrives.
    if (journalExpanded && journalDetails) {
      journalDetails.scrollTop = journalDetails.scrollHeight;
    }
    if (partyOutcome && view.terminal) {
      const party = (view.surviving_party_summary ?? [])
        .map((actor) => `${actor.name}: ${actor.hp_current}/${actor.hp_max} HP`)
        .join(" · ");
      const icon = view.outcome === "PARTY_VICTORY" ? "🏆"
        : view.outcome === "PARTY_DEFEAT" ? "💔" : "🏁";
      partyOutcome.textContent = `${icon} Outcome: ${view.outcome ?? "unknown"} · ${party}`;
    }
  }

  function combatReplyText(result) {
    // Meta already renders any current decision question once.
    return result.message;
  }

  function setPending(value) {
    pending = value;
    button.disabled = value || Boolean(client.actionUncertain);
    input.disabled = value || Boolean(client.actionUncertain);
    if (startButton) startButton.disabled = value || Boolean(client.uncertainAction);
    if (selectButton) selectButton.disabled = value || Boolean(client.uncertainAction);
    if (fixtureSelect) fixtureSelect.disabled = value || Boolean(client.uncertainAction);
    if (resetButton) resetButton.disabled = value || Boolean(client.uncertainAction) || !(client.combatState);
    if (logButton) logButton.disabled = value || !(client.combatState);
  }

  async function recoverAfterDeadline(initial) {
    if (!client.pendingRecovery || typeof client.reconcileCombat !== "function") return initial;
    showUncertainClock();
    setStatus("Combat still processing — checking original outcome…", "working");
    // Each poll is a read-only receipt check. Never retry the declaration.
    // Bound automatic polling; the journal button remains available afterward.
    for (let i = 0; i < maxRecoveryPolls; i++) {
      await recoveryDelay();
      const result = await client.reconcileCombat();
      if (result.recovered) return result;
      if (result.recoveryState === "UNAVAILABLE") return result;
    }
    return initial;
  }

  async function submit(event) {
    event?.preventDefault();
    if (pending || client.actionUncertain) return; // No duplicate or uncertain action.
    const message = input.value;
    if (!message.trim()) {
      input.focus();
      return;
    }

    setPending(true);
    setStatus("Waiting for Dungeon Master…", "working");
    // Snapshot identity at submission; selector remains usable while the
    // request is pending, but never relabels an existing transcript item.
    const submitted = selectedSpeaker();
    const submissionLabel = submitted?.name ?? (speakerControl && !speakerControl.hidden ? "Party" : null);
    addMessage("player", message, { speakerName: submissionLabel });
    input.value = "";

    try {
      const initial = await client.send(message, submitted?.actor_id ?? null);
      const result = await recoverAfterDeadline(initial);
      const failure = result.status === "ERROR" || Boolean(client.actionUncertain);
      const note = result.recovered ? "Recovered original turn"
        : result.simulated ? "Simulated · No dice, damage or HP changes"
        : result.status !== "COMPLETED" ? result.status.replaceAll("_", " ") : "";
      addMessage(result.responseSpeaker ? "npc" : "dm", combatReplyText(result),
        { kind: failure ? "error" : "normal", note, speakerName: result.responseSpeaker?.name ?? null });
      showCombat(result.combat);
      if (client.actionUncertain || (failure && !result.combat)) showUncertainClock();
      setStatus(client.actionUncertain ? "Outcome uncertain — read combat log before retrying"
        : failure ? "Unavailable — you may try again" : "Ready to send",
        failure || client.actionUncertain ? "error" : "ready");
    } catch {
      // Defensive boundary if an injected or future client itself throws.
      showUncertainClock();
      addMessage("dm", "The local chat request could not be completed.",
        { kind: "error", note: "ERROR" });
      setStatus("Unavailable — you may try again", "error");
    } finally {
      setPending(false);
      input.focus();
    }
  }

  async function runCombatControl(action, label) {
    if (pending) return;
    setPending(true);
    setStatus(label, "working");
    const previousEncounterId = client.combatState?.encounter_id;
    try {
      const result = await action();
      const didReset = label === "Resetting combat…" && result.combat
        && result.combat.encounter_id !== previousEncounterId
        && result.status !== "ERROR";
      if (didReset) {
        // Only clear the visible history after a confirmed replacement.
        // A failed/indeterminate reset must retain the old record.
        transcript.replaceChildren();
        input.value = "";
        shownEvents.clear();
        if (combatEvents) combatEvents.replaceChildren();
        if (partyOutcome) partyOutcome.textContent = "";
        visibleEncounterId = null;
      }
      const viewingLog = label === "Retrieving combat journal…";
      if (result.combat) {
        const fullLog = viewingLog && !result.recovered
          && result.status !== "ERROR" && result.status !== "BLOCKED";
        showCombat(result.combat, { fullLog });
        if (fullLog) {
          setJournalExpanded(true);
          if (journalDetails) journalDetails.scrollTop = 0;
        }
      }
      if (client.actionUncertain || (result.status === "ERROR" && !result.combat)) showUncertainClock();
      // Do not make a VIEW_LOG response look like a new combat action.
      if (!viewingLog || result.recovered) {
        addMessage(result.responseSpeaker ? "npc" : "dm", combatReplyText(result), {
          kind: result.status === "ERROR" ? "error" : "normal",
          note: result.recovered ? "Recovered original turn" : result.status,
          speakerName: result.responseSpeaker?.name ?? null,
        });
      }
      const unresolved = result.status === "ERROR" || client.actionUncertain;
      setStatus(unresolved
        ? (viewingLog && result.status === "BLOCKED" ? result.message
          : "Outcome uncertain — read combat log before retrying")
        : "Ready to send", unresolved ? "error" : "ready");
    } catch {
      showUncertainClock();
      addMessage("dm", "The encounter is unavailable; inspect the log before retrying.",
        { kind: "error", note: "ERROR" });
      setStatus("Outcome uncertain — read combat log before retrying", "error");
    } finally {
      setPending(false);
      // Opening a journal must not launch the phone keyboard or pull the
      // viewport to the composer. Focus its native disclosure button instead.
      if (label === "Retrieving combat journal…" && journalExpanded) {
        journalToggle?.focus();
      }
    }
  }
  function selectedFixture() {
    // The test/admin interface is a chooser, NEVER a rules or eligibility
    // authority. Backend independently rejects unsupported fixture IDs.
    return fixtureSelect ? fixtureSelect.value : undefined;
  }
  function selectedFixturePlayable() {
    if (!fixtureSelect) return true;
    // Options are rendered by trusted bootstrap, not client-supplied rules.
    const option = Array.from(fixtureSelect.options ?? []).find(
      (entry) => entry.value === selectedFixture()
    );
    return Boolean(option && !option.disabled && !option.parentElement?.disabled);
  }
  if (selectButton && selectorPanel) {
    selectButton.addEventListener("click", () => {
      if (pending) return;
      selectorPanel.hidden = !selectorPanel.hidden;
      selectButton.setAttribute?.("aria-expanded", String(!selectorPanel.hidden));
      if (!selectorPanel.hidden) fixtureSelect?.focus();
    });
  }
  if (startButton) {
    startButton.addEventListener("click", () => {
      if (!selectedFixturePlayable()) {
        setStatus("Selected B1 fixture is not verified or playable", "error");
        return;
      }
      return runCombatControl(
        () => client.startCombat(selectedFixture()), "Starting combat…"
      );
    });
  }
  if (journalToggle && journalDetails) {
    setJournalExpanded(false);
    journalToggle.addEventListener("click", () => {
      setJournalExpanded(!journalExpanded);
      if (journalExpanded) journalDetails.scrollTop = journalDetails.scrollHeight;
    });
  }
  if (logButton) {
    logButton.addEventListener("click", () => {
      if (pending) return;
      setJournalExpanded(true); // Existing retained events are immediately available.
      return runCombatControl(() => client.viewCombatLog(), "Retrieving combat journal…");
    });
  }
  if (resetButton) {
    resetButton.addEventListener("click", () => {
      if (!client.combatState || pending || client.uncertainAction) return;
      if (!selectedFixturePlayable()) {
        setStatus("Selected B1 fixture is not verified or playable", "error");
        return;
      }
      if (!confirmReset("Abandon the active combat and start a fresh selected test battle?")) {
        return;
      }
      return runCombatControl(
        () => client.resetCombat(selectedFixture()), "Resetting combat…"
      );
    });
  }

  form.addEventListener("submit", submit);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  showClock(null);
  setStatus("Ready to send");
  /** Re-read the player's combat view (read-only VIEW_LOG), e.g. after a referee control moved the encounter. */
  async function refreshCombatView() {
    if (pending || !client.combatState) return null;
    setPending(true);
    try {
      const result = await client.viewCombatLog();
      if (result.combat) showCombat(result.combat);
      return result;
    } finally {
      setPending(false);
    }
  }

  return { submit, addMessage, isPending: () => pending, refreshCombatView };
}

if (typeof document !== "undefined") {
  // Resolve relative to the actual same-origin module URL (bare or /aidm).
  const traceObserver = mountLiveTrace(document, new URL("../api/live-trace", import.meta.url).pathname);
  let geoViewer = null;
  try {
    geoViewer = mountGeoViewer(document);
  } catch (error) {   // the chat must stay usable even if the battlefield cannot start
    globalThis.console?.error?.("GeoViewer could not start", error);
  }
  const client = new ChatApiClient({ endpoint: new URL("../api/turn", import.meta.url).pathname, traceObserver });
  let lightingLab = null;   // DES-018.2.3: only present when the host enabled the lighting lab (the page carries its panel)
  const chat = mountChat({ client, geoViewer, onCombatView: (view) => lightingLab?.onView(view) });
  if (document.getElementById("lighting-lab")) {
    import("./lighting-lab.mjs").then(({ mountLightingLab }) => {
      lightingLab = mountLightingLab({
        document, endpoint: new URL("../api/lighting-lab/", import.meta.url).pathname,
        sessionId: () => client.sessionId, refreshView: () => chat.refreshCombatView(),
      });
      if (client.combatState) lightingLab?.onView(client.combatState);
    }).catch((error) => globalThis.console?.error?.("Lighting lab could not start", error));
  }
  monitorBuildIdentity(document.getElementById("build-identity"), {
    endpoint: new URL("../status", import.meta.url).pathname,
  });
}
