# vuln-remediator

Turn a list of vulnerable dependencies into **tested, human-approved pull requests** — for any GitHub repo.

You give it a vulnerability report (XLS / XLSX / CSV from any scanner or portal). It confirms the patched
version with GitHub, upgrades each package on its own branch, builds and tests it, lets Claude repair the build
if the upgrade breaks it, runs policy checks, and opens a PR **only after you approve it**.

```
vulnerability report (XLS/CSV)  ──►  parse & auto-map columns
        ──►  confirm fix version  (Dependabot alert → GitHub Advisory DB → report's own fix version)
        ──►  👤 you choose what to fix
        ──►  per package: own branch + worktree → baseline build → bump → build & test
        ──►  build broke?  👤 Let Claude repair  |  fix it yourself in your IDE  |  skip
        ──►  policy checks  ──►  👤 you approve the diff  ──►  pull request
```

Nothing is pushed until you click **Approve & create PR**. The base branch is never touched.

---

## See it in action

A sample Maven service with two known CVEs: **commons-text 1.9** (CVE-2022-42889) and **snakeyaml 1.33**
(CVE-2022-1471).

**0. Type the repo to fix** (`owner/name`) on the New remediation page and upload the vulnerability report.

![The Repository field](docs/screenshots/0-repository-field.png)

**1. Review & select.** The report is parsed and every finding is confirmed against the repo's Dependabot alerts.
You choose what to fix.

![Review and select findings](docs/screenshots/1-review.jpg)

**2. The upgrade broke the build.** snakeyaml 2.0 removed a constructor the code used, so compilation failed.
The tool stops and asks you what to do.

![Build broke: your decision is needed](docs/screenshots/2-build-broke-decision.png)

**3. Claude repaired it, and the tool re-verified.** Your local Claude Code made a two-line fix. The tool then
re-ran `mvn verify` itself and ran the policy checks. The change outside the manifest is flagged for review.

![What Claude changed, with the diff and policy checks](docs/screenshots/4-claude-repair-diff.png)

**4. Ready for your approval.** Both packages are green: commons-text was a clean bump, snakeyaml is marked
*Major bump* and *AI-assisted*.

![Both packages ready for PR](docs/screenshots/3-ready-for-pr.jpg)

**5. Pull requests opened** — only after you approve each one.

![Run complete with 2 PRs created](docs/screenshots/5-prs-created.jpg)

---

