# AIDM Configuration — AIDM-DES-034.1

**Purpose:** single typed Python configuration boundary; no runtime or provider coupling.  
**Engineering authority:** Golden Braid Engineering Standards §12.  
**Change log:** 2026-11-17 COSTA — initial loader and developer instructions. 2026-12-28 COSTA — DES-029.1: complete setting list and the provider key name.

## Local development (Windows PowerShell)

1. Clone the private repository ([Repository access](REPOSITORY_ACCESS.md)).
2. Copy `.env.example` to `.env` in the repository root (`Copy-Item .env.example .env`). The `.env` file is optional; do not commit it or share it.
3. Add **only local development values** to `.env`. It is plain text: restrict filesystem access and never sync or publish it. Never place a real API key into `.env.example`.
4. Call `from aidm.config import load_config; settings = load_config()` from the repository root. Importing the module alone does not read the environment or access the network.
5. Existing process/OS values always override `.env`. For example, `$env:AIDM_DEBUG='true'` overrides `AIDM_DEBUG=false` in `.env`.

`AIDM_MODE` is **process-only** and supports `development`, `test`, `ci`, `production`; absent `AIDM_MODE`, `CI=true` defaults to `ci`, otherwise `development`. Development may read `.env`; test, CI and production never do. Supplying both `CI=true` and `AIDM_MODE=development` fails closed. CI/deployment credentials must use environment injection from their approved protected secret facilities, **not** a committed dotenv file. No local `.env` is needed if process environment settings suffice.

## Supported shared settings

| Key | Type | Default | Notes |
| --- | --- | --- | --- |
| `AIDM_MODE` | enum | `development` locally / `ci` when `CI=true` | Process-only; controls whether .env may be read |
| `AIDM_DEBUG` | boolean | `false` | `true/false`, `yes/no`, `on/off`, `1/0` (case-insensitive) |
| `AIDM_LOG_LEVEL` | enum | `INFO` | `INFO`, `DEBUG`, `TRACE` |
| `AIDM_REQUEST_TIMEOUT_SECONDS` | positive finite float | `45` | How long the server waits for one turn. The work continues after the wait ends |
| `AIDM_LLM_MODEL` | non-empty model name | `gpt-6-luna` | Live provider model; an explicit value (environment or development `.env`) overrides the default. Does not enable live mode (`AIDM_LIVE_LLM`) |
| `AIDM_LIVE_LLM` | boolean | `false` | Turns on the live model. `OPENAI_API_KEY` is then required |
| `AIDM_MODIFIER_MAX_ATTEMPTS` | positive integer | `10` | Total model requests for one modifier decision, including the first |
| `AIDM_TRACE_NEXT_TURN` | boolean | `false` | One-shot provider trace; see below |
| `AIDM_TRACE_FULL_PAYLOAD` | boolean | `false` | Full-payload trace; development, debug, live and one-shot trace must all be on |
| `AIDM_HTML_TRACE` | boolean | `false` | Private HTML trace of each turn ([guide](PATCH_0_3_5_6_TRACE.md)), and the referee's lines in the combat journal ([what they show](requirements/des-001-4-spell-phase.md#what-the-journal-shows)). Process environment only; development only |
| `AIDM_LIGHTING_LAB` | boolean | `false` | UAT lighting lab; see below. Process environment only; refused in production |
| `AIDM_SPELL_LAB` | boolean | `false` | Spellcasting for acceptance tests; see below. Process environment only; refused in production |

The release controller also reads `AIDM_REVIEW_FILE`, `AIDM_ODBC_DRIVER` and `AIDM_PRIVATE_URL` from the process environment; see [Local release](LOCAL_RELEASE_DES_030_4.md).

The live provider is OpenAI and its key is `OPENAI_API_KEY`. The loader requests it only when live mode is on. Never put it in a command line, a document or a chat.

## Public API / integration handoff

```python
from aidm.config import ConfigError, Settings, load_config

# Standard/offline workflow: no provider key required.
settings: Settings = load_config()
print(settings.to_safe_dict())  # safe diagnostics: no secrets

# A provider adapter requests *only* the key it needs.
# 'DEMO_SERVICE_TOKEN' is a synthetic example, not a selected LLM provider.
settings = load_config(required_secrets=("DEMO_SERVICE_TOKEN",))
secret = settings.get_secret("DEMO_SERVICE_TOKEN")
# Inject the credential exclusively into the selected authorised adapter.
```

`load_config(environ={...}, dotenv_path=...)` permits an isolated unit-test environment without reading developer settings; `required_secrets` validates only the explicitly enabled integration's keys and `optional_secrets` opts into additional credential keys. `ConfigError` reports the configuration **key only**; neither supplied values nor partial credential fragments should appear. `Settings` repr/str and `to_safe_dict()` exclude credential values. `Settings` objects are not pickleable/JSON-serializable; serialize only the redacted `to_safe_dict()` output. Do not log raw environment dicts or print `get_secret()` values.

