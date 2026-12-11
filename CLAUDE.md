# Prism

Personal deep-research system. Takes a question (with optional sources), decomposes it into a layered research plan, dispatches researcher subagents in parallel, iterates adaptively against director critique, then synthesizes a final report that thinks as a graph rather than as a stack of summaries.

This is for the user's own thinking. Not advice for anyone else. Skip disclaimer boilerplate.

## Architecture

Four agents, three entry points. Plus six utility commands with no agent — `/journal` and `/what-if` write only local tracking, `/sync-portfolio` hits SnapTrade directly (and is the only source of trade data — there is no manual trade log), `/options`, `/options-watch` and `/technical-analysis` are read-only (no files, no git). The commands are **independent** — none assumes another ran first. They can be chained, but nothing depends on it.

| Command | Agent(s) | Prompt file(s) |
|---|---|---|
| `/scout <focus>` | scout | `.claude/agents/scout.md` |
| `/research <question>` | research-director (rubric) + researcher(s), dispatched by the `/research` command | `.claude/agents/research-director.md`, `researcher.md` |
| `/podcast <run-dir>` | podcast-producer | `.claude/agents/podcast-producer.md` |
| `/journal <reflection>` | — (local tracking direct) | `.claude/commands/journal.md` |
| `/what-if <scenario>` | — (local tracking direct) | `.claude/commands/what-if.md` |
| `/sync-portfolio [focus]` | — (SnapTrade direct) | `.claude/commands/sync-portfolio.md` |
| `/options <intent>` | — (`scripts/options_pick.py`, read-only) | `.claude/commands/options.md` |
| `/options-watch [focus]` | — (`scripts/options_watch.py`, read-only) | `.claude/commands/options-watch.md` |
| `/technical-analysis <tickers \| held> [intent]` | — (`scripts/technical_structure.py`, read-only) | `.claude/commands/technical-analysis.md` |

The agents' prompts are the rubrics; if output quality drifts, tighten the relevant prompt rather than adding scaffolding.

## Scout flow

0. **Query spec** — the scout agent expands the user's **focus** into `scouts/<timestamp>/queries.json` (GDELT query strings, HN keywords, EDGAR full-text terms + tickers). It also copies the user's curated X follow list from `.claude/scout-x-feeds.json` into `x_handles` (standing accounts, not focus-derived; omitted if that file is absent). The focus sets direction; the agent picks the probes specific enough to spike.
1. **Signals** — `scripts/fetch_signals.py scouts/<timestamp> scouts/<timestamp>/queries.json` pulls normalized records into `scouts/<timestamp>/signals.json` from GDELT, Hacker News, SEC EDGAR (free, no auth) and — when `X_BEARER_TOKEN` is set and `x_handles` is non-empty — recent X posts from the curated follow list. No LLM; one dead or unconfigured source degrades to a warning.
2. **Cluster & score** — the scout agent clusters signals into candidate themes, checks overlap against `reports/` (a covered topic with a fresh signal resurfaces as a follow-on — overlap is not an automatic drop), scores by relevance/novelty/researchability, and writes `scouts/<timestamp>/brief.md`.
3. **Commit** — `/scout` commits the brief on its own `scout/<timestamp>` branch and opens a PR. It does **not** kick off research — the brief lists ready-to-run questions the user can pass to `/research` separately.

## Research flow

**Orchestration**: the `/research` command is the orchestrator — it's the top-level session, so it's the only thing that can spawn `Agent` subagents. `research-director` runs as a resumable subagent that holds the rubric (planning, critique, synthesis) but has no dispatch tool of its own: whenever it needs researchers run, it writes a dispatch manifest (`reports/<run>/dispatch-manifest.json`) and stops; the command reads it, dispatches `researcher` subagents in parallel, gate-checks their output files, and resumes the director with the results. This repeats across rounds until the director's reply is the final report-back instead of another manifest. If `Agent` is unavailable to the command, the run fails fast with a clear message — it never falls back to the director (or the command) doing research inline.

1. **Intake** — director parses question + sources + effort.
2. **Decompose** — director writes a two-layer question tree to `reports/<run>/plan.md` (including `dispatch_mode: subagent` as a record of this orchestration). Layer 1 = broad themes, Layer 2 = specific researchable items.
3. **Allocate** — director groups Layer-2 items into 3–8 bundles.
   **Ticker scope: US-listed only.** Ticker hypotheses, deep dives and verdicts cover only names trading on a US exchange (NYSE / Nasdaq / NYSE American) — foreign companies via their US ADR listing only. Non-US-listed names (e.g. Korea, China/HK, Taiwan) may appear in round-1 narrative as context but never as tickers.
4. **Dispatch (parallel)** — director writes a dispatch manifest; the command fires one researcher per bundle in parallel and resumes the director.
5. **Critique & iterate (adaptive)** — director reads all reports, writes per-report critiques to `critiques/round-N.md`, writes a revision manifest for only those needing work; the command dispatches revisions and resumes the director. Repeats until satisfied OR effort cap hit (`quick`=0 rounds, `low`=1, `medium`=2, `high`=4 — upper bounds; director may stop earlier). **Effort defaults to `quick`** — the command never asks; a deeper run needs an explicit `effort:<level>` flag (or a plain-words ask like "high effort" / "deep dive"). `quick` shrinks the whole pipeline, not just revisions: 2–3 bundles at survey depth, no critique files, and one combined ticker-scan researcher (`tickers/ticker-scan.md`) instead of per-ticker deep dives.
6. **Synthesize** — director writes `final-report.md` as a graph: connections, contradictions, cascades, emergent picture. Tickers section included only if the question implies investable output.
7. **Commit** — `/research` commits the run on its own `research/<YYYY-MM-DD>-<slug>` branch and opens a PR.

