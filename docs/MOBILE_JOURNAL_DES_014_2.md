# DES-014.2 — Mobile combat chat and journal

Presentation-only change to existing /chat. The journal has a native accessible button, aria-expanded state and a hidden detailed section. Party HP, conditions and outcome stay outside that disclosure. Each new encounter collapses by default, incremental replies preserve the user's choice, explicit full-log retrieval opens the journal and rebuilds it from the cursor-zero public receipt in server order. Local expand/collapse never invokes Meta; full log uses the existing read-only VIEW_LOG through POST /api/turn. Failed retrieval retains previously received entries. New confirmed encounters replace old events. Full log focuses the disclosure rather than the textarea, so it does not reopen the mobile keyboard.

At widths up to 600px the left page padding provides a continuous minimum 28px native document-scroll gutter, not an overlay or custom gesture recognizer. Inner chat and open journal retain independent bounded vertical scrolling. Dynamic viewport units (with vh fallback) keep chat reasonably sized when browser chrome/keyboard changes. Desktop retains its existing general layout. No game, database, model, session or API changes.

## BON independent functional UAT
Use exact clean PR candidate on development /chat (ordinary synthetic 3v3 is sufficient; no repeat B1 UAT). On Samsung Android portrait:
1. Start battle; party status visible, journal collapsed. Send HOLD or target; chat readable, journal stays collapsed.
2. Swipe uninterrupted left gutter to top controls and composer, keyboard closed and open. Check no horizontal overflow or overlapping controls; inner transcript scroll still usable.
3. Open/close journal; verify retained ordered public events and latest updates. View full combat log: opens, retrieves full ordered events without new action/state mutation or keyboard reopening. Collapse again.
4. Confirm RESET/new encounter returns journal to collapsed and old events do not carry over. Check desktop smoke and native keyboard toggle.
Record actual observed device evidence and exact candidate SHA; Node fake DOM tests do not prove actual touch/keyboard behavior. No manual gameplay beyond minimal turns, no live LLM required.
