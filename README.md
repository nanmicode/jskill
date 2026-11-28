# jskill

**The local package manager for AI Agent Skills.**

Install, audit, track, update, backup, and deploy Skills across AI coding agents.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-green.svg)](https://www.python.org/)
[![CI](https://github.com/nanmicode/jskill/actions/workflows/ci.yml/badge.svg)](https://github.com/nanmicode/jskill/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-0.2.1-informational.svg)](CHANGELOG.md)

```text
find → install → audit → track → check → update → deploy
```

---

## Why jskill?

You found a Skill. You copied it into Cursor — then Claude — then Codex.  
A week later you cannot answer:

- What did I install?
- Did upstream change?
- Which agent still has the old copy?
- Can I audit or roll back safely?

**jskill** keeps one local library, records Git provenance, audits without executing scripts, tracks updates, and copy-deploys to other agents — with hard protection for Codex `.system`.

---

## jskill is not a marketplace

```text
skills.sh / GitHub / marketplaces
        ↓
   discover & choose Skills

      jskill
        ↓
   manage the Skills you chose
```

| Use this | For this |
|----------|----------|
| [skills.sh](https://skills.sh), GitHub, friends’ repos | Finding Skills |
| **jskill** | Installing, auditing, tracking, updating, backing up, deploying |

jskill is **not**:

- an AI Skill marketplace or search engine
- a malware / full security platform
- a cloud sync service

It is a **local operator** for Skills you already decided to keep.

---

## Install

Requires **Python 3.9+** and `git` on your `PATH`.

```bash
git clone https://github.com/nanmicode/jskill.git
cd jskill
python3 -m pip install --user -e .
jskill --version
```

If the `jskill` command is missing, add your user script dir to `PATH` (macOS example):

```bash
export PATH="$HOME/Library/Python/3.9/bin:$PATH"
```

---

## Quick start

Shortest path to a tracked Skill:

```bash
jskill add https://github.com/designed-by-ai/skills \
  --skill design-mobile-apps --yes

jskill audit

jskill track design-mobile-apps --yes

jskill check design-mobile-apps
```

Deploy a copy to another agent (dry-run first):

```bash
jskill deploy design-mobile-apps --target codex
jskill deploy design-mobile-apps --target codex --apply --yes
```

---

## What you can do

| Goal | Command |
|------|---------|
| Install from path or Git | `jskill add <path-or-url> [--skill NAME] --yes` |
| Safety / completeness report | `jskill audit` |
| Record update baseline | `jskill track NAME --yes` |
| See if upstream moved | `jskill check [NAME]` *(read-only)* |
| Apply an update | `jskill update NAME` → then `--apply --yes` |
| Copy to Cursor / Claude / Agents / Codex | `jskill deploy …` → then `--apply --yes` |
| Snapshot / restore | `jskill backup` / `jskill restore` |

Anything that can rewrite Skill files defaults to **dry-run**. Preview, then `--apply --yes`.

### check states

`UP_TO_DATE` · `UPDATE_AVAILABLE` · `LOCAL_CHANGED` · `UNTRACKED` · `LOCAL_ONLY` · `SOURCE_UNAVAILABLE`

- `UNTRACKED` → run `track` first  
- `LOCAL_ONLY` → no Git remote to check  

---

## Supported agents

| Agent | Path | Role |
|-------|------|------|
| Cursor | `~/.cursor/skills` | Default **main library** |
| Claude | `~/.claude/skills` | Deploy target (real dir, not symlink) |
| Agents | `~/.agents/skills` | Deploy target |
| Codex | `~/.codex/skills` | User skills only — **never** `.system` |

All paths are under your `$HOME`.

---

## Safety

- Never writes `~/.codex/skills/.system/**`
- Never auto-executes Skill scripts
- Path guards; destructive ops need confirmation / `--yes`
- Deploy = **file copy**, not symlink deploy
- Audit = **report only** (no auto-fix)

---

## Commands

```text
jskill status | list | info | audit
jskill add | remove | enable | disable
jskill track | check | update
jskill deploy | backup | restore
jskill collection …
```

Full flags: `jskill --help` / `jskill COMMAND --help`.

---

## Where files live

| What | Default |
|------|---------|
| Main library | `~/.cursor/skills` |
| Registry | `~/.ai/jskill/registry.json` |
| Deploy manifest | `~/.ai/jskill/deploy_manifest.json` |
| Collections | `~/.ai/jskill/collections.json` |

Optional overrides: `~/.ai/jskill/config.json`.

---

## Limitations

- Main library defaults to `~/.cursor/skills` (no layout migration)
- Symlinked agent skill dirs block deploy `--apply` until they are real directories
- `check` / `update` need Git provenance
- macOS / Linux focused; Windows untested

---

## Development & contributing

```bash
python3 -m pip install --user -e ".[dev]"
python3 -m pytest -q
```

Tests use temporary `$HOME` only — they must not touch your real Skill libraries or Codex `.system`.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

---

## License

MIT © 2026 Jeff | Indie Builder — [LICENSE](LICENSE).