## Contents
1. [What it fixes today](#1-what-it-fixes-today)
2. [Prerequisites](#2-prerequisites)
3. [Install](#3-install)
4. [Try it in 2 minutes (demo mode)](#4-try-it-in-2-minutes-demo-mode)
5. [Use it on your own repo — step by step](#5-use-it-on-your-own-repo--step-by-step)
6. [The vulnerability report format](#6-the-vulnerability-report-format)
7. [What happens during a run](#7-what-happens-during-a-run)
8. [Builds, monorepos and custom commands](#8-builds-monorepos-and-custom-commands)
9. [AI repair: Claude Code or the Anthropic API](#9-ai-repair-claude-code-or-the-anthropic-api)
10. [Pulling the report automatically from a web portal](#10-pulling-the-report-automatically-from-a-web-portal)
11. [Configuration reference](#11-configuration-reference)
12. [CLI reference](#12-cli-reference)
13. [GitHub Enterprise Server](#13-github-enterprise-server)
14. [Troubleshooting](#14-troubleshooting)
15. [Security notes and limitations](#15-security-notes-and-limitations)
16. [Project layout and development](#16-project-layout-and-development)

---

## 1. What it fixes today

**Vulnerable dependencies (SCA)** in these ecosystems:

| Ecosystem | Manifests | How the bump is done | Default build & test |
|---|---|---|---|
| **npm / yarn / pnpm** | `package.json` (+ lockfile) | Direct dep: bump the range, keeping `^`/`~`. Transitive: add `overrides` / `resolutions` / `pnpm.overrides`. Lockfile regenerated without install scripts. | `ci/install` → `build` → `test` scripts if present |
| **pip** | `requirements*.txt` | `==` pins re-pinned; ranges get a raised floor; missing transitive deps get a constraint line | fresh venv → install → `pytest` (or `pip check`) |
| **Maven** | `pom.xml` | Literal `<version>`, `${property}`, or a `<dependencyManagement>` pin for transitive deps | `mvn -B -ntp verify` (`./mvnw` if present) |

Other ecosystems (Gradle, `pyproject.toml`, Poetry, …) can still go through **AI repair** or the
**fix-it-yourself** hand-off, with a [`build_overrides`](#8-builds-monorepos-and-custom-commands) entry.

Not covered yet: SAST, secrets, IaC, container-image and DAST findings.

---

## 2. Prerequisites

| Need | Why | Check |
|---|---|---|
| macOS or Linux | runs locally | |
| **Python 3.9+** | the tool | `python3 --version` |
| **git** | cloning, branches, worktrees | `git --version` |
| **GitHub access** to the target repo | read alerts, push branches, open PRs | `gh auth status` |
| **The repo's own build tools** | builds run on your machine | `node`/`npm`, `python3`, `mvn` + Java — whichever the repo uses |
| **Claude Code** *(optional)* | AI repair using your own Claude login | `claude --version` |
| Node 18+ *(optional)* | only to rebuild the UI | `node -v` |

On macOS with Homebrew, missing tools are one line, e.g.:

```bash
brew install gh maven
```

---

## 3. Install

```bash
git clone <this repo> vuln-remediator
cd vuln-remediator
./scripts/setup.sh
source .venv/bin/activate
```

`setup.sh` creates `.venv`, installs the package with AI and dev extras, downloads Playwright's Chromium (only needed
for [automatic portal download](#10-pulling-the-report-automatically-from-a-web-portal)), builds the UI if needed,
and copies `remediator.example.yaml` to `remediator.yaml`.

---

## 4. Try it in 2 minutes (demo mode)

No credentials, no real repo — a mock portal, a sample repo and a fake GitHub:

```bash
remediator ui --demo
```

Open http://127.0.0.1:8765 → **Use demo values** → **Sign in to portal** (any username/password) →
**Connect & fetch vulnerabilities**.

---

## 5. Use it on your own repo — step by step

Steps 1–3 are one-time setup. For each repo after that: get its report (step 4), start the UI (step 5), **type the
repo name** (step 6), load the report and run (step 7).

### Step 1 — Give it GitHub access

Easiest: log in with the GitHub CLI and pass its token.

```bash
gh auth login --web --scopes repo
```

```bash
export GITHUB_TOKEN=$(gh auth token)
```

Or create a **fine-grained personal access token** for just the repos you'll fix, with:

| Permission | Access | Used for |
|---|---|---|
| Contents | Read & write | clone, push the fix branch |
| Pull requests | Read & write | open PRs, add labels |
| Dependabot alerts | Read | confirm patched versions |
| Metadata | Read | (required by GitHub) |

```bash
export GITHUB_TOKEN=github_pat_...
```

The token is read from the environment only; it is never written to disk or shown in the UI.

### Step 2 — Turn on Dependabot alerts (recommended)

The best fix-version source is the repo's own Dependabot alerts, because they also say which manifest to change.
Enable them in **Settings → Code security → Dependabot alerts**, or:

```bash
gh api -X PUT repos/OWNER/REPO/vulnerability-alerts
```

Without alerts, the tool falls back to the GitHub Advisory Database (by CVE/GHSA), then to the fix version in your
report (marked *unconfirmed*).

### Step 3 — Choose how broken builds get repaired

Edit `ai:` in `remediator.yaml`:

```yaml
ai:
  backend: claude-code   # uses your local `claude` CLI login — no API key needed
  model: sonnet
  escalation_model: opus
  auto_repair: false     # false = always ask before Claude edits code
```

Options: `claude-code`, `api` (needs `ANTHROPIC_API_KEY`), or `none` (you fix breakages yourself).
See [section 9](#9-ai-repair-claude-code-or-the-anthropic-api).

### Step 4 — Get a vulnerability report for the repo

Any XLS / XLSX / CSV with one row per vulnerable package works — an export from your scanner or portal, or a file
you write by hand. Minimum: a package column. See [section 6](#6-the-vulnerability-report-format) for the format
and a template.

Optional dry run — parse the file and resolve fix versions without changing anything:

```bash
remediator plan OWNER/REPO --xls path/to/report.xlsx
```

### Step 5 — Start the UI

```bash
remediator ui
```

It opens http://127.0.0.1:8765. The sidebar should show **GitHub** and **Claude** in green.

### Step 6 — Enter the repository to fix

On the **New remediation** page (the first screen), type the repo into the **Repository** box as `owner/name`.
There is no list to pick from: you type it.

![The Repository field on the New remediation page](docs/screenshots/0-repository-field.png)

| Field | What to enter |
|---|---|
| **Repository** *(required)* | `owner/name`, e.g. `my-org/payments-api`. Not a URL, and no `.git`. |
| **Portal application key** *(optional)* | Only used for [automatic portal download](#10-pulling-the-report-automatically-from-a-web-portal); defaults to the repo name |
| **Pre-select severity ≥** | e.g. `high` to pre-tick only high and critical findings |
| **Let Claude try a repair automatically** | Off = ask you each time a build breaks (recommended) |

What the tool does with that repo:
- **Clones it** from GitHub using your `GITHUB_TOKEN` into `~/.remediator/work/runs/<run-id>/repo`. You don't
  need a local checkout, and your own clones are never touched.
- **Reads its Dependabot alerts** to confirm fix versions.
- **Pushes fix branches and opens PRs** on that same repo, against its default branch (or `remediation.base_branch`).

Requirements: the repo is on GitHub (or [GitHub Enterprise](#13-github-enterprise-server)), and your token can
push to it.

**One repo per run.** For several repos, start a new run for each one (**New remediation** in the sidebar). If one
report covers many repos, add a `Repository` column: rows for other repos are skipped, so the same file works for
every run.

### Step 7 — Load the report and run it

1. Click **Choose exported XLS** → pick your report → **Use this file**. (Or **Connect & fetch vulnerabilities**
   if you set up [automatic portal download](#10-pulling-the-report-automatically-from-a-web-portal).)
2. **Review & select:** check the table (severity, current → fix version, source, manifest). Untick anything you
   don't want. Click **Remediate N packages**.
3. Watch each package go through *Prepare → Baseline → Bump → Build & test → Policy checks*.
4. For each package marked **Waiting on you**, act on its card (see [section 7](#7-what-happens-during-a-run)).
5. When a package is **Ready for PR**: click **View diff**, then **Create pull request → Approve & create PR**
   (tick *Open as draft* if you prefer).
6. Review and merge the PRs on GitHub as usual. Merging closes the matching Dependabot alerts.

**Export report** (top right) downloads a CSV of the run. Runs are kept across restarts under **Runs**.

---

## 6. The vulnerability report format

One row per vulnerable package. Header rows above the table (titles, filters) are fine — the tool looks for the
header row in the first 15 rows. Column names are matched case-insensitively against built-in aliases:

| Field | Required? | Recognised headers (built-in) | Notes |
|---|---|---|---|
| package | **yes** | package, package name, component, component name, library, dependency, artifact, module, name | Maven: `groupId:artifactId` |
| current_version | recommended | version, current version, installed version, component version, detected version, vulnerable version | |
| ecosystem | recommended | ecosystem, language, package type, package manager, type | `npm`/`node`/`javascript`, `pip`/`pypi`/`python`, `maven`/`java` |
| cve | recommended | cve, cve id, cve number, vulnerability id, vuln id | a `GHSA-…` value here is treated as a GHSA |
| ghsa | optional | ghsa, ghsa id, advisory id | |
| severity | recommended | severity, risk, risk rating, priority, cvss severity | critical/high/medium/low, or P1–P4 |
| fixed_version | optional | fixed version, fix version, patched version, remediation version, recommended version, fixed in | used only if GitHub has no answer |
| manifest | optional | manifest, file, file path, path, location, manifest path | e.g. `services/api/pom.xml`; auto-located if blank |
| title | optional | title, summary, description, vulnerability, vulnerability name | |
| repo | optional | repo, repository, repo name, repository name | rows for other repos are skipped |

If your headers are different, map them in `remediator.yaml`:

```yaml
columns:
  package: "Component Name"
  current_version: "Installed Version"
  cve: "CVE ID"
```

**Template** (`report.csv`):

```csv
Package,Version,Ecosystem,CVE,Severity,Fixed Version,Manifest
org.yaml:snakeyaml,1.33,maven,CVE-2022-1471,High,2.0,pom.xml
lodash,4.17.15,npm,CVE-2021-23337,High,4.17.21,package.json
requests,2.25.0,pip,CVE-2023-32681,Medium,2.31.0,requirements.txt
```

Several findings for the same package and manifest are merged into one upgrade (to the highest fix version) and one PR.

---

## 7. What happens during a run

Each selected package gets its own branch `vuln-remediation/<ecosystem>/<package>-<version>` in its own git
worktree, so one package waiting on you never blocks the others.

| Step | What it does |
|---|---|
| Prepare branch | Creates the worktree from the base branch; finds the manifest if the report didn't say |
| Baseline build | Builds the **unchanged** base branch once per project, so a pre-existing failure isn't blamed on the upgrade |
| Bump dependency | Edits the manifest (see [section 1](#1-what-it-fixes-today)) |
| Build & test | Runs the build command in the worktree |
| AI repair | Only if the build broke and you chose it (or `auto_repair: true`) |
| Policy checks | Gate before any PR (below) |
| Pull request | Waits for your approval, then commits, pushes and opens the PR |

**When a build breaks**, the card offers:
- **Let Claude repair** — Claude edits code inside that worktree only. The tool then **re-runs the build itself**;
  only a green build counts.
- **Retry with stronger model** — same, with `escalation_model`.
- **Fix it myself (IDE)** — writes `REPAIR.md` (build log, advisory, rules) into the worktree and shows its path.
  Open that folder in your editor or Claude Code, fix it, then click **I'm done — re-verify**. Don't commit — the
  tool does.
- **Retry build** / **Skip package**.

**Policy checks** (a failure blocks the PR):
- No test files deleted
- CI config (`.github/workflows`) untouched
- The patched version is actually declared in the manifest or lockfile
- Non-manifest changes are flagged ⚠️ for your review

PRs include severity, advisories, the change, verification result and checks. Major-version upgrades are flagged;
PRs with AI changes get an `ai-assisted` label and a summary of what Claude changed.

---

## 8. Builds, monorepos and custom commands

The build runs in the directory of the manifest being fixed. If the default command isn't right for a project, set
your own per project path (relative to the repo root; `.` = root):

```yaml
remediation:
  build_overrides:
    ".": "make test"
    "services/api": "./gradlew test"
    "web": "npm ci && npm run lint && npm test"
  build_timeout_s: 1800
  base_branch: null      # null = the repo's default branch
```

Tips:
- Make sure the build works on your machine **before** running the tool — the baseline step will tell you if it doesn't.
- Private package registries (`.npmrc`, `~/.m2/settings.xml`, `pip.conf`) use your normal local config.
- Big repos: the clone is shallow (`--depth 50`), and each package gets its own worktree under `~/.remediator/work`.

---

## 9. AI repair: Claude Code or the Anthropic API

| `ai.backend` | Uses | Needs | Notes |
|---|---|---|---|
| `claude-code` | your local `claude` CLI, headless | Claude Code installed and logged in | No API key. Counts against your Claude plan. Tools limited to read/edit files and `npm`/`yarn`/`pnpm`/`mvn`/`pip`/`python3`; no git. 25-minute timeout. |
| `api` | Anthropic API, a bounded tool loop | `pip install -e ".[ai]"` and `ANTHROPIC_API_KEY` | Tools: list/read/write files, search, run the build — paths locked to the worktree, `.git` off-limits. `max_steps` caps the loop. |
| `none` | — | — | Broken builds always go to you (IDE hand-off). |

Model names: for `claude-code` use aliases like `sonnet` / `opus`; for `api` use model IDs like
`claude-sonnet-5-5` / `claude-opus-5-5`.

Whichever backend you use, Claude is told to make the smallest change, never downgrade the package, and never
delete or skip tests — and the tool verifies the build and runs the policy checks itself afterwards.

---

## 10. Pulling the report automatically from a web portal

If your findings live in a web portal that has an "Export to Excel" button, the tool can download the report for
you with Playwright, using **your own browser session** (SSO/MFA supported; no password is stored).

1. Describe the portal in `remediator.yaml`:

```yaml
portal:
  name: My vulnerability portal
  base_url: https://portal.example.com
  login_url: /
  logged_in_selector: "text=Sign out"   # something only visible when signed in
  browser_channel: chrome               # chromium | chrome | msedge
  export_steps:
    - goto: /applications
    - fill: { selector: "input[placeholder='Search']", value: "{portal_key}" }
    - press: { selector: "input[placeholder='Search']", key: Enter }
    - click: "text={portal_key}"
    - wait_for: "text=Vulnerabilities"
    - download: { click: "button:has-text('Export to Excel')" }
```

Step types: `goto`, `fill`, `press`, `click`, `select`, `wait_for`, `wait_ms`, `download` (must be last).
Placeholders: `{repo}`, `{repo_name}`, `{owner}`, `{portal_key}`.

2. Sign in once: `remediator login` (or **Sign in to portal** in the UI). A real browser window opens; sign in.
3. In the UI, fill **Portal application key** (defaults to the repo name) and click **Connect & fetch vulnerabilities**.

When the session expires, sign in again. If the portal's page layout changes, update `export_steps`.

---

## 11. Configuration reference

`remediator.yaml` is read from `--config`, then `$REMEDIATOR_CONFIG`, then the current directory. Secrets are never
read from this file.

| Key | Default | Meaning |
|---|---|---|
| `workdir` | `~/.remediator/work` | clones, worktrees and saved runs |
| `github.api_url` | `https://api.github.com` | GitHub API |
| `github.clone_url` | `https://x-access-token:{token}@github.com/{repo}.git` | clone URL template |
| `github.token_env` | `GITHUB_TOKEN` | env var holding the token |
| `github.labels` | `[security, dependencies]` | labels added to every PR |
| `portal.*` | — | see [section 10](#10-pulling-the-report-automatically-from-a-web-portal) |
| `columns` | `{}` | header overrides, see [section 6](#6-the-vulnerability-report-format) |
| `resolver.use_dependabot` | `true` | use the repo's Dependabot alerts |
| `resolver.use_advisory_db` | `true` | look up CVE/GHSA in the GitHub Advisory DB |
| `resolver.fallback_to_portal_version` | `true` | use the report's fix version as a last resort |
| `remediation.base_branch` | `null` | branch to fix from (`null` = default branch) |
| `remediation.min_severity` | `low` | pre-selection floor in the review table |
| `remediation.build_timeout_s` | `1800` | per build |
| `remediation.build_overrides` | `{}` | see [section 8](#8-builds-monorepos-and-custom-commands) |
| `ai.backend` | `api` | `claude-code` \| `api` \| `none` |
| `ai.model` / `ai.escalation_model` | Sonnet / Opus | repair models |
| `ai.max_steps` | `25` | `api` backend tool-loop cap |
| `ai.auto_repair` | `false` | `true` = repair without asking first |

The **Settings** page in the UI shows the active config (without secrets).

---

## 12. CLI reference

| Command | What it does |
|---|---|
| `remediator ui [--port 8765] [--host 127.0.0.1] [--demo] [--no-browser]` | start the web UI |
| `remediator plan OWNER/REPO --xls FILE` | parse a report and resolve fix versions; changes nothing |
| `remediator login` | open a browser to sign in to the portal |
| `remediator init` | write a starter `remediator.yaml` |
| `remediator --config PATH …` / `-v` | use another config / verbose logs |

---

## 13. GitHub Enterprise Server

```yaml
github:
  api_url: https://github.example.com/api/v3
  clone_url: "https://x-access-token:{token}@github.example.com/{repo}.git"
  web_url: https://github.example.com
```

---

## 14. Troubleshooting

| Symptom | Fix |
|---|---|
| Sidebar shows **GitHub** red | `GITHUB_TOKEN` isn't set in the shell that started `remediator ui` |
| Sidebar shows **Claude** red | `claude-code`: `claude` not on `PATH`. `api`: `ANTHROPIC_API_KEY` not set |
| "Could not find a package/component column" | add `columns: {package: "<your header>"}` |
| Finding shows *unmatched* / *Needs triage* | no alert or advisory matched and no fix version in the report — add a CVE or fixed-version column |
| "Dependabot lookup failed" | alerts are off for the repo, or the token lacks Dependabot read access — it falls back to the Advisory DB |
| Baseline build **already failing** | the base branch doesn't build on your machine; fix your local toolchain or set a `build_overrides` command |
| `mvn` / `npm` "command not found" during a build | start `remediator ui` from a shell where those are on `PATH` |
| PR creation fails with 422 | a PR for that branch already exists — close it, or merge it, and re-run |
| Portal "Not signed in" | run `remediator login` again; check `logged_in_selector` |
| Need a clean slate | click the 🗑 icon next to the run in **Runs**. It deletes the run's local files (export, clone, worktrees); PRs it opened stay on GitHub. A run that is still working can't be deleted until it finishes or needs a decision. |

---

## 15. Security notes and limitations

- **Builds run the repo's own scripts on your machine.** Use a dev machine without production secrets, and only run
  it on repos you trust.
- Tokens come only from environment variables; portal passwords are never stored (only the browser session).
- The base branch is never pushed to; nothing is pushed until you approve a PR. Fix branches are force-pushed when
  re-run.
- AI changes are re-verified, gated and labelled — but **review them like any human PR**. The gate blocks deleted
  tests, not weakened ones.
- Single user, local only: state is JSON on disk; there is no login on the UI, so keep it on `127.0.0.1`.
- Verification is your local build, not the repo's CI — let CI run on the PR before merging.

---

## 16. Project layout and development

```
remediator/
  cli.py                 CLI entry point
  config.py              remediator.yaml + defaults
  intake/xls_parser.py   report parsing + column aliases
  intake/portal.py       Playwright portal download (session + YAML steps)
  resolver.py            Dependabot → Advisory DB → report fallback
  pipeline.py            run + per-package state machine, human decisions, policy gate
  ecosystems/            npm · pip · maven fixers (Fixer: apply() + build_command())
  ai/                    claude_code_backend.py · api_backend.py
  git_ops.py             clone, worktrees, commit, push
  github_client.py, pr.py  GitHub REST + PR text
  server/app.py          FastAPI (REST + server-sent events) + demo routes
  demo.py                mock portal, sample repo, fake GitHub
web/                     React + Vite + Tailwind UI (prebuilt in web/dist)
tests/                   pytest
```

```bash
pytest -q
```

UI with hot reload:

```bash
remediator ui --demo --no-browser
```

```bash
cd web && npm install && npm run dev
```

The dev server proxies to `:8765`.

Adding an ecosystem: subclass `Fixer` in `remediator/ecosystems/`, implement `apply()` and `build_command()`,
and register it in `ecosystems/__init__.py`.
