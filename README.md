# jskill

**A local package manager for AI Agent Skills.**

Install Skills into one library, audit them, track upstream updates, back them up, and copy-deploy to Cursor, Claude, Agents, and Codex — without a marketplace account and without touching Codex system skills.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-green.svg)](https://www.python.org/)
[![Version](https://img.shields.io/badge/version-0.2.1-informational.svg)](CHANGELOG.md)

---

## What jskill is (and is not)

| jskill **does** | jskill **does not** |
|-----------------|---------------------|
| Manage Skills you already chose | Replace Skill discovery (e.g. [skills.sh](https://skills.sh) / `npx skills`) |
| Keep one main library + a small registry | Run as a cloud marketplace |
| Audit, track, update, backup, deploy | Auto-execute Skill scripts |
| Copy-deploy to multiple agents | Modify `~/.codex/skills/.system` |

Typical flow:

```text
find a Skill (GitHub / skills.sh / local folder)
        ↓
   jskill add
        ↓
  main library  (~/.cursor/skills)
        ↓
 audit → track → check → update
        ↓
      deploy    → Cursor / Claude / Agents / Codex
        ↓
  backup / restore
```

---

## Install

**Requirements:** Python 3.9+, and `git` on your `PATH` (for Git-based add / check / update).

```bash
git clone https://github.com/nanmicode/jskill.git
cd jskill
python3 -m pip install --user -e .
jskill --version
```

If `jskill` is not found after install, add your user script directory to `PATH` (macOS example):

```bash
export PATH="$HOME/Library/Python/3.9/bin:$PATH"
```

---

## Quick start (5 minutes)

```bash
# 1) Add one skill from a multi-skill Git repo
jskill add https://github.com/designed-by-ai/skills \
  --skill design-mobile-apps --yes

# 2) Safety report (does not auto-fix)
jskill audit

# 3) Record an update baseline (registry only; skill files unchanged)
jskill track design-mobile-apps --yes

# 4) Check whether upstream moved (read-only)
jskill check design-mobile-apps

# 5) Inspect what jskill knows about it
jskill info design-mobile-apps
```

See everything at a glance:

```bash
jskill status
jskill list
```

---

## Everyday workflow

| Goal | Command | Notes |
|------|---------|--------|
| Install from path or Git | `jskill add <path-or-url> [--skill NAME] --yes` | `--skill` picks one folder from a multi-skill repo |
| Health / safety scan | `jskill audit` | Report only — never auto-fixes or runs scripts |
| Remember upstream version | `jskill track NAME --yes` | Writes registry baseline |
| See if updates exist | `jskill check [NAME]` | Read-only; never writes the registry |
| Apply an update | `jskill update NAME` then `--apply --yes` | Default is dry-run |
| Copy to other agents | `jskill deploy` then `--apply --yes` | Default is dry-run |
| Snapshot everything | `jskill backup --output ./jskill-backup.tar.gz --yes` | Skills + registry + manifests |
| Restore a snapshot | `jskill restore FILE` then `--apply --yes` | Default is dry-run |

**Rule of thumb:** anything that can change files defaults to **dry-run**. Preview first, then add `--apply --yes`.

---

## Where files live

All paths are under **your** home directory (`$HOME`). Nothing is hardcoded to a specific machine.

| What | Default path | Role |
|------|--------------|------|
| Main Skill library | `~/.cursor/skills` | Canonical copies you manage |
| Registry | `~/.ai/jskill/registry.json` | Provenance, checksums, tracked commits |
| Deploy manifest | `~/.ai/jskill/deploy_manifest.json` | What was copied where |
| Collections | `~/.ai/jskill/collections.json` | Named lists of skill names |

Optional overrides: `~/.ai/jskill/config.json` (`skill_root`, `registry_path`).

### Supported agents

| Agent | Skills path | Role in jskill |
|-------|-------------|----------------|
| Cursor | `~/.cursor/skills` | Default **main library** (v0.2.x) |
| Claude | `~/.claude/skills` | Copy-deploy target (must be a real directory, not a symlink) |
| Agents | `~/.agents/skills` | Copy-deploy target |
| Codex | `~/.codex/skills` | User skills only — **never** `~/.codex/skills/.system` |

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

### add

```bash
jskill add ./my-skill --yes
jskill add https://github.com/org/skills-repo --skill my-skill --yes
```

With `--skill`, only that subdirectory (must contain `SKILL.md`) is copied — not the whole repository.

### audit

Reports `CRITICAL` / `WARNING` / `INFO` (missing frontmatter, scripts, symlinks, and similar).  
**Never auto-fixes. Never executes Skill scripts.**

### track / check / update

| Command | Writes files? | Purpose |
|---------|---------------|---------|
| `check` | No (read-only) | Compare local baseline to remote HEAD |
| `track` | Registry only | Create / refresh update baseline |
| `update` | Skills on `--apply` | Fetch and replace from recorded Git source |

Check states you may see: `UP_TO_DATE`, `UPDATE_AVAILABLE`, `LOCAL_CHANGED`, `UNTRACKED`, `LOCAL_ONLY`, `SOURCE_UNAVAILABLE`.

If `check` says `UNTRACKED`, run `jskill track NAME` first.  
If it says `LOCAL_ONLY`, there is no Git remote to check.

### deploy

Copy-deploys **enabled** skills from the main library.  
Common actions: `CREATE`, `UNCHANGED`, `UPDATED`, `CONFLICT`, `SOURCE`, `BLOCKED`, `SKIP`.

If Claude/Agents skill dirs are **symlinks** into the main library, `--apply` is refused for those targets (topology protection). Convert them to real directories first if you need independent copies.

### backup / restore

```bash
jskill backup --output ./jskill-backup.tar.gz --yes
jskill restore ./jskill-backup.tar.gz                 # preview
jskill restore ./jskill-backup.tar.gz --apply --yes   # write
```

Archives include skills + registry + deploy manifest + collections.  
Restore rejects path traversal and any Codex `.system` paths.

### collection

Named groups of skill names (no duplicated content):

```bash
jskill collection create ios-dev
jskill collection add ios-dev design-mobile-apps
jskill collection install ios-dev --target codex   # dry-run by default
```

---

## Safety principles

- **Never** modify `~/.codex/skills/.system/**`
- **Never** auto-execute Skill `.sh` / scripts
- Path guards on writes; destructive ops need confirmation / `--yes`
- Deploy uses **file copy**, not symlink deploy
- Historical `skills.backup` trees are not written by jskill

---

## Current limitations

- Main library defaults to `~/.cursor/skills` (no automatic migration of other layouts)
- Symlinked agent skill directories block copy-deploy until they are real directories
- `check` / `update` need Git provenance (`jskill add` from Git, or `jskill track`)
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

---

## License

MIT © 2026 Jeff | Indie Builder — see [LICENSE](LICENSE).

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for 0.1.0 → 0.2.1.
