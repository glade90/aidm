# AIDM — Repository access and checkout

**Story:** AIDM-DES-026.1  
**Owner:** COSTA  
**Date:** 2026-11-17

Repository (private): `https://github.com/glade90/aidm`.

Clone with a GitHub account authorised to access the private repository:

```sh
git clone https://github.com/glade90/aidm.git
cd aidm
git fetch origin
git switch -c story/<developer>/<JiraID>-<yyyymmdd> origin/main   # one branch per Story
```

Developer names in branches refer to **working roles**, not GitHub identities. Any additional human GitHub collaborators must be granted access separately by the repository owner. Never share GitHub access tokens in source code, prompts or Story records.

Normal change integration: one Story, one short-lived branch, one pull request into `main` with its Airtable JiraID and verification evidence. Before acceptance testing and again before merge, merge current `main` into the branch and rerun the regression. ALEK accepts and merges. This follows the 1 December 2026 addendum in [Engineering Standards](standards/engineering.md). The older `costa`, `davos` and `ester` branches are kept as history; do not add new work to them. CI is described in [Testing](TESTING.md).

**Change Log:** 2026-11-17 COSTA — Initial repository access instructions for PR-workflow demonstration. 2026-12-28 COSTA — one branch per Story, as practised since 1 December (DES-029.1).
