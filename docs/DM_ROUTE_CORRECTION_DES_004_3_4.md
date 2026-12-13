# DES-004.3.4 — DM route contract correction

## Evidence and limits
BON combined live PR78 candidate fac5a2a5520203702d7a8a940e111d01ed7eebe9, S25 round 1, 13 Dec 16:14–16:15 UTC. Two declaration correlations turn-a883ca6f-48ed-4b14-aee1-4aaf6f22bca8 and turn-0f36cfa2-972e-4aa3-b06a-68dcd6b2cbbb. Six HTTP200 completed transport-valid DM-01 responses rejected by DM_ROUTE; no CB-01. Prompt 1.4.0. Available evidence omits exact response JSON and validator reason. Existing restricted trace redacts response text by design. No claim that a reconstructed JSON object is an actual captured OpenAI output, nor that the exact live rejection is established. No extra provider calls.

## Prior corrections reviewed
4c19654e (DES-004.3.3) made ordinary conversational evidence advisory, but retained strict ACTION_HAS_ANSWER_OR_EVIDENCE. 16e60422 (DES-004.3.4) corrected clarification context, options and prompt 1.4.0; did not change validate_decision. Prior 0ea0a0f intentionally forbade action after invalid/uncertain interpretation or transport failure. That guard remains.

## Confirmed code-level mismatch and narrow correction
SCHEMA accepts a route ACTION, nullable answer and string-array evidence. A structurally valid first ACTION with null or blank answer and nonempty advisory evidence previously raised ACTION_HAS_ANSWER_OR_EVIDENCE. Evidence cannot grant authority; discard all of it on an otherwise valid ACTION. Route retains only ACTION, empty answer/evidence. The existing Combat specialist independently interprets the original player utterance and validates the plan; no generated reference/text becomes a command. Keep strict shape/duplicate/type/size checks, nonempty answer as conflicting ACTION_ANSWER_PRESENT and ACTION_AFTER_REPAIR guard. Do not coerce questions or ambiguous mixed proposals into commands. No prompt resource change, retry-budget change, alternate parser, framework or additional call.

## Regression and diagnostics
Constructed schema-valid ACTION with null answer plus known/unknown citations reproduces old code rejection; regression exercises actual configured DM response transport double and existing PartyPlan specialist/engine for nearest and explicit S25-style declarations. Illegal specialist order still cannot roll or mutate. Existing uncertainty/repair and information tests retained. These are synthetic contract reproductions, not verbatim PR78 rejected provider response.

Ordinary technical.jsonl and restricted trace domain receipt now include allowlisted validation_reason for DM_ROUTE rejection/error, correlated to exact request_id and attempt. No raw payload, prose, prompt, credentials or arbitrary exception string. The exact live reason can now be observed in normal telemetry if recurrence occurs. Keep store=false and trace privacy. Exact prior raw payload cannot be recovered from available receipts.

## Release and retest
Central main correction only after exact regression and acceptance under owner instruction. Bring current main into combined PR78 and refresh exact-source regression before BON retest. Do not merge superseded PR77 independently. Future branches start at corrected main. Verify actual provider/DM_ROUTE first attempt/CB-01/committed round and original question/no-action cases. Record each of 041.4/041.5/041.6 independently; no synthetic UAT substitution. DES-004.3.4 is not closed until actual live failure diagnosed and retested; if another reason occurs, inspect that exact code rather than change prompts or retry again.
