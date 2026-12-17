# claude-job-pipeline

**A job search powered by Claude or ChatGPT / OpenAI that runs on your own computer.** Tell it about yourself
once; it finds openings at the companies you care about, scores each one against your
real experience, and tailors your resume for the ones worth applying to, without
inventing a single skill or number.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Runs locally](https://img.shields.io/badge/runs-on%20your%20computer-0f766e)
![AI providers](https://img.shields.io/badge/AI-Claude%20%7C%20OpenAI-6366f1)

Made by **[Angel Uriol](https://www.linkedin.com/in/angel-uriol-6463461a3)**, with
**Jobi** 🤖, the app's built-in helper.

![Today: your best matches, why they fit and what's missing](docs/images/discover.png)

> ### ▶ Start in 3 steps
> 1. Click the green **Code** button above → **Download ZIP**, and unzip it.
> 2. Double-click **`Start.command`** (Mac) or **`Start.bat`** (Windows).
>    *First time on a Mac: right-click → **Open** → **Open**.*
> 3. Your browser opens the app. Click **Set up everything**, sign in with your
>    Claude or ChatGPT account (or use an API key), and answer a short chat. That's it.
>
> Just curious? Click **Try the demo** on the Setup page to explore with made-up jobs.

## What it does

1. **Searches** open roles at the companies you pick (Greenhouse, Lever and Ashby job
   boards, plus RemoteOK and optional open-web search), or browses careers sites for
   you in Chrome.
2. **Scores** every posting against *your* profile: a fast AI pre-filter, then a
   five-axis fit rubric (stack · level · function · bridgeability · desirability),
   with plain reasons for each match and what's missing.
3. **Tailors** a `.docx` resume per job, honestly. Your selected AI can rephrase and reorder
   what's on your resume but never invents skills or changes a metric.
4. **Tracks** your applications (status, notes, follow-ups, the resume you sent) and
   helps you **compare your top matches** (pay, benefits, reviews) and **prepare for interviews**.
5. **Jobi** 🤖, a little helper in the corner, changes your profile, adds companies,
   runs searches and fixes setup problems when you ask. Every change waits for your OK.

Profiles and job history are stored on your computer. The selected AI provider receives the resume, profile, job text or conversation needed for each AI-assisted step. Public web searches use job and company queries.

```
 ┌──────────── Setup (once) ────────────┐      ┌──────────── Daily ────────────┐
 │ choose AI → upload resume →      │      │ scrape → pre-filter → deep-fit │
 │ AI interview → pick companies →   │ ───▶ │ → digest → tailored resumes →  │
 │ profile/ (config + resume + targets)  │      │ tracker                        │
 └───────────────────────────────────────┘      └────────────────────────────────┘
```

## Screenshots

| Setup checks everything for you | Jobi proposes, you click Apply |
|---|---|
| ![Setup: one button installs what's missing](docs/images/setup.png) | ![Jobi chat with change cards](docs/images/jobi.png) |

| Track your applications |
|---|
| ![Application tracker](docs/images/track.png) |

*Screenshots use the built-in demo profile (made-up person and companies).*

## Meet Jobi

Jobi is the round robot in the bottom-right corner of every page. Click it and ask in
plain words:

- *"Change my headline to mention Kafka"*, *"add Datadog to my companies"*,
  *"only show jobs from the last week"*
- *"Find new jobs"* or *"run a premium search of NVIDIA"*
- *"Why did my Chrome search fail?"*: Jobi runs the checks, explains the cause and
  suggests the fix

Jobi never saves anything by itself. Each change shows up as a card with **before →
after**, and nothing happens until you click **Apply**. It follows the same honesty
rules as the rest of the app (no invented skills or numbers), and it can only run a
short, fixed list of safe commands (like the app's health check). If a problem needs
more than that, Jobi writes a ready-to-paste message for a coding assistant chat.
Jobi uses your selected provider. Known Claude costs are shown; OpenAI costs are marked unavailable.

## Quick start

### What you need

| | What | Why |
|---|---|---|
| **Required** | A **Claude or ChatGPT account**, or an Anthropic/OpenAI API key | Your selected AI reads jobs, scores them and tailors your resume |
| **Required** | A Mac or Windows computer | The app runs locally; your data stays on it |
| Installed for you | Python, Node.js and the resume builder | Setup's **Set up everything** button installs whatever is missing |
| Optional | **Google Chrome**; Claude mode also needs [Claude in Chrome](https://claude.ai/chrome) and Claude Code | Browser searches of careers sites; OpenAI uses a separate read-only session |

### The easy way (no terminal)

1. On GitHub, click **Code → Download ZIP**, then unzip it anywhere.
2. Double-click **Start.command** (Mac) or **Start.bat** (Windows).
   - **Mac, first time only:** macOS blocks files downloaded from the internet. Right-click
     `Start.command` → **Open** → **Open**. After that a normal double-click works.
   - **Windows:** if SmartScreen appears, click **More info → Run anyway**.
3. The first start installs everything it needs into the folder (a few minutes). Later
   starts take seconds. Your browser opens at **http://localhost:8766**.
4. Leave the small window open while you use the app; close it to stop.

Want to look around first? On the Setup page click **Try the demo** — it loads made-up
jobs so you can explore before signing in.

### For developers

You need **Python 3.11+**, **Node 20+** and **[uv](https://docs.astral.sh/uv/)**.

```bash
git clone https://github.com/Angel-Uriol/claude-job-pipeline.git
cd claude-job-pipeline
make start          # installs what's missing, then starts the app
```

Open **http://localhost:8766**. The first visit takes you to the **Setup** page:

| Step | What happens |
|---|---|
| 1. Before you start | Lists everything the app needs. **Set up everything** installs what's missing (including the resume builder; Claude Code is optional and installed separately for Claude login/browser search), then moves you on to sign in. Chrome and the Claude in Chrome extension are linked, since they can't be installed from the app. |
| 2. Choose AI | Choose Claude or ChatGPT / OpenAI. Sign in or use the matching API key, then test the connection. Change this later in **Setup & AI**. |
| 3. Your profile | One chat with your selected AI, mostly tap-to-answer options. It starts with "Do you have a resume?" — upload it right in the chat, or say no and the AI builds one with you (industry, experience, projects). Then three rounds: **About you** → a live mini-pipeline (scrape the job boards → apply your location/title rules → the AI rates the top candidates → shows the best with reasons) → **What the market asks** ("3 of the 8 roles I found ask for Kafka — have you used it?") → a second, sharper scan → **Sharpen**. |
| 4. Companies | Pre-filled with the employers found during the scans (job boards already verified); trim, add, re-check. |
| 5. Review & save | See the three generated YAML files, then save. |

Then open **Today** and press **Find new jobs**. This runs the full search cycle:
configured API boards, JSearch when connected, configured employer pages in Chrome,
pre-filter, fit scoring, digest and tracker export. Employer pages run in small
batches so one failure does not discard other results. The saved coverage report
shows skipped, unavailable and failed sources; a partial run is never presented as
complete. Browser searches use your connected AI account and can take several
minutes per batch. No applications are submitted. The CLI `daily` command remains
the shorter API-board cycle.

Prefer the terminal? Run each step from the CLI instead:

```bash
uv run job-pipeline auth      # choose and connect AI
uv run job-pipeline setup     # the same questionnaire, in the terminal
uv run job-pipeline doctor    # check everything is wired up
uv run job-pipeline daily     # scrape → pre-filter → deep-fit → digest → tracker
```

## Choosing ChatGPT / OpenAI

In **Setup & AI → Choose AI**, select **ChatGPT / OpenAI**. Choose:

- **Sign in with ChatGPT** to authorize this local app with your plan. Complete the browser login, then click **Test and use this connection**. Available models and limits depend on the account/workspace. Use **Load available models** to choose the main model and an optional faster parsing/screening model.
- **OpenAI API key** for separately billed API access. Enter the key on Setup, select an available model and test it. It is stored in the gitignored `.env` file.

The provider choice applies to onboarding, scoring, resume/letter generation, research, Jobi and browser search. Profiles, job history and Jobi's approval cards stay the same when you switch. Switching is blocked during active work. Existing Claude YAML model settings stay intact; OpenAI uses the main/fast model overrides from Setup.

ChatGPT uses OpenAI's [open-source Sign in with ChatGPT flow](https://developers.openai.com/siwc/token-sharing-open-source/sign-in), including browser consent, PKCE, verified identity and rotating tokens. The app stores credentials locally in `data/connections/chatgpt.json` (owner-only file permissions on Unix); they are never returned to the UI. Sign out from Setup to revoke the active session. Keep this local app bound to localhost.

**Browser differences:** OpenAI uses app-controlled Google Chrome to read public careers pages. It does not control ChatGPT's extension or your signed-in tabs. Page reads and supported public Workday searches are allowed; applications, uploads and arbitrary form submissions are blocked. Login-only and unsupported sites may be unavailable. Claude retains its existing Claude in Chrome integration. Use **Test Chrome** in Setup to check the OpenAI browser.

**Usage:** OpenAI token usage is recorded, but dollar costs are unknown. The app never reports these as zero. Use your provider's account usage controls; a nonzero monthly budget in **stop** mode blocks OpenAI calls because the app cannot enforce that dollar limit. **Warn** mode permits calls with unknown costs.

## Connecting Claude

| Mode | How | Best for |
|---|---|---|
| **Sign in with Claude** (default) | Click **Install** on step 1 (or install [Claude Code](https://claude.com/claude-code) yourself), then **Log in with Claude**: your browser opens for the Claude login, and when it says "You're all set" the page continues by itself (it runs `claude auth login` for you; the CLI keeps the sign-in in your system keychain). The app drives that CLI through the [Claude Agent SDK](https://docs.claude.com/en/docs/agent-sdk/overview), so you don't paste a key. | Claude Pro/Max users running the tool for themselves, on their own machine. No extra bill; counts against your plan's limits. |
| **API key** (Advanced) | Create a key at [console.anthropic.com](https://console.anthropic.com/settings/keys) and paste it on the Setup page. It's saved to `.env`, which is gitignored. | No Claude plan, separate billing, or sharing the app with others. Pay-as-you-go. |

> **About Claude Code login mode:** Anthropic's terms ask third-party tools to use
> API keys rather than claude.ai logins. This mode exists so you can run this
> open-source tool *for yourself, with your own Claude Code install*. Don't host this
> app for other people in this mode. If you share it, have each person use their own
> API key.

How the Claude Code mode works:
- It clears `ANTHROPIC_API_KEY` (and similar variables) from its own process, so
  the CLI uses your login instead of a key.
- Calls run one at a time with extended thinking off, which keeps them quick and
  light on your plan's limits.
- Your personal `CLAUDE.md` files are **not** loaded.

### What it costs (API key mode)

Rough numbers per run with the default models:

| Step | Model | Approx. |
|---|---|---|
| Pre-filter | Haiku-class (`llm.fast_model`) | well under 1¢ per job |
| Deep-fit | Sonnet-class | ~1–2¢ per job that passes pre-filter |
| Resume tailoring | Sonnet-class | ~2–3¢ per resume |
| Setup (one time) | both | a few cents |

The scrape filters (location, posting age, excluded titles) run **before** any LLM
call, so most postings never cost anything. Each scoring phase also stops at
`scoring.max_jobs_per_run` (default 40) jobs per run — target companies and the
newest postings first — so a big first scrape can't run up a surprise bill; run
again for the next batch. Change models and the cap in your profile's `config.yaml`.

## What lives where

```
profiles/<name>/            ONE PERSON'S data (gitignored) — written by Setup, edit freely
  config.yaml               profile + scrapers + filters + models
  resume_content.yaml       every bullet, summary, job, degree (source of all resumes)
  target_companies.yaml     companies to boost, by tier
  data/                     jobs.json, tracker.db, digests
  outputs/resumes/          generated .docx files
.env                        API key + auth mode (gitignored, shared by all profiles)

examples/profile/           a complete fictional profile — read it to see every option
prompts/                    the prompt templates (Jinja, rendered from your profile)
job_pipeline/
  llm/                      shared AI interface: Anthropic, Claude Code, OpenAI and ChatGPT clients
  onboarding/               Setup: interview, resume intake, company/ATS discovery, writer
  scrapers/                 Greenhouse, Lever, Ashby, RemoteOK, JSearch + scrape filters
  scoring/                  pre-filter, deep-fit, rubric
  digest/                   HTML digest + Chrome Claude prompt builder
  resume/                   spec builder → Claude tailor → Node .docx renderer → validator
  tracker_db.py             built-in SQLite application tracker (Track tab)
  ui/                       FastAPI backend (incl. setup_routes.py)
ui/                         Next.js frontend: Discover, Track, Setup
```

## Profiles — one complete memory per person

Several people (or several job searches) can share one install. Each **profile**
is its own folder under `profiles/` with that person's config, resume, target
companies, setup chat **and history** — Discover inbox, tracker of what they
applied to, digests and generated resumes. Nothing is shared between profiles
except your Claude connection.

- **Switch** from the chip in the top bar, or manage everything on the
  **Profiles** page (create, rename, delete).
- **Export** a profile to one JSON file (optionally with its applied-jobs
  history) and **import** it on another machine — it's restored exactly.
- **Import any other JSON about a person** (a resume export, notes, an old
  context file): Claude reads it and pre-fills a new profile's setup chat, which
  then only asks about what's missing.

```bash
uv run job-pipeline profiles list
uv run job-pipeline profiles create "Sam Lee"
uv run job-pipeline profiles use sam-lee
uv run job-pipeline profiles export sam-lee -o sam.json
uv run job-pipeline profiles import sam.json
uv run job-pipeline --profile sam-lee daily      # run one command as Sam
```

Upgrading from a version with a single `profile/` folder? It's moved into
`profiles/` automatically on first start.

## Already applied? It won't come back

The Track tab is the record of what you've acted on, and the pipeline respects it:
- Scrapes, open-web search and Chrome Claude imports **skip any job already in
  your tracker**. That includes re-posts of the same role at the same company
  under a new job ID.
- Moving a job to *applied*, *rejected* or *withdrawn* on the Track tab updates
  the matching Discover row, so it leaves your inbox.
- Jobs you dismiss in Discover are remembered too (`data/seen_jobs.json`), so a
  later scrape doesn't bring them back.

## The scoring rubric

Deep-fit scores each axis from 0 to 10 and combines them with these weights:

| Axis | Weight | Meaning |
|---|---|---|
| stack | 0.30 | how many of your core skills the JD asks for |
| level | 0.25 | seniority vs. your target levels |
| function | 0.20 | Tier A / B / C role type from your questionnaire |
| bridgeability | 0.15 | can you honestly bridge any gaps? (your listed honest gaps count here) |
| desirability | 0.10 | dream company / well-known / unknown |

`fit ≥ 8.0` → **apply**, `≥ 5.0` → **consider**, otherwise skip. You can change the
thresholds in config. Jobs at your target companies get a tier bump (+0.3 to +0.7).

## Compare recommendations and prepare for interviews

**Compare** (also linked from Discover) researches up to five final `apply` or
`consider` recommendations. It shows salary, benefits and company reviews as
**below / around / above market / unknown**, with confidence, source links and
comparison limits. Comparable location, level, currency and pay period matter;
a saved posting alone cannot establish a market rating. Interview and hiring
prospects are separate **qualitative signals**, with reasons, barriers and next
steps — not calibrated probabilities or a conversion of the fit score.

After marking a tracked application **applied**, use its **Interview prep** link
(or the Interview prep tab). Choose the stage and days available. The report
includes company/role research, process information to confirm, practice and
source-backed reported questions, truthful answer outlines, original resume
bullet evidence, a preparation schedule and questions to ask the interviewer.
Missing experience stays a gap; suggested practice is never presented as a
prediction of the actual questions.

Research is on demand, not part of the daily pipeline. It uses the existing
Claude connection: API web search in API-key mode, or bounded WebSearch/WebFetch
through the Agent SDK in Claude Code mode. No Chrome extension is needed.
Each selected job allows at most six searches (and eight page fetches in Code
mode); the structured analysis is a separate model call. Usage consumes API
credits or plan capacity, as shown before starting. Candidate identity, resume
and application notes are excluded from public search queries; profile and
resume evidence are supplied to Claude only for the subsequent analysis.

Reports are timestamped snapshots saved under `profiles/<slug>/data/research/`.
They can be reopened from the workspace and refreshed by starting another run.
They do not overwrite fit scores or tracker history. Live-research failures
produce explicit warnings and limited-evidence output, or a retryable failure.
Evidence rules, checked in code (not just asked of the model):
- Citations must point to sources actually retrieved in that run (or the saved
  posting) and to your real resume bullets.
- Sources are labelled **web page** (text was read) or **search listing** (a
  link and title only — proves the page exists, not what it says). Failed page
  fetches are dropped and reported.
- A salary / benefits / reviews rating needs a stated comparison cohort, a cited
  web page, and a short **exact quote** that really appears in that page's
  stored text. Otherwise it's shown as *unknown — not verified* with the reason.
  A saved posting or a search listing alone never sets a market rating.
- A "reported" interview question needs a readable source; otherwise it's shown
  as practice. Any figure in an answer outline that isn't in your resume or
  profile is flagged "check before using".
This still isn't a guarantee every interpretation is right — read the quotes
and sources, especially self-selected reviews and interview anecdotes.

Saved reports travel with **profile export/import** (with history): finished
reports are included and validated on import; running ones are skipped. Tests
use fictional profiles and mocked research, never live Claude calls.

## Optional extras

- **Open-web search (JSearch):** add a free RapidAPI key as `JSEARCH_API_KEY` in
  `.env`. Setup writes a few queries for you, and the **Search web** button runs them.
- **✨ Premium search (Claude in Chrome), launched by the app:** on the Companies
  step pick companies (by default the ones with no public job board) and queue a
  premium search; then **Check Chrome connection** → **Launch** (or the ✨ button on
  Discover). The app starts your Claude Code CLI with `--chrome`, and Claude browses
  each company's own careers site in your Chrome, live progress on Discover
  ("Visiting careers.nvidia.com…"). Found roles are imported into the profile
  (skipping ones you already track) and scored. It's the most thorough search but
  uses many more tokens. Safety: the session may only use Chrome's browsing tools —
  no shell, no file writes, no forms or uploads — and is told never to log in,
  apply or contact anyone.
  **The app recommends it for you.** A ✨ suggestions card on Discover (and a
  "Premium read" button on any job) proposes premium search only where it adds
  something: companies with no public job board, dream companies whose board
  returned nothing for you, and strong matches whose description looks cut off
  (or, if you need sponsorship, doesn't mention it). Before you launch it says
  what it costs in your terms: on a Claude Code login, your current 5-hour /
  weekly plan usage (when Claude exposes it) and how much of a session a
  premium search uses — measured on your own past runs; on an API key, a dollar
  estimate learned from your past runs.
  *Needs:* the Claude Code CLI with a **full Claude sign-in** (Setup → Connect
  Claude → "Log in with Claude" / "Sign in for Chrome", which runs
  `claude auth login`), and the [Claude in Chrome](https://claude.ai/chrome)
  extension signed into the same account, with Chrome open. Setup's "Connect
  Chrome" checklist checks each one and tests the connection.
  *Why the full sign-in:* Claude Code reaches the extension through Anthropic's
  browser bridge, and the bridge rejects the quick `claude setup-token` token
  ("OAuth token forbidden (403) — missing scope"). Claude Desktop being open
  doesn't get in the way.
- **Chrome Claude (browser agent):** companies without a public board get a
  copy-paste prompt in the digest. Or use **Run Chrome Claude** in Discover to queue
  a run, which a Claude Code session with the
  [Claude in Chrome](https://claude.com/chrome) extension works through by following
  `prompts/chrome_claude_runbook.md`. Import the results with
  `job-pipeline import --file run.jsonl --score`.
- **Excel tracker:** `job-pipeline tracker` writes a color-coded `data/tracker.xlsx`.

## Honesty rules (built in)

These are enforced in the prompts and in code:
- Resume parsing copies your resume as written, with metrics verbatim.
- Tailoring may only rephrase and reorder. It keeps every number and bullet ID, and
  never adds a skill, tool, employer or claim.
- Scoring uses your **honest gaps** to judge bridgeability, and its "bridge notes"
  suggest truthful framing, never fabrication.
- The questionnaire records only what you actually said.

## Changing your profile later

Nothing is locked after setup. Pick whichever is easiest:
- **Ask Jobi**, e.g. *"add Go to my skills"* or *"remove Uber from my companies"*.
- **My info** and **Resume** pages: edit everything as a form.
- **Setup → Your profile → Change my answers** reopens the setup chat with your saved
  answers (including later edits) so you can redo part of it.

Saving again backs up your current files to `*.bak`. You can also edit
`profiles/<name>/*.yaml` by hand; the app validates them at startup, so a typo fails
loudly.

## Known limits

- **Premium Chrome searches are thorough but heavy:** one company can use a good
  chunk of a Claude plan session. The app shows the cost before you launch.
- Public job-board coverage is Greenhouse, Lever, Ashby and RemoteOK; other companies
  need a premium search or the copy-paste browser prompt.
- Scores are a starting point, not a verdict. Read the reasons, and the posting.

Ideas and bug reports are welcome in [Issues](https://github.com/Angel-Uriol/claude-job-pipeline/issues).

## Development

```bash
make check          # ruff + mypy --strict + pytest
cd ui && npx tsc --noEmit && npx eslint app components lib
```

Tests run against `examples/profile/` and a fake Claude client, so they never call
the network or need a key. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE).
