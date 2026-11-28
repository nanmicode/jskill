# Contributing to jskill

Thanks for helping improve jskill. Keep changes focused: this project is a **local CLI** for managing AI Agent Skills — not a marketplace or cloud service.

## Setup

```bash
git clone https://github.com/nanmicode/jskill.git
cd jskill
python3 -m pip install --user -e ".[dev]"
jskill --version
```

Requires Python **3.9+** and `git` on `PATH`.

## Tests

```bash
python3 -m pytest -q
```

Rules:

- Use `tmp_path` / the `fake_home` fixtures in `tests/conftest.py`
- Do **not** depend on a developer’s real `~/.cursor/skills` or other Skill libraries
- Do **not** touch `~/.codex/skills/.system`
- Do **not** hit the real network in unit tests — mock `git` / clone helpers

## Pull requests

1. One concern per PR when possible  
2. Add or update tests for behavior changes  
3. Keep README / CHANGELOG accurate if user-facing behavior changes  
4. No secrets, absolute personal paths, or real registry/manifest fixtures in the repo  

## Scope

In scope: install, audit, track/check/update, deploy, backup/restore, collections, safety guards, docs, packaging, tests.

Out of scope unless discussed first: marketplace features, cloud sync, auto-executing Skill scripts, writing under Codex `.system`.

## License

By contributing, you agree your contributions are licensed under the MIT License (see [LICENSE](LICENSE)).
