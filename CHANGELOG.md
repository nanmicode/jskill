# Changelog

All notable changes to jskill are documented in this file.

## 0.2.1 — 2026-11-28

### Added
- `jskill track` / `jskill track --all` to create update-check baselines in the registry
- Clearer check states: `UNTRACKED`, `LOCAL_ONLY` (no more blanket `UNKNOWN`)

### Fixed
- `jskill check` is strictly read-only (no registry writes)
- Git `jskill add` records `commit` / `tracked` / checksums more reliably
- `jskill update` requires a tracked skill and prompts to run `track` first
- Registry merge preserves git provenance so frontmatter cannot wipe it

### Docs / packaging
- README oriented for first-time open-source users (marketplace boundary, short Quick Start)
- CONTRIBUTING.md, GitHub Actions CI, issue templates

## 0.2.0 — 2026-11-28

### Added
- Registry V2 fields (repository, commit, checksums, timestamps, targets)
- `jskill check` remote update detection
- `jskill update` with dry-run, confirmation, and rollback-safe swap
- Multi-agent copy deploy: cursor / claude / agents / codex
- Deploy manifest (`deploy_manifest.json`)
- `jskill backup` / `jskill restore` (tar.gz, path-traversal protected)
- `jskill collection` create / add / remove / info / install
- Richer `status` overview and `--json` on major commands

### Security
- Codex `~/.codex/skills/.system` remains a hard deny zone
- Symlink deploy targets are refused on `--apply`
- Skill scripts are never auto-executed

## 0.1.1 — 2026-11-28

### Added
- `jskill add ... --skill NAME` to select one skill from a multi-skill repo/path

### Fixed
- Multi-skill repos are not copied wholesale into the library
- Missing `SKILL.md` / unknown skill / overwrite protection for `--skill`

## 0.1.0 — 2026-11-28

### Added
- Initial CLI: `status`, `list`, `info`, `audit`, `add`, `remove`, `enable`, `disable`, `deploy`
- Main library at `~/.cursor/skills` with registry at `~/.ai/jskill/registry.json`
- Safety guards for Codex `.system`, backups, path escape, and confirmations
- Pytest suite with temporary HOME fixtures
