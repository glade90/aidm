# Prompt lab — measure one prompt change at a time (AIDM-DES-035.8.1)

**Developer:** COSTA · **Status:** owner-operated development tool. It changes no prompt, schema, budget or setting of the application, and has no engine, database or game state. Functional acceptance is not claimed.

The lab replays model requests recorded in an HTML trace. For each chosen call it sends the recorded request (**base**) and the same request with your tweaks (**build**), back to back, and reports the difference in time, thinking, cost and usable answers.

## Start it

```powershell
cd C:\Development\aidm
git fetch origin
git switch story/costa/AIDM-DES-035-8-1-prompt-lab-20261225
$env:OPENAI_API_KEY = "<your key>"     # skip if .env or this window already has it; never paste it into a page or chat
python -m aidm.prompt_lab
```

Open the printed address, `http://127.0.0.1:8123`. The page is served to that computer only. `--practice` starts a rehearsal with simulated answers and timings: no key, no provider call, no cost, and its results are kept in a separate folder. `--port` and `--traces <folder>` are optional. The extra packages are those of `requirements.txt`.

## Run a test

1. **Trace.** Open a recorded battle from the application's trace folder, or upload its `comment-*.html` pages. Only traces recorded with full payloads (`AIDM_HTML_TRACE=1`) hold the exact requests.
2. **Prompt.** Pick a spreadsheet test (T01 to T13) to fill the form in, or choose a prompt and its recorded calls yourself.
3. **Tweaks.** Change one thing. The estimate line shows the number of calls, the likely cost and the most it could cost, and "See the exact requests" shows both requests. Nothing has been sent yet.
4. **Run.** The run stops at the call limit, at the spend limit, when you press Stop, when the provider refuses a request, or after three lost calls in a row.
5. **Results.** Download the row in the spreadsheet's columns. Results stay in `%LOCALAPPDATA%\AIDM\diagnostics\prompt-lab\<run>\`.

## Tweaks

| Tweak | Fits | What it does |
| --- | --- | --- |
| Thinking effort, output ceiling, verbosity, temperature, model | all | Sets that request parameter. The provider may refuse a combination; the run then stops and shows its message. |
| Edited prompt text | all | Sends your text instead of the recorded text. |
| This branch's prompt text | registered prompts | Sends the text in the checked-out code, so a test branch can be measured. Prompt text only: schema and packet changes on a branch are not picked up. |
| Input fields to remove | JSON packets | Deletes dotted paths; `*` means every item, for example `actors.*.lighting`. |
| App fills the constant order fields | CB-02 hostile | Removes six order fields and `clarify_actor` from the answer; the lab puts the constants back before checking. |
| Supply distances | CB-02 | Adds centre-to-centre feet from each combatant to each opponent it sees. |
| Say repeated packet content once | CB-02 hostile | Lossless; `expand_packet` restores the original exactly. |
| Only non-empty modifier rows | CB-06 | The lab fills in the empty rows before checking. |
| Remove duplicate subject fields | CB-06 | Drops `state.baseline` where it equals `baseline`, and empty fields. |
| Cache breakpoint after the prompt text | all with text input | Moves the prompt into a developer message with an explicit breakpoint. |

A tweak that changes a format also adds a short "PACKET FORMAT NOTES" section to the prompt.

## How to read a result

- **Saving** is the mean of (base seconds − build seconds) over the pairs. The **95% range** resamples recorded calls, not repeats, because eight repeats of one call are not eight pieces of evidence. If the range includes zero, there is no clear difference. With fewer than four different calls no range is given.
- **Usable** is the application's own response validator, run against the recorded packet, plus for CB-02 that every combatant has an order for an offered weapon and target. It is not the engine's later legality check, and it does not judge tactics or prose. Read those side by side.
- **Same decision as the trace** is information, not a score. The same prompt also differs from itself, so compare build with base.
- **Rare failures need many calls.** DM-01 ran out of room in 3 of 37 recorded calls. A short run without a failure does not show that the failure is gone.
- **Cost** is lower on repeats, because the provider has cached the packet by then. Use "first pass" to compare costs, and leave 30 minutes between runs on the same calls. Prices are the published rates read on 25 December 2026 (`tweaks.PRICES`).
- **Time limit.** The lab waits up to 60 s so it can measure slow answers. "Past the app's own time limit" counts calls the application would have abandoned (10 s, or 15 s for CB-06 and the hostile CB-02 plan).
- One call runs at a time. In a live round the two CB-02 calls overlap, so a saving on the shorter one may not shorten the round. Confirm an adopted change with a traced battle.

Not covered: the application's retry behaviour (part of T01), and the effect of one prompt's answer on the next.

## From a result to a change

The lab decides nothing. Adopting a tweak means implementing it on its own branch, with the owner's approval under the [prompt registry](PROMPT_REGISTRY.md), and BON's review where rules accuracy is involved (CB-06).

## Safety

The key is read when a run starts and goes only to the provider, through the application's own transport. It is not sent to the page, logged or saved, and provider messages are scrubbed of it. Requests must name this host and carry the page's header, so another website cannot start a run. Saved results hold game text from the trace; treat them as you treat the traces.

Code: `aidm/prompt_lab/`. Tests: `aidm/prompt_lab/test/`.
