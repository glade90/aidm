# AI Dungeon Master

![Adventuring party confronting stirges in a purple-lit cavern](assets/images/expedition_13_B1_partyFacesStirgesInThePurpleCorridor.png)

Engineering agents and contributors should begin with [AIDM documentation — read this first](docs/READ_FIRST.md) and the [single documentation index](docs/INDEX.md).

AIDM is an agentic AI engineering project within **The Golden Braid**, Eric Kasper's personal journey through Agentic Engineering. It combines a browser-based conversational Dungeon Master, a model-agnostic Python agent framework, LLM-assisted orchestration, and deterministic rules-verified game engines. Initial prototypes adapt **1983 Mentzer Basic D&D** and explicit approved house rules. The application is developed through an AI-assisted, multi-role engineering workflow using GitHub-based DevOps, automated regression testing, structured observability, and independent human acceptance testing.

## Mission

AIDM aims to bring the openness of an old-school tabletop campaign to a computer roleplaying game. Traditional deterministic-only games tend to be limited to interactions and paths authored in advance; AI can make play responsive to unexpected choices and let the story evolve at the table. AI does not replace the rules engine: it helps interpret intent, narrate and coordinate, while deterministic, ruleset-aware services resolve mechanics and authoritative game state.

## Status

AIDM is a **playable combat prototype**, not yet a complete game. The declared version is in [`VERSION`](VERSION); the last formal release is v0.3.0.

**Works today:** a browser battle between a party and monsters under 1983 Mentzer Basic rules and approved house rules. The player writes in ordinary language. A live model interprets intentions, plans for monsters and allies, and narrates. Python alone decides legality, rolls dice, does the arithmetic and keeps hit points, positions, time and light. This includes initiative, movement, melee, missile fire, morale, conditions, torchlight and darkness, an interactive 3D battlefield, and five reviewed encounters from module B1 plus a reference battle.

**In acceptance testing:** six first-level Magic-User spells in combat, on a test server only.

**Not yet:** exploration, durable saved state, character and dungeon building, and generated artwork. Game state is held in memory and is lost when the server restarts.

## How AI is/will be used