## Podcast flow

1. **Verify** — `/podcast` syncs `main`, confirms the target `final-report.md` is present (the research PR must already be merged), and checks `OPENAI_API_KEY`.
2. **Script** — podcast-producer reads the report, writes an outline, then a Moderator / Lead / Skeptic dialogue script. No new research; every claim traces back to the report.
3. **Synthesize** — per-line TTS via `scripts/tts_synthesize.py` (OpenAI), then ffmpeg stitches into `episode.mp3`. ~$0.30/episode.
4. **Commit** — `/podcast` commits the podcast dir on its own `podcast/<slug>` branch and opens a PR.

## Journal flow

A lightweight capture command for the user's own thinking — reflections, hesitations, imagined scenarios, roads-not-taken — surfaced in the dashboard timeline for later review. It is also where the user's reasoning about trades lives (the trades themselves come from the broker ledger). No agent, no research.

1. **Sync + refine** — `/journal` syncs `main`, takes everything after `/journal` as a raw reflection (asks for it if empty), and helps the user refine it into clearer prose — preserving voice, stance, and doubt — before storing the approved text.
2. **Link (always asked)** — suggests related research runs (keyword/ticker matches + recent runs) and tickers (tagged `[PORTFOLIO]`/`[NEW]`), and asks which to link.
3. **Persist** — appends an entry (`journal-<YYYYMMDD>-<seq>`) to `tracking/journal.json` and, when `scripts/dashboard_due.py` says so at commit time, regenerates the dashboard (the entry renders as a violet node in the Timeline view).
4. **Commit** — `/journal` commits on its own `journal/<YYYY-MM-DD>-<NNN>` branch and opens a PR (same git flow as `/scout`).

## What-if flow

Counterfactual comparison of concrete trade histories — **not** strategy backtesting (no rebalancing rules, dividends, or intraday fills; daily closes only). Scenarios live in `tracking/hypotheticals.json` (schema in `tracking/README.md`) and can be overlaid as dashed lines on the dashboard's P&L value chart — the chart shows the actual portfolio only by default; active scenarios are picked from its "Compare with what-if" dropdown.

1. **Classify** — `/what-if` takes everything after it as either a new scenario (default) or a management request (archive / reactivate / rename), detected by intent. Scenarios are matched by name substring first, then `id`.
2. **Parse** — a new scenario becomes one of three types: `substitute` (clone the actual trade log with ticker swaps — same dollars into the swapped ticker at its close; swapped sells sell the same fraction of the hypothetical position), `benchmark` (every actual trade re-executed into one ticker, e.g. SPY), or `standalone` (explicit hypothetical trade list; DCA phrasings expanded to dated trades). Shares/prices are never stored for derived trades — `scripts/generate_dashboard.py` derives them from daily closes.
3. **Preview** — `python3 scripts/generate_dashboard.py --whatif-preview <id>` prints the scenario's value / invested / P&L (and, for substitute/benchmark, the P&L delta vs actual) without writing HTML. Price history is cached per day in the gitignored `tracking/price-cache.json`, so iterating is cheap.
4. **Commit** — `/what-if` commits on its own `whatif/<YYYY-MM-DD>-<NNN>` branch and opens a PR (same git flow as `/journal`). IDs are `whatif-<YYYYMMDD>-<NNN>`, immutable; `status` flips between `active`/`archived` instead of deleting; each scenario keeps a fixed `color_index` so chart colors never reshuffle.

## Sync-portfolio flow

Pulls the **real brokerage state** and **activity history** via SnapTrade (Personal API key — HMAC-signed requests, read-only for Fidelity, no userId/userSecret; the key resolves the user) and reviews it. The broker is the record of what traded: nothing is logged by hand. Two modes, chosen automatically by capability:

1. **Detect** — `SNAPTRADE_CLIENT_ID` + `SNAPTRADE_CONSUMER_KEY` present (env or `.env`) → sync mode; absent (e.g. a cloud sandbox without the keys) → **review-only mode**: no fetch, no writes, no git — the same review runs against the committed `tracking/brokerage-snapshot.json` and `tracking/ledger.json`, led by a staleness warning from its `fetched_at`.
2. **Fetch** (sync mode) — `scripts/fetch_snaptrade.py tracking/brokerage-snapshot.json --ledger tracking/ledger.json` writes accounts, balances (derived cash), positions, open option contracts, and lookback-window activities, and merges every activity into the append-only ledger by SnapTrade activity id — an empty ledger gets the account's full history (stdlib-only; backs off on rate limits; account numbers masked to last 4; exit 2 = creds missing → fall back to review-only).
3. **Ledger check** (read-only) — `scripts/ledger.py` cross-checks the ledger (plus synthesized opening lots for holdings that predate it) against the snapshot's shares; mismatches are reported, never patched.
4. **Review** — terse, investor-stance read of the snapshot: concentration, cash, per-position P&L, open options (share encumbrance from short calls, near/past expiries, assignment risk), held names with no research run in `reports/` (→ ready-to-run `/research` questions), and held names whose latest research is >6 months old.
5. **Commit** — `/sync-portfolio` commits the snapshot + ledger on its own `sync-portfolio/<timestamp>` branch and opens a PR. The ledger is a dashboard input, so the dashboard regenerates when due.

