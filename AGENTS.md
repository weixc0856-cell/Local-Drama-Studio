# AGENTS.md — Local-Drama-Studio

Shared instructions for Codex and Antigravity. Full project spec: `CLAUDE.md`.
Token-economy port plan and execution boundaries: `docs/TOKEN_ECONOMY_PORT.md` (ADR-032).

## Path invariants
- Never write drive letters or usernames into git-tracked files. Resolve paths via
  `config/local-paths.yaml` / `drama_studio.paths`; content output lives strictly
  outside the checkout under `$DRAMA_OUTPUT_ROOT`.
- Media binaries and generated outputs never enter git.
- Reserve `deliver/` for final deliverables. Store intermediate renders in `build/`
  and test batches, casting, review boards and working notes in `experiments/`.
- Deliveries use `deliver/<images|videos|audio|svg>/YYYYMMDD-topic/`. Keep review
  images, exact prompts, workflow files and notes together in `experiments/YYYYMMDD-topic/`.
  Treat `build/` as disposable after durable results have been checked.
- For image tests use `produce.py image --draft --async --draft-run series/run`.
  Reuse the run ID for related images. Keep each run's review board, prompt references
  and findings in the dated experiment directory. Use
  `scripts/generate_editorial_series.py --draft` when assembling an issue for review.

## Token economy (measured: one 15h session burned ~12.3M billable-input equiv)
Deliverables live on disk; context is only working memory. Keep it small:
1. **One phase per session.** Persist results (run report / findings doc / scores.csv),
   then `/compact` or start fresh from a short summary. Never drag >150K tokens of
   history into a new phase. Codex auto-compact backstop: 180K (`~/.codex/config.toml`).
2. **Board-first image review.** Judge style/purity from the run's `boards/` contact
   sheets. Open a single full-res image only to resolve a specific doubt — crop the
   region to a file with `crop` in its name first. Every image read stays in context
   and is re-billed on every later call.
3. **Bounded reads over shell peeking.** Prefer dedicated file read/search tools to
   `cat`/`sed`/`head` pipelines.
4. **No foreground waits on long jobs.** All clients (Claude/Codex/Antigravity): pass
   `--async` to `produce.py image` or `produce.py video` for non-blocking submit-and-return.
   Guard 1 is FULLY ACTIVE across Claude and Codex (blocking foreground runs without `--async`).
   Antigravity rules enforce `--async` on generation commands. Check status via
   `python src/produce.py task status <id>` and logs via `python src/produce.py task log <id>`.
5. **Audit spend from the billing DB** (authoritative; covers all three clients):
   `python scripts/token_audit.py --app claude|codex|agy --days 7`.
   Compare per-phase equivalents before/after a change; never claim savings without
   a baseline.

## Enforcement status
- Claude: `.claude/settings.json` PreToolUse guard, all three guards (guard 1 accepts `--async` or `run_in_background`).
- Codex: `.codex/hooks.json` → `scripts/hooks/codex_token_guard.py`, all three guards active (guard 1 enforces `--async`).
  Hooks must be trusted via `/hooks` after changes to `.codex/hooks.json`, or they silently fail open.
- Antigravity: no script hooks; rules enforce `--async` submit-and-return and board-first review (port doc §3 & §5).