- **Dungeon Master:** The DM narrates adventures and expeditions, coordinates specialist agents such as Combat, Encounter, Bookkeeper, Timekeeper, Referee and NPC agents, and adapts to sandbox exploration. Deterministic services remain authoritative for rules such as combat algorithm and game state.
- **Rules and narrative:** Select a gameplay ruleset and add explicit house rules. For example, Mentzer Basic can govern gameplay while 5e-inspired material adds descriptive color without complicating the gameplay.
- **Dungeon builder:** Offer three modes: upload a PDF module, generate a dungeon with AI assistance, or generate one entirely with AI. The two generation modes are intended to use a pretrained `aidm-x.x` model.
- **Player builder:** Help create characters and generate or assist with their backstories.
- **Artwork generation:** Create illustrations in selectable styles, such as 1980s fantasy, classic inked dungeon maps, painterly high fantasy and parchment-and-ink.  [Check out the images generated in the pre-run adventure and testing](https://github.com/glade90/aidm/tree/main/assets/images)
- **Encounters and combat:** AI agents can coordinate ruleset-aware deterministic tools for varied enemies and encounters, supporting large and changing rosters without hand-coding a separate agent for every enemy. Deterministic tools—not AI improvisation—determine legal actions and outcomes.
- **Application development:** A multi-agent `Braider` team supports development in a workflow inspired by the Maestro AI model: ALEK handles programme management, BON focuses on architecture and UAT, and COSTA, DAVOS and ESTER handle implementation and technical work. See the [Maestro AI capstone paper](https://github.com/glade90/maestro-harvard-capstone/blob/main/paper/MaestroAI-Capstone.pdf).

## Technologies and methodologies

| Area | Technologies and approaches |
| --- | --- |
| **Positioning** | **Agentic AI**, **Deterministic AI-Augmented Systems**, and **AI-Assisted Software Engineering** |
| **AI architecture** | Compound AI system: LLMs handle language and delegation; deterministic, rules-verified components remain authoritative for calculations and state changes. Includes provider-neutral `Braider` abstractions, specialised agent roles, tool delegation, and human-in-the-loop control |
| **Backend** | Python, FastAPI, Uvicorn, typed interfaces, and dependency injection |
| **Frontend** | Browser-based HTML and JavaScript conversational interface, with a Three.js battlefield view |
| **Rules engine** | Deterministic Python, source-grounded rule interpretation, injectable dice, and reproducible simulation fixtures |
| **Data** | Microsoft SQL Server, versioned rules catalogues, and structured JSON |
| **Testing** | pytest, pytest-cov, deterministic fixtures, JUnit XML, coverage gates, and independent UAT |
| **Observability** | Structured logging, correlation IDs, runtime diagnostics, and build identity |
| **Engineering workflow** | Git, GitHub, pull requests with exact-commit automated testing, Scrum-style iterations, and the Maestro AI-inspired roles ALEK (programme management), BON (architecture and UAT), and COSTA, DAVOS and ESTER (implementation and technical work) |
| **Governance** | Airtable work tracking; GitHub-hosted standards, requirements and prompts; documented architecture decisions; generated documentation/database indices; and agent-evaluation criteria |
| **Future capabilities** | CrewAI integration, RAG-based retrieval, durable event-sourced game state, and more autonomous multi-agent orchestration are roadmap areas, not claims about the current implementation |

## Branch workflow

- `main` is the accepted integration baseline. Never force-push it or rewrite its history.
- One Story uses one short-lived branch, `story/<developer>/<JiraID>-<date>`, created from current `main`, and one pull request. A draft pull request is work in progress.
- Before acceptance testing and before merge, the branch must contain all of `main` and pass the required checks. ALEK merges.

The rule is in [Engineering Standards](docs/standards/engineering.md) §4.3. See [Repository access and checkout](docs/REPOSITORY_ACCESS.md).

## Commit convention

Use `type(scope): description` (e.g. `test(repo): AIDM-DES-028.1 add pytest smoke checks`). Include the Airtable JiraID in the commit message **or** associated pull request. Preferred types: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`.

## Security and content

Never commit passwords, API keys, `.env` files, private keys, or confidential or restricted content. The committed `.env.example` documents placeholder settings only, never working credentials. The B1 module, rulebook material and other potentially copyrighted content must not be redistributed without permission. See `.gitignore` for local artefact exclusions.

## Run it locally

Python 3.12 is the version used by CI and the deployed runtime. From the repository root:

```bash
python -m pip install -r requirements-dev.txt
python -m uvicorn aidm.web.app:create_chat_app --factory --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/chat>. By default no model is called and no key is needed: the battles offered are synthetic test battles with scripted intentions. The reviewed B1 battles need a live model, the private review file and the SQL Server reference data; see [Local release and runtime workflow](docs/LOCAL_RELEASE_DES_030_4.md).

Run the tests, which are offline and enforce at least 90% line coverage:

```bash
python -m aidm.test_runner
```

## Guides

| Topic | Guide |
| --- | --- |
| Settings, keys and diagnostics switches | [Configuration](docs/CONFIGURATION.md) |
| Deployment, status, restart and rollback | [Local release and runtime workflow](docs/LOCAL_RELEASE_DES_030_4.md) |
| Tests, coverage, browser tests and CI | [Testing](docs/TESTING.md) |
| Logs, traces and provider receipts | [Technical logging](docs/LOGGING.md) |
| Version and build identity | [Versioning](docs/VERSIONING.md) |
| Chat page and character speaker | [Browser chat](docs/HTML_CHAT.md) |
| Battlefield view | [GeoViewer](docs/GEOVIEWER_DES_018_2_2.md) |
| Live model tasks and their prompts | [Prompt registry](docs/PROMPT_REGISTRY.md) |
| Service runtime and message contracts | [Meta Service](docs/META_RUNTIME.md), [Internal contracts](docs/INTERNAL_MESSAGES.md) |
| Agent base class | [Braider](docs/BRAIDER.md) |
| Dice | [Raw collectible dice](docs/DICE.md) |
| Everything else | [Documentation index](docs/INDEX.md) |

## Programme references

- [Airtable](https://airtable.com/appG1E9VVbXBS7ZB0/pagkLWL3XMiwNHuEl/edit?utm_source=chatgpt.com) is authoritative for Stories, ownership, scope, Test Results and Release Notes.
- [Engineering Standards](docs/standards/engineering.md), particularly §4 (GitHub Repository and Commit Strategy).
- [Architecture & Execution](docs/requirements/architecture-execution.md), version 0.3 (12 November 2026): the working component map. It is a planning proposal, not an approved technical design, and does not describe the implementation. Programme-wide rules are in [Architecture Standards](docs/standards/architecture.md).