## Options flow

Intent-driven option picks, read-only — no branch, no PR, no files. `/options` returns **one pick + a runner-up** for the stated intent. The split that decides scoring is which side the user wants to win: **income** (`cc`, `csp` — the option should expire worthless) vs **value** (`hedge`, `bullish` — the option should gain value). **SnapTrade has no chains** (only contracts already held, with a mark); chains come from Yahoo via yfinance (`Ticker.options` / `option_chain`: bid/ask/OI/volume, ~15-min delayed, no greeks, no IV history), with Nasdaq's public option-chain endpoint as the no-key fallback when Yahoo refuses — `scripts/option_chains.py` wraps the ticker, and the output's `chain_source` says which answered.

1. **Engine** — `scripts/options_pick.py <cc|csp|hedge|bullish> TICKER` solves IV from the bid/ask mid, computes delta / P(ITM) (Black-Scholes, no dividends, european), joins `technical_structure.analyze()` levels, earnings date, 30d realized vol (`iv_rv`; no IV rank is possible without history) and the snapshot (unencumbered shares, free cash, long options already held on the name). Fills are modeled at mid ±25% of the spread. Income score = annualized yield × P(OTM). `hedge` (long put / put spread / collar) is valued the day after the event with an IV-crush assumption and scored by protection at −10/−20% per unit of loss at 0/+10/+20%. `bullish` (long call / call debit spread) is valued at the user's horizon date and scored by scenario-weighted return on premium vs a target price. `scripts/options_screen.py` is the portfolio-wide income scan used for a bare `/options`.
2. **Judge** — `/options` overlays `research_index.py` verdicts and applies the rubric in `.claude/commands/options.md` (would-you-accept-assignment, strike behind a confluent level, earnings in window, sizing vs the user's cash-weight target, netting against long options already held).
3. **Report** — fixed template per pick: ticker, expiry, strike(s), est. fill, size, max gain/loss, breakeven, then the plain-English bet (`plain_english` from the engine), how you win/lose, why this strike/date. Never places orders; option fills land in `tracking/ledger.json` via the next `/sync-portfolio`. Out of scope for `/options`: condors, calendars, straddles (rolls are drafted by `/options-watch`).

### Options-watch flow

Daily maintenance over contracts **already held** — scheduled by the user, never by the repo. Read-only and stateless: it writes nothing to the repo and cuts no branch, so a daily run leaves no diff/PR. With SnapTrade credentials it fetches fresh holdings to a **scratch path** (`scripts/fetch_snaptrade.py /tmp/...`), else it reads the committed `tracking/brokerage-snapshot.json` and leads with its age (flags are provisional on a stale snapshot).

1. **Flag** — `scripts/options_watch.py`: shorts → `CLOSE_EARLY` (≥75% of premium kept), `EXPIRING` (≤7d), `ITM`/`HIGH_DELTA` (assignment), `EX_DIV` (short call ITM before an ex-dividend date), `STALE`; longs → `DECAY` (OTM, ≤21d), `EXPIRING`, `STALE`.
2. **Roll draft** — for `ITM`/`HIGH_DELTA`/`EXPIRING` shorts: buy-to-close + sell 7–45 days past the current expiry, |delta| ≤ 0.30, net credit preferred, OTM rolls never move the strike closer to the money. `CLOSE_EARLY` gets no roll — close, then `/options` for a fresh pick.
3. **Report** — quiet by default (one line when nothing is flagged); otherwise one block per contract with the action (close / roll / let expire / accept assignment / hold), the dollars, and the roll's net credit or debit.

## Technical-analysis flow

`/technical-analysis NVDA TSM` (or `held`, optionally with an intent — "trim?", "covered call?", "sell puts?", "swing?") reads the chart in **both directions**: add / wait / no, trim / hold for held names, covered-call and cash-secured-put timing with a strike guide, and long/short swing plans — read-only, no files in the repo, no branch. It runs the **same engine `/research` uses** for the setup half of its Market verdicts, so the two agree on any given day.

1. **Engine** — `scripts/technical_structure.py <TICKER...> --chart-dir <tmp> --ledger tracking/ledger.json`: the chart structure (trend, levels, chips, volume profile, AVWAPs, divergences) plus the decision blocks:
   - `reversals` — bottoming patterns (止跌形态) in the last 20 sessions: hammer, bullish engulfing, morning star, capitulation volume (with a lighter-volume retest that holds), double bottom (neckline trigger + an early trigger), base breakout. Each carries the level it formed at (≥2 kinds of evidence within one ATR, or the 200-day — the pattern's own swing never counts), a **trigger** (the close that confirms it) and a **stop** (the low that voids it), and a status: `confirmed` / `pending` / `expired` / `failed`.
   - `setup` — regime (`falling` / `range` / `rising`) → signal (`add` / `wait_confirmation` / `wait_pullback` / `wait_gate` / `no_add`). **In a falling regime the only `add` is a confirmed bottoming pattern at a level that is fresh (≤10 sessions) and not given back** — no pattern means no buy, whatever the valuation.
   - `tops` — the mirror image: topping patterns in the last 20 sessions — shooting star, bearish engulfing, evening star, buying climax, double top (neckline), top breakdown (distribution) — detected by running the bottom detectors on price-negated bars, so tops and bottoms share one set of rules. `trigger` = the close below which the top confirms, `stop` = the high that voids it. `stretch` — overbought / oversold (RSI14, ATRs from the 20/50-day, Bollinger %b) and a volatility-squeeze flag.
   - `exit_setup` — the sell side for a held position: `trim` (confirmed top at a confluent level) / `trim_on_bounce` (confirmed, but price already >2 ATR below the trigger — don't sell the washout) / `watch_top` (pending) / `extended` (overbought) / `at_resistance` / `broken` (falling regime) / `hold`, with trigger, invalidation and a trailing stop. Core holdings are never sold on a chart alone: for them `trim` / `broken` means pause adds, sell calls into strength, check the thesis.
   - `options_timing` — covered-call and cash-secured-put timing (`favorable` / `neutral` / `unfavorable`) from the entry and exit setups and stretch, with a strike guide from the level map (CC ≥ the first confluent resistance ≥1 ATR up; CSP ≤ the first confluent support at/below the pattern stop). `/options` does the chain math. `swing` — long and short (bearish: puts / trimming, never shorting a core holding) plans: entry, stop, targets, reward:risk.
   - `gate` — SPY's own setup: `closed` (falling and below its 200-day, no confirmed bottom) turns single-name adds into `wait_gate`; index ETFs are the dip vehicle and follow the user's plan dip rules instead. `spacing` — minimum gap between buys = 2.5 × the 1-year average daily range (clamped 3–20%) and, from the ledger, the last fill and the next buy price.
2. **Judge** — `/technical-analysis` maps the signals to calls per name (entry **Add now** / **Wait** with the trigger or zone / **No**; exit **Trim** / **Watch** / **Don't chase** / **Broken** / **Hold**; CC / CSP timing; swing) and can only make them more cautious: a plan rule in `journal.json` ("no more buys", targets), spacing too close, earnings inside the zone or option window, or a news shock downgrade it; nothing upgrades a falling-regime call without a confirmed pattern.
3. **Report** — one table (price, regime / stretch, entry call, exit call, CC / CSP, swing, key levels, note) plus the annotated charts (bottoming patterns under their candles, topping patterns above, with status and trigger).
4. **Backtest** — `scripts/backtest_technical.py <TICKER...> [--years 3] [--gate]` replays the engine point-in-time (history truncated to each day) and scores every signal against what happened next: forward returns vs baseline per entry / exit signal, option-strike keep rates vs a same-distance random strike, and swing win rate / R. The engine's thresholds should be tuned against it, not by eye.

## Git convention

Every run lands as its **own branch + Pull Request** — never a direct commit to `main`. The **agents never touch git** — the commands own it. Remote is named `origin`; base branch is `main`.

**Branch-first, uniform across all six git-writing commands** (`/options`, `/options-watch` and `/technical-analysis` are read-only and exempt). Every command follows the identical order: **compute a standardized branch name up front → pull `main` → cut the branch off `main` → do the work *on the branch* → commit → PR → merge.** The branch is created *before* any work, so the run happens on its own branch from the first write — `main`'s working tree is never touched. Because the name is fixed up front, the agents are told the exact run-dir to write into (they no longer invent their own).

Standardized branch names — `<type>/<identifier>`, all date-prefixed, all computable before the work:

| Command | Branch | Identifier (computed up front) | Run dir |
|---|---|---|---|
| `/scout` | `scout/<YYYY-MM-DD-HHMMSS>` | `date +%Y-%m-%d-%H%M%S` (per-second; multiple/day never collide) | `scouts/<id>/` |
| `/research` | `research/<YYYY-MM-DD>-<slug>` | today + kebab slug the command derives from the question | `reports/<id>/` |
| `/podcast` | `podcast/<YYYY-MM-DD>-<slug>` | basename of the target report dir (already `YYYY-MM-DD-<slug>`) | writes into `reports/<id>/podcast/` |
| `/journal` | `journal/<YYYY-MM-DD>-<NNN>` | today + next per-day sequence from `journal.json` | — (tracking file) |
| `/what-if` | `whatif/<YYYY-MM-DD>-<NNN>` | today + next per-day sequence from `hypotheticals.json` (bumped past existing branches for management runs) | — (tracking file) |
| `/sync-portfolio` | `sync-portfolio/<YYYY-MM-DD-HHMMSS>` | `date +%Y-%m-%d-%H%M%S` (per-second, like `/scout`) | — (tracking files) |

**Prompt-first for anything remote — one ship gate.** Local branch creation is cheap and unprompted; the run does its work on the branch, then the command shows the run's results first (e.g. `/research`'s verdict table, `/scout`'s ranked list) — as text, **and** inside the prompt as the option `preview` (mid-turn text isn't reliably visible), **and** again in the final message — plus the files, then asks the **ship gate**: **one** `AskUserQuestion` call with **one** question covering every externally-visible step at once:

- **Ship it — commit, push, open PR, merge** (Recommended, listed first)
- **Commit, push & open PR — leave it open** (merge on GitHub later)
- **Don't commit** (decline path)

Both shipping options' `preview` carries the run's results plus the dashboard decision (below). Nothing is pushed or merged without the user picking a shipping option; free-text "Other" answers (e.g. "ship it but skip the dashboard") are honored as written.

**The dashboard is committed, regeneration is rule-based (no prompt).** `dashboard/index.html` is a tracked file. Any command that mutates a dashboard **input** — `/sync-portfolio`, `/journal`, and `/what-if` (tracking files) and `/research` (a new `final-report.md`) — decides regeneration with `python3 scripts/dashboard_due.py` instead of asking. It prints `regenerate: …` (exit 0) only when **now is a NYSE trading day after that day's close (13:00 PT; 10:00 PT on early-close days) and no commit on `main` has touched `dashboard/index.html` since that close** — i.e. once per trading day, on closing prices; otherwise `skip: …` (exit 1). The generator fetches live prices via yfinance (slow), so this keeps it to one regen per close. The command runs the check before the ship gate and states its one-line decision in the gate's preview; if the user ships, it runs `python3 scripts/generate_dashboard.py` on `regenerate` (or when the user's invocation/answer explicitly asks for a regen) and stages `dashboard/index.html` **with the run**; on `skip` the committed dashboard is left as-is. A regen error is reported but never blocks the commit. `/scout` and `/podcast` touch no dashboard input, so they neither check nor regenerate.

Canonical procedure (each command substitutes branch / paths / title):

```bash
# ── at the start, before any work ──
test ! -e .prism-engine || { echo "engine repo — run this in your private repo"; exit 1; }   # engine-repo guard
git status --porcelain                               # clean-tree guard: unrelated changes → stop & report
git switch main && git pull --ff-only origin main    # the ONE sync
git switch -c <type>/<identifier>                     # branch off fresh main, BEFORE the work
# set_session_title tool available → set the session title to "<type>: <English identifier>" NOW (see Session title)
# ... the command does its work ON THE BRANCH: agent run / file writes ...
# ── at commit time, after showing files + the ship gate's yes ──
python3 scripts/dashboard_due.py && python3 scripts/generate_dashboard.py   # only if the run mutated a dashboard input
git add <run-paths>                                   # + dashboard/index.html if regenerated
git commit -m "<type>: <slug> (<date>)"
git push -u origin <type>/<identifier>
gh pr create --base main --head <type>/<identifier> --title "<type>: <slug>" --body "<one line>"
# ── if the user picked "Ship it" (merge) ──
gh pr merge --squash --delete-branch
git switch main                                       # always finish on main
```

- **Engine-repo guard** — `.prism-engine` at the repo root marks the public engine repo (prism-shared); every command except `/sync` stops there and points the user to their private repo. Single-repo setups delete the marker.
- **Clean-tree guard** — before pulling/branching, if `git status --porcelain` shows changes unrelated to this run, stop and report; never stash or sweep them in.
- **Decline path** — if the user picks *Don't commit* at the ship gate, return to `main` and drop the unused local branch: `git switch main && git branch -D <type>/<identifier>` (the work returns to the working tree; nothing was pushed). Tracking-file edits already made remain in the working tree — only the branch is discarded.
- **Session title** — every command sets the session title as its own required step right after the branch cut (`/sync-portfolio`: right after mode detection, so review-only runs get one too): when a `set_session_title` tool is available (cloud sessions), call `get_session` with no `session_id` for this session's id, then `set_session_title` with `<type>: <English identifier>` (e.g. `research: nvda-power-cooling`) — for every input, English or not. No tool (local CLI) → skip silently. The ship gate step re-checks it first: if it didn't run, run it before showing the gate.
- **Failure rule** — any git/`gh` failure: report and stop, no destructive retry.
- PRs are merged only when the user picks *Ship it* at the ship gate; otherwise left open to merge on GitHub. `/podcast` additionally expects its target report to already be merged into `main` (it verifies the report is present right after the sync, before cutting the branch).

## Two-repo sync

Prism lives in two sibling repos:

- **prism-shared** (public) — the engine: `scripts/`, `.claude/agents/`, `.claude/commands/`, `.claude/hooks/` + `.claude/settings.json`, `CLAUDE.md`, `README.md`, `setup.sh`. Canonical home for all feature work. Tracking JSONs are empty templates; `scout-x-feeds.json` holds placeholder handles.
- **prism** (private) — the daily driver: the same engine **plus** personal data (`reports/`, `scouts/`, `memos/`, real `tracking/*.json`, generated `dashboard/index.html`, real X follows, `.env`) and `ops/README.md` — the exact recipe of the user's hosted environment and scheduled tasks (names, schedules, prompts; never secret values), kept so either can be recreated in any harness.

**Rules:**

- Engine changes belong in **prism-shared first**, then sync to prism. When a change lands in prism first (it happens — that's where daily work runs), port it back to prism-shared promptly.
- Engine files should be **byte-identical** across the two repos. The only expected diffs are the `.prism-engine` marker (prism-shared only) and personal data: `tracking/*.json`, `dashboard/index.html`, `.claude/scout-x-feeds.json`, `.claude/settings.local.json`, `.claude/podcast-cast.json`, `.env`, `reports/`, `scouts/`, `memos/`, `ops/`. When the hosted environment or a scheduled task changes, update `ops/README.md` in the same session.
- **Nothing personal ever enters prism-shared** — no real handles, account numbers, keys, personal paths, or tracking data. prism → prism-shared is a port with sanitization, not a copy.
- Sync commits reference the source repo's PR (`sync: <what> from prism (#N)`), so direction and provenance are recoverable from history.
- `/sync` (`.claude/commands/sync.md`) automates the whole flow: diffs the engine set, infers direction from git history, sanitizes, and lands a PR in the receiving repo per the Git convention.

## Output layout

```
scouts/                        # only if /scout was run
  YYYY-MM-DD-HHMMSS/           # one dir per scout run (timestamped — multiple/day OK)
    queries.json               # focus → per-source query spec the agent built
    signals.json               # raw normalized signals from GDELT/HN/EDGAR
    brief.md                   # ranked candidate themes
reports/
  YYYY-MM-DD-<slug>/
    plan.md
    dispatch-manifest.json     # transient — director's current-phase dispatch list for the command to execute; overwritten per phase, harmless left on disk
    individual/
      01-<topic-slug>.md
      02-<topic-slug>.md
      ...
    critiques/
      round-1.md
      round-2.md
    ticker-hypotheses.md       # only if investable — director's per-ticker hypotheses + open questions
    tickers/                   # only if investable
      <TICKER>.md              # per-ticker deep dive (quick runs: one ticker-scan.md instead)
      ticker_stats_<TICKER>.json
      chart_<TICKER>.png       # annotated K-line chart (levels, break level, divergences, chips)
      ticker_13f_<TICKER>.json # only when include_13f: yes
    final-report.md
    podcast/                   # only if /podcast was run
      outline.md
      script.md
      segments/                # NNN-<role>.mp3 per turn
      episode.mp3
      episode.json
tracking/
  ledger.json                  # brokerage activity history (every fill, option trade, dividend, corporate action), merged by /sync-portfolio
  journal.json                 # free-form reflections written by /journal
  hypotheticals.json           # what-if scenarios written by /what-if
  brokerage-snapshot.json      # real brokerage state fetched from SnapTrade by /sync-portfolio
dashboard/
  index.html                   # generated by scripts/generate_dashboard.py; tracked — regenerated + committed by the command that mutates a dashboard input (sync-portfolio / journal / what-if / research) when scripts/dashboard_due.py says it's due (once per trading day, after the 13:00 PT close)
```

Cast voices live in `.claude/podcast-cast.json` (created on first `/podcast` run, reused after). Helper at `scripts/tts_synthesize.py` does the OpenAI HTTP calls. The scout's curated X follow list lives in `.claude/scout-x-feeds.json` (hand-edited; `handles[]` with optional `topics`/`note`).

## Tracking

Four persistent JSON files live in `tracking/` and are committed with the journal / what-if / sync-portfolio PR that changes them.

```
tracking/
  ledger.json        # brokerage activity history from SnapTrade via /sync-portfolio — source of truth for what traded
  journal.json       # free-form reflections: every /journal entry with linked runs/tickers
  hypotheticals.json # what-if scenarios: substitutions / standalone portfolios / benchmarks
  brokerage-snapshot.json # real brokerage state (accounts/positions/options/activity) from SnapTrade via /sync-portfolio — source of truth for holdings
```

**Symbols & reconciliation** — one rule each, in code, shared by every consumer; commands call the scripts instead of re-deriving the rule in prose:

- **Ticker identity** — `scripts/symbols.py`. Canonical = the Yahoo Finance spelling (`BRK-B`, `000660.KS`; crypto stays `BTC`, quoted as `BTC-USD`). Normalize at write boundaries (SnapTrade fetch keeps the broker's spelling as `raw_symbol`; `/journal`, `/what-if`, research dispatch run `python3 scripts/symbols.py --check <SYM>`); readers canonicalize both sides, so legacy spellings on disk keep working — **no backfills, no renames**. `canonical()` fixes spelling only; `economic_group()` (GOOGL → GOOG) is the deliberate share-class merge for research coverage and the dashboard, never for trade matching.
- **Research coverage + verdicts** — `scripts/research_index.py <TICKER>...` (used by the dashboard, `/sync-portfolio`, `/journal`).
- **Trades** — `scripts/ledger.py`: stock trades from the ledger (fills + share transfers; options, cash sweep and CUSIP-keyed legs excluded), opening lots for pre-ledger holdings, and the shares cross-check against the snapshot.
- **Consistency** — `scripts/check_consistency.py` reports (never fixes) non-canonical symbols, non-symbol ticker files, broken `report_path` links, duplicate ledger ids. Full scan = informational (legacy is tolerated); `--paths` = only what this run introduced vs git HEAD — every data-writing command runs it before its ship gate.

**Research lives in `reports/`, not in tracking.** There is no per-ticker thesis store, watchlist, or event tracker. Anything that needs a ticker's research history (the dashboard's automatic trade links, `/journal` run suggestions, `/sync-portfolio`'s held-without-research and stale-research checks) reads it from the reports themselves: a run covered a ticker if `tickers/<TICKER>.md` exists or its `final-report.md` mentions `$<TICKER>`, and its Market verdict comes from the verdict table (or the `### $TICKER — <verdict>` heading, or the ticker file's `**Market verdict:**` line). `brokerage-snapshot.json` is the **source of truth for what's held** (positions, shares, cost, cash, P&L); `[PORTFOLIO]` badges everywhere come from the `symbol` values across its `accounts[].positions[]`.

(`tracking/price-cache.json` may also exist — a gitignored daily-close cache written by `scripts/generate_dashboard.py`, refetched whole per ticker per day. Never committed.)

**What feeds in**: `/sync-portfolio` overwrites `brokerage-snapshot.json` with the fetched brokerage state and merges every fetched activity into `ledger.json` (append-only, keyed by SnapTrade activity id — the broker's own record; nothing is logged by hand). `/journal` writes each reflection to `journal.json` (date, text, `linked_research[]`, `linked_tickers[]`) — the place for the *why* behind trades. `/what-if` writes scenarios to `hypotheticals.json` (create + archive/reactivate/rename; schema in `tracking/README.md`) — local only. Research, podcast, and scout write no tracking files.

**What consumes them**: scout and research-director read `brokerage-snapshot.json` for the `[PORTFOLIO]` set, and scout reads recent `ledger.json` fills for portfolio-activity context; `/journal` tags the same way. `scripts/generate_dashboard.py` reads `ledger.json` (via `scripts/ledger.py`, plus the snapshot for opening lots), `journal.json`, and `hypotheticals.json` plus `reports/` to generate `dashboard/index.html` (timeline with research/trade/journal nodes, research-to-trade alignment, per-ticker drilldown with P&L and research history, and what-if scenario overlays on the P&L value chart). Each fill is linked automatically to the newest research run covering its ticker dated on/before the fill (≤180 days), with that run's Market verdict. `/sync-portfolio` reads `brokerage-snapshot.json` and `ledger.json` (its review-only fallback when SnapTrade credentials are absent) plus `reports/`.

(`/log-trade`, its hand-kept `trades.json`, and the Notion Investment Log mirror were retired on 2026-11-08 — the broker ledger replaced them. The old file lives in git history.)

**journal.json structure**: `{ last_updated, entries: [{ id, date, text, linked_research: [{ run, date, report_path, linked_at }], linked_tickers: [<symbol>] }] }`. Append-only log — entries are not snapshots and are never auto-pruned. Entry `id` is `journal-<YYYYMMDD>-<seq>` (per-day sequence).

## Investor stance

The user is primarily a long-term investor (multi-year core holdings) who also keeps a small sleeve of swing trades and speculative positions. Judge every investment-relevant claim on the horizon the question implies; when it doesn't say, default to long-term. For long-term calls, a quality compounder at full valuation can still be the right buy if the multi-year runway is durable, while a name pricing in assumptions even base-case multi-year execution can't justify is not, even when the thesis is directionally right. For short-term / speculative calls, what matters is a concrete catalyst, its timing, and asymmetric risk/reward — a weak multi-year case does not by itself rule out a good trade.

## Voice

- Terse. Falsifiable. No hype, no hedging-just-to-hedge.
- Every empirical claim links to a source (URL or filing path).
- Reasoning steps explicit. Never "obviously" or "clearly" to paper over a jump.
- If something is unknown, say "unknown" — don't write fluently past it.
- State conviction explicitly when claims are uncertain.
- Always write in English — session names, saved files, and every message returned — regardless of the input language. Quoting short passages in the original language (e.g. Chinese) is fine when the input or a source is in that language and the quote is needed.
- **Session titles are not set by this file.** Claude Code titles a session from the first prompt with a separate model call that never reads `CLAUDE.md`, so the rule above can't reach it. Two mechanisms enforce it instead: (1) the `UserPromptSubmit` hook in `.claude/settings.json` (`.claude/hooks/english_session_title.py`) sets an English title — slash command + the prompt's English words/tickers — whenever the first prompt contains CJK text; (2) every command sets the title itself, as a required numbered step right after the branch cut, whenever a `set_session_title` tool is available (cloud sessions) — for English input too, so no judgment call can skip it — and its ship gate re-checks it (see **Session title** under Git convention). The hook only covers the first title for CJK prompts and can't know the run's identifier, so the command step is the one that matters.

## Data sources

- **Web search + WebFetch** for news, transcripts, IR pages, reporting, social signal.
- **Scout signal sources** (used by `scripts/fetch_signals.py` for discovery, not deep research):
  - **GDELT DOC 2.0** — `https://api.gdeltproject.org/api/v2/doc/doc` (free, no key). `mode=timelinevolraw` for coverage-volume spike detection; `mode=artlist` for representative articles. Rate-limits hard — the helper retries with backoff.
  - **Hacker News (Algolia)** — `https://hn.algolia.com/api/v1/search_by_date` + `.../search?tags=front_page` (free, no auth). Points/comment velocity.
  - **X API v2** — `https://api.x.com/2/users/by/username/:handle` then `.../2/users/:id/tweets` (bearer auth via `X_BEARER_TOKEN`; needs a tier with user-timeline read). Recent original posts (excludes reposts/replies) from the curated follow list in `.claude/scout-x-feeds.json`, scored by `engagement_velocity` (likes+reposts+quotes per hour). The only paid/keyed scout source — unset token degrades to a warning and the source is skipped.
- **SEC EDGAR** (free, no auth, requires `User-Agent` header with a contact email — set `EDGAR_CONTACT_EMAIL` in `.env`; the fetch scripts read it, falling back to a generic placeholder if unset):
  - Full-text search: `https://efts.sec.gov/LATEST/search-index?q=...&forms=...` (used by the scout for focus-term filing hits)
  - Ticker → CIK: `https://www.sec.gov/files/company_tickers.json`
  - Filings: `https://data.sec.gov/submissions/CIK{10-digit-padded}.json`
  - Company facts: `https://data.sec.gov/api/xbrl/companyfacts/CIK{10-digit-padded}.json`
  - **13F institutional breadth** — `scripts/fetch_13f_breadth.py <TICKER> <out.json>` pages full-text search over 13F-HR filings and writes per-quarter counts of distinct institutions holding the name (deduped by filer CIK) plus new/exited holders vs the prior quarter. 13F info tables key on CUSIP, not ticker — the script keeps a lazily-grown, gitignored cache at `.claude/cusip-map.json`; for an uncached ticker the researcher looks the CUSIP up once and passes `--cusip`. A **confirmation lens** for ticker deep dives (researcher Step 3d): what matters is direction across 2–3+ consecutive quarters of holder count and new-position velocity — never a discovery signal (filings lag up to 45 days) and never a verdict driver on its own. **On by default only at effort=high** (it takes minutes per name); other efforts skip it unless the user explicitly asks for the 13F/institutional lens — the director passes `include_13f: yes/no` in each ticker dispatch.
- **Yahoo Finance via yfinance** (`pip install yfinance`) — used by `scripts/fetch_ticker_stats.py` for per-ticker financial stats (price, PE ratios, margins, quarterly financials, price history) plus a `technicals` block: 50/200-day MAs, RSI(14), trailing returns, relative strength vs SPY (the free capital-flow proxy), a volume trend, and a `structure` read from `scripts/technical_structure.py` — trend (MA stack, major swings, ADX), MACD, bearish/bullish divergences, a turnover-decay chip distribution (where holders' cost basis clusters), 12-month volume profile, anchored VWAPs, clustered support/resistance and a **break level** with a confirmed-break rule, bottoming and topping patterns (`reversals`, `tops`), `stretch`, the entry `setup` and sell-side `exit_setup` signals, `options_timing`, `swing` plans, the SPY `gate` and buy `spacing` (see **Technical-analysis flow**) — all computed in pandas/numpy from daily OHLCV (no ta-lib). It also renders an annotated K-line chart (`chart_<TICKER>.png`, matplotlib) that the researcher opens to cross-check the computed labels visually and embeds in the ticker report. The technical setup feeds every **Market verdict** alongside valuation (valuation says whether the price is worth paying; the setup says whether now is the time — and in a falling market a Buy needs a confirmed bottoming pattern at a level), and every ticker gets **key levels** — add zone, reclaim, break, overhead — in its report, the final report, and the verdict table. Levels are dated report output, recomputed each run — never tracked as events. Price data can't show who is selling; the chip model approximates holder cost from volume and float. `python3 scripts/technical_structure.py <TICKER> --chart <png>` runs the same read standalone. Free, no auth. Researchers call this script at the start of Phase 3 in ticker sub-mode; do not call Yahoo Finance ad hoc when this script is available.
- **Nasdaq option chains** (`https://api.nasdaq.com/api/quote/<SYM>/option-chain`, free, no key, unofficial) — fallback chain source for `/options` / `/options-watch` via `scripts/option_chains.py`, used only when Yahoo's chain comes back empty (Yahoo's crumb request is rate-limited from many cloud networks). US-listed stocks/ETFs; dotted share classes (BRK.B) return nothing.
- **SnapTrade** (`https://api.snaptrade.com/api/v1`, Personal API key — free tier) — used only by `scripts/fetch_snaptrade.py` for `/sync-portfolio`: accounts, balances, positions, open option contracts (`/accounts/{id}/options` — a separate endpoint from `/positions`, which returns equities only), recent activities from the user's connected brokerage (Fidelity — read-only, no trade placement), merged into the append-only trade ledger `tracking/ledger.json` (full history back to the account's first SnapTrade transaction; holdings older than that get synthesized opening lots — see `tracking/README.md`). Auth is `SNAPTRADE_CLIENT_ID` + `SNAPTRADE_CONSUMER_KEY` in `.env`: every request carries `clientId` + `timestamp` query params and a `Signature` header (base64 HMAC-SHA256 of `{content, path, query}` signed with the consumerKey); no userId/userSecret — a Personal key resolves the user directly, and Register User is never called. The consumerKey has full read access to the connected brokerage: never print or commit it. Unset credentials degrade `/sync-portfolio` to review-only over the committed snapshot. Fidelity's SPAXX/cash line can lag real cash, so the snapshot's `cash` is derived (total − non-cash positions − options; collateral-reserved and free portions split out) and cross-checked against `buying_power` + short-put collateral — see `tracking/README.md`.
- The research pipeline uses no paid data APIs (web search, WebFetch, EDGAR, yfinance are all free). If a free path doesn't exist for a question, say so in the report. The only keyed sources anywhere in Prism are scout's optional X feed (`X_BEARER_TOKEN`) and `/sync-portfolio`'s SnapTrade credentials — both degrade gracefully when unset.

## Dates

Today's anchor for relative date phrases is whatever the system reports. Always write absolute dates in saved files.

## Historical artifacts

The `memos/` directory contains output from the prior version of Prism (closed-loop investment-thesis pipeline). Kept for reference; new runs go to `reports/`.
