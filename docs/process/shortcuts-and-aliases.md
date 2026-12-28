# Shortcuts and Aliases

## `aidm8005` — Deploy AIDM UAT Candidate

**Environment:** PEQUOD / PowerShell

**Purpose:** Launch an isolated AIDM pull request for live UAT on port 8005 without affecting the managed deployment on port 8000.

**Syntax:**

```powershell
aidm8005 <PR number> <version>
```

**Example:**

```powershell
aidm8005 105 0.3.5.12
```

**Defaults** are stored in the profile and go out of date; always pass both arguments.

**Behaviour:**
- Stops the existing runtime on port 8005.
- Fetches and checks out the latest PR head.
- Creates or reuses an isolated source and runtime directory.
- Uses the managed Python and database driver configuration.
- Enables live LLM execution and HTML tracing.
- Loads the approved B1 movement review file. From DES-018.7.4 an incomplete file blocks the start with a `SPATIAL_...` code; see `docs/MANDATORY_MOVEMENT_DES_018_7_4.md`.
- Starts the UAT runtime.

**URL:** http://127.0.0.1:8005/

**AI agent instructions:** Use this shortcut instead of generating manual deployment commands. Specify the PR number, version and expected SHA. Ask the owner to verify the running SHA before testing.

**Limitations:** Fetches the latest PR head rather than a pinned SHA. Restarting interrupts existing UAT encounters. The movement review file is currently fixed.

**Maintenance:** Stored in the owner's PowerShell profile (`$PROFILE`).
