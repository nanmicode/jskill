# jskill

**The local package manager for AI Agent Skills.**

Install, audit, track, update, backup, and deploy Skills across AI coding agents.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-green.svg)](https://www.python.org/)
[![Version](https://img.shields.io/badge/version-0.2.1-informational.svg)](CHANGELOG.md)

```text
find → install → audit → track → check → update → deploy
```

**Local-first.** One library on your machine, Git provenance when you install from Git, safety audit, update tracking, multi-agent copy-deploy, backup/restore — and hard protection for Codex `~/.codex/skills/.system`.

jskill is **not** a marketplace. Discover Skills with [skills.sh](https://skills.sh), GitHub, or your own repos; use jskill to **own and operate** the ones you keep.

---

## Why jskill?

AI Skills often end up copied into several agent folders with little visibility:

- What did I actually install?
- Is this Skill complete / suspicious?
- Did upstream Git change?
- Which agent has which copy?
- Can I roll back if something breaks?

jskill answers those questions with a small, explicit toolkit:

| Pillar | What you get |
|--------|----------------|
| **Local-first** | Main library under your `$HOME` — no account, no cloud sync required |
| **Git provenance** | Repository + commit recorded on Git installs |
| **Audit** | Report-only safety scan (never auto-fixes, never runs scripts) |
| **Update tracking** | `track` → `check` → `update` with dry-run by default |
| **Multi-agent deploy** | Copy from one library to Cursor / Claude / Agents / Codex |
| **Backup / restore** | Snapshot skills + registry + manifests |
| **Codex `.system` protection** | Hard deny — jskill never writes there |

---

## Install

**Requirements:** Python **3.9+**, and `git` on `PATH` (for Git add / check / track / update).

```bash
git clone https://github.com/nanmicode/jskill.git
cd jskill
python3 -m pip install --user -e .
jskill --version
```

If `jskill` is not found, add your user scripts directory to `PATH` (macOS example):

```bash
export PATH="$HOME/Library/Python/3.9/bin:$PATH"
```

---

## Quick start

Minimal path from zero to a deployed Skill:

```bash
# 1) Install one skill from a multi-skill Git repo
jskill add https://github.com/designed-by-ai/skills \
  --skill design-mobile-apps --yes

# 2) Safety report (report only — never auto-fixes)
jskill audit

# 3) Record an update baseline (registry only)
jskill track design-mobile-apps --yes

# 4) See if upstream HEAD moved (read-only)
jskill check design-mobile-apps

# 5) Preview copy-deploy to Codex (add --apply --yes to write)
jskill deploy design-mobile-apps --target codex
```

That is enough to understand the product loop. Everything else is optional depth.

---

## Workflow

```text
  find a Skill          (GitHub / skills.sh / local folder)
        │
        ▼
   jskill add           → main library (~/.cursor/skills)
        │
        ▼
   jskill audit         → safety / completeness report
        │
        ▼
   jskill track         → registry baseline (commit + checksums)
        │
        ▼
   jskill check         → UP_TO_DATE / UPDATE_AVAILABLE / …
        │
        ▼
   jskill update        → dry-run first, then --apply
        │
        ▼
   jskill deploy        → Cursor / Claude / Agents / Codex
        │
        ▼
  backup / restore      → tar.gz snapshot of library + metadata
```

**Rule of thumb:** commands that can change Skill files default to **dry-run**. Preview, then `--apply --yes`.

---

## Core features

### add — install into your library

```bash
jskill add ./my-skill --yes
jskill add https://github.com/org/skills-repo --skill my-skill --yes
```

`--skill` selects one subdirectory (must contain `SKILL.md`) from a multi-skill repo — not the whole tree.

### audit — safety without mutation

Reports `CRITICAL` / `WARNING` / `INFO`.  
**Never auto-fixes. Never executes Skill scripts.**

### track / check / update — Git-aware lifecycle

| Command | Writes? | Purpose |
|---------|---------|---------|
| `track` | Registry only | Create / refresh update baseline |
| `check` | No (read-only) | Compare baseline to remote HEAD |
| `update` | Skills on `--apply` | Fetch and replace from recorded Git source |

States you may see: `UP_TO_DATE`, `UPDATE_AVAILABLE`, `LOCAL_CHANGED`, `UNTRACKED`, `LOCAL_ONLY`, `SOURCE_UNAVAILABLE`.

- `UNTRACKED` → run `jskill track NAME` first  
- `LOCAL_ONLY` → no Git remote to check

### deploy — multi-agent copy

```bash
jskill deploy design-mobile-apps --target codex          # dry-run
jskill deploy design-mobile-apps --target codex --apply --yes
```

Copy-deploys **enabled** skills from the main library.  
Common actions: `CREATE`, `UNCHANGED`, `UPDATED`, `CONFLICT`, `SOURCE`, `BLOCKED`, `SKIP`.

Symlinked Claude/Agents skill dirs block `--apply` for those targets (topology protection).

### backup / restore

```bash
jskill backup --output ./jskill-backup.tar.gz --yes
jskill restore ./jskill-backup.tar.gz                 # preview
jskill restore ./jskill-backup.tar.gz --apply --yes
```

Archives include skills + registry + deploy manifest + collections.  
Restore rejects path traversal and Codex `.system` paths.

### collection — named groups

```bash
jskill collection create ios-dev
jskill collection add ios-dev design-mobile-apps
jskill collection install ios-dev --target codex      # dry-run by default
```

---

## Supported agents

| Agent | Default path | Role |
|-------|--------------|------|
| Cursor | `~/.cursor/skills` | Default **main library** (v0.2.x) |
| Claude | `~/.claude/skills` | Copy-deploy target (real directory, not a symlink) |
| Agents | `~/.agents/skills` | Copy-deploy target |
| Codex | `~/.codex/skills` | User skills only — **never** `.system` |

Paths resolve under the current user's `$HOME`. No machine-specific hardcoding.

---

## Safety principles

- **Never** modify `~/.codex/skills/.system/**`
- **Never** auto-execute Skill `.sh` / scripts
- Path guards on writes; destructive ops need confirmation / `--yes`
- Deploy uses **file copy**, not symlink deploy
- Historical `skills.backup` trees are not written by jskill

jskill is an operator for Skills you already trust enough to install — not a blind installer.

---

## Commands

```text
jskill status [--quick] [--json]
jskill list [--all] [--json]
jskill info NAME [--json]
jskill audit [--json] [--severity CRITICAL|WARNING|INFO]

jskill add PATH_OR_GIT_URL [--skill NAME] [--name NAME] [--yes]
jskill remove NAME [--yes]
jskill enable NAME
jskill disable NAME

jskill check [NAME] [--json]
jskill track NAME | --all [--yes] [--json]
jskill update NAME | --all [--dry-run|--apply] [--yes] [--force]

jskill deploy [cursor|claude|agents|codex]
jskill deploy NAME --target AGENT
jskill deploy --dry-run|--apply [--yes] [--force] [--json]

jskill backup [--output PATH] [--yes]
jskill restore FILE [--dry-run|--apply] [--yes] [--json]

jskill collection list|create|add|remove|info|install
```

Run `jskill COMMAND --help` for full flags.

---

## Architecture / paths

All state lives under **your** home directory:

| What | Default path | Role |
|------|--------------|------|
| Main Skill library | `~/.cursor/skills` | Canonical copies you manage |
| Registry | `~/.ai/jskill/registry.json` | Provenance, checksums, tracked commits |
| Deploy manifest | `~/.ai/jskill/deploy_manifest.json` | What was copied where |
| Collections | `~/.ai/jskill/collections.json` | Named lists of skill names |

Optional overrides: `~/.ai/jskill/config.json` (`skill_root`, `registry_path`).

---

## What jskill is (and is not)

| jskill **does** | jskill **does not** |
|-----------------|---------------------|
| Manage Skills you already chose | Replace Skill discovery (`skills.sh`, search, marketplaces) |
| Keep one main library + a small registry | Require a cloud account |
| Audit, track, update, backup, deploy | Auto-execute Skill scripts |
| Copy-deploy to multiple agents | Modify Codex `.system` |

---

## Limitations

- Main library defaults to `~/.cursor/skills` (no automatic migration of other layouts)
- Symlinked agent skill directories block copy-deploy until they are real directories
- `check` / `update` need Git provenance (`add` from Git, or `track`)
- Not a marketplace, search engine, or skills.sh replacement
- macOS / Linux focused; Windows is untested

---

## Development

```bash
python3 -m pip install --user -e ".[dev]"
python3 -m pytest -q
python3 -m build    # optional; requires the `build` package
```

Tests use temporary `$HOME` fixtures only. They must not touch a developer’s real Skill libraries or Codex `.system`.

See [CHANGELOG.md](CHANGELOG.md) for 0.1.0 → 0.2.1.

---

## License

MIT © 2026 Jeff | Indie Builder — see [LICENSE](LICENSE).