## Tests (offline, deterministic)

From repository root, run:

```powershell
python -m unittest aidm.test.test_config -v
```

This runs the configuration tests alone and needs no extra packages. The standard command for the whole suite is `python -m aidm.test_runner` ([Testing](TESTING.md)). No network access, credentials, LLM or paid APIs are required.

Verify ignore behaviour using `git check-ignore -v .env .env.local`; verify **`.env.example` is tracked/trackable** with `git check-ignore .env.example` (expected non-zero/no match) and `git ls-files --error-unmatch .env.example` after committing. This is only an ignore convenience, not a substitute for reviewing diffs for secrets.

If a credential is leaked into Git, a PR, a log, Airtable or a trace: revoke/rotate it immediately; do not assume deleting a file removes history. The Meta Service and the live model adapter both use this loader.

### DES-035.4 one-shot provider trace

AIDM_TRACE_NEXT_TURN defaults to false. Set to 1/true explicitly using the
existing environment mechanism to capture restricted JSONL for the first
provider-bearing combat turn of the next live process. It does not enable live
LLM or change the configured model/key. A new process re-arms the switch if it
is still enabled; clear it after the authorized smoke. Use the managed
private runtime logs/provider-traces directory and restrictive owner ACLs.
Ordinary provider receipts are metadata-only in technical.jsonl regardless
of the trace switch. See docs/LOGGING.md for inspection and acceptance.


### DES-035.4 full-payload local debugging

For one explicitly authorized development-mode live turn, set AIDM_DEBUG=true,
AIDM_LOG_LEVEL=DEBUG, AIDM_TRACE_NEXT_TURN=1 and AIDM_TRACE_FULL_PAYLOAD=1 before
starting the existing service. Full payload requires development, debug, live
LLM and one-shot trace all enabled; invalid combinations fail configuration.
This does not enable live mode or change the configured model or credentials.
Default trace remains metadata-only. Full trace is consumed by the first
provider-bearing turn, including its attempts and specialist calls. It does
not capture START/VIEW_LOG/replay with no provider call. Clear the switch after
testing, and restart for another deliberately authorized turn.
On Windows the private full trace location is %LOCALAPPDATA%/AIDM/diagnostics/provider-traces;
else ~/.local/state/aidm/diagnostics/provider-traces. Verify restrictive owner
ACLs/permissions on the local directory before enabling; do not share or sync
raw traces. Delete when finished. See LOGGING.md for exact fields and limits.


### DES-018.2.3 lighting lab (UAT only)

AIDM_LIGHTING_LAB defaults to false. Set it to 1/true in the **process environment** of a UAT or development server to add the five reviewed lighting-lab fixtures to "Select Battle" (managed whole-party chat app) and to mount the referee panel and its two routes (`/api/lighting-lab/state`, `/api/lighting-lab/command`), which drive **any** battle that models light, the reviewed B1 battles included once the SQL lighting reference is active. It is host-owned like AIDM_HTML_TRACE: a `.env` file cannot enable it, a non-boolean value is a configuration error, and AIDM_MODE=production refuses it. The five lab fixtures are test-only and never appear in authoritative-rules mode. The flag changes no rule and reads no database; the fixtures are labelled TEST_ONLY. Remove it after UAT. The reviewed battles' own lighting needs no flag: it is attached at startup from the read-only SQL reference when that is active (see docs/ILLUMINATION_018_2_3.md, sections 1 and 8).

### DES-001.4.2 spellcasting for acceptance tests (UAT only)

`AIDM_SPELL_LAB=1` in the **process environment** lets a server cast spells with the texts the owner has not approved yet (CB-11 and its fragments). A `.env` file cannot enable it, a value that is not a boolean is a configuration error, and production mode refuses it. It needs the live model. A scripted server ignores it.

- **Without a review file:** "Select Battle" also lists the ten spell-lab battles, labelled TEST_ONLY.
- **With a review file (authoritative rules):** the spell-lab battles never appear. In the five reviewed battles with Ralt he can cast, and begins with two spells drawn at random ([details](MISSILE_UAT_RECOVERY_DES_001_3_2.md#two-spells-at-random)). The start-up log says `SPELLCASTING ACTIVE FOR ACCEPTANCE TESTING ONLY`, or why it is not active.

Once the owner approves the texts, casting needs no switch and the switch only adds the test battles. See [the spell phase](requirements/des-001-4-spell-phase.md#implementation--des-00142-28-december-2026).
