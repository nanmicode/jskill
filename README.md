# jskill

**jskill** is a local CLI for managing your personal AI Coding Agent Skills.

It is **not** a marketplace. It does not replace Skill discovery tools such as [skills.sh](https://skills.sh) / `npx skills`. Those tools help you find Skills; jskill helps you **own, audit, update, back up, and deploy** the Skills you keep.

## Why jskill?

AI Skills often end up copied into several agent folders (`Cursor`, `Claude`, `Agents`, `Codex`) with little visibility into:

- what you actually installed
- whether a Skill is safe / complete
- whether upstream Git changed
- which agent has which copy

jskill keeps one **main library**, a small **registry**, and explicit **copy-deploy** to agents.

```
discover / fetch (skills.sh, GitHub, …)
              ↓
         jskill add
              ↓
     main Skill library
              ↓
   audit → track → check → update
              ↓
            deploy
              ↓
  Cursor / Claude / Agents / Codex
              ↓
       backup / restore
```

## Supported agents

| Agent | Default skills path | Notes |
|-------|---------------------|--------|
| Cursor | `~/.cursor/skills` | Default **main library** in v0.2.x |
| Claude | `~/.claude/skills` | Copy-deploy target (must be a real directory, not a symlink) |
| Agents | `~/.agents/skills` | Copy-deploy target |
| Codex | `~/.codex/skills` | User skills only — **never** touches `~/.codex/skills/.system` |

Paths are resolved under the current user's home directory. There is no machine-specific hardcoding.

## Requirements

- Python **3.9+**
- `git` on `PATH` (for Git add / check / track / update)

## Install

From a clone of this repository:

```bash
python3 -m pip install --user -e .
# ensure your user script directory is on PATH, e.g.:
# export PATH="$HOME/Library/Python/3.9/bin:$PATH"   # macOS example
jskill --version
```

Or from a built wheel (after `python3 -m build`):

```bash
python3 -m pip install dist/jskill-0.2.1-*.whl
```

## Quick start

```bash
# Install one skill from a multi-skill Git repo
jskill add https://github.com/designed-by-ai/skills --skill design-mobile-apps --yes

# Safety report (read-only for Skill files; may refresh registry metadata)
jskill audit

# Create an update-check baseline (writes registry only)
jskill track design-mobile-apps --yes

# See if upstream HEAD moved (read-only)
jskill check design-mobile-apps

# Inspect registry + disk metadata
jskill info design-mobile-apps
```

## Core concepts

| Concept | Location | Purpose |
|---------|----------|---------|
| Main library | `~/.cursor/skills` | Canonical Skill directories you manage |
| Registry | `~/.ai/jskill/registry.json` | Provenance, checksums, tracked commits |
| Deploy manifest | `~/.ai/jskill/deploy_manifest.json` | What was copied to which agent |
| Collections | `~/.ai/jskill/collections.json` | Named lists of skill names |

Optional overrides: `~/.ai/jskill/config.json` (`skill_root`, `registry_path`).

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

Destructive operations use confirmation and/or dry-run by default. Prefer `--dry-run` before `--apply`.

### add

```bash
jskill add ./my-skill --yes
jskill add https://github.com/org/skills-repo --skill my-skill
```

With `--skill`, only that subdirectory (must contain `SKILL.md`) is copied — not the whole repo.

### audit

Reports `CRITICAL` / `WARNING` / `INFO` (missing frontmatter, scripts, symlinks, etc.). **Never auto-fixes. Never executes Skill scripts.**

### track / check / update

- **`check`** — read-only. States: `UP_TO_DATE`, `UPDATE_AVAILABLE`, `LOCAL_CHANGED`, `UNTRACKED`, `LOCAL_ONLY`, `SOURCE_UNAVAILABLE`.
- **`track`** — writes a registry baseline (`commit` + checksums). Does not modify Skill files.
- **`update`** — requires a tracked skill. Default dry-run; fetch failures keep the current copy.

### deploy

Copy-deploys enabled skills from the main library. Actions include `CREATE`, `UNCHANGED`, `UPDATED`, `CONFLICT`, `SOURCE`, `BLOCKED`, `SKIP`.

If Claude/Agents paths are symlinks to the main library, `--apply` is refused for those targets (topology protection).

### backup / restore

```bash
jskill backup --output ./jskill-backup.tar.gz --yes
jskill restore ./jskill-backup.tar.gz            # dry-run
jskill restore ./jskill-backup.tar.gz --apply --yes
```

Archives include skills + registry + deploy manifest + collections. Restore rejects path traversal and Codex `.system` paths.

### collection

Named lists of skill names (no content duplication):

```bash
jskill collection create ios-dev
jskill collection add ios-dev design-mobile-apps
jskill collection install ios-dev --target codex   # dry-run by default
```

## Safety principles

- Never modify `~/.codex/skills/.system/**`
- Never auto-execute Skill `.sh` / scripts
- Path guards on writes; destructive ops need confirmation / `--yes`
- Historical `skills.backup` trees are not written by jskill
- Deploy uses **file copy**, not symlink deploy

## Current limitations

- Default main library is `~/.cursor/skills` (no automatic migration of other layouts)
- Symlink agent skill dirs block copy-deploy until converted to real directories
- `check` / `update` need a git repository + tracked commit (`add` from git or `track`)
- Not a marketplace, search engine, or skills.sh replacement
- macOS / Linux focused; Windows is untested

## Development

```bash
python3 -m pip install --user -e ".[dev]"
python3 -m pytest -q
python3 -m build    # optional; requires the `build` package
```

Tests use temporary `$HOME` fixtures only. They must not touch a developer’s real Skill libraries or Codex `.system`.

## License

MIT — see [LICENSE](LICENSE).

## Version

**0.2.1** — see [CHANGELOG.md](CHANGELOG.md).
