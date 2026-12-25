# Working on Circadia

- Write code in the style of its neighbors. After editing, run
  `uv run --locked smelt check --changed` and fix the findings.
  `uv run --locked smelt explain <rule>` describes a rule.
- Before finishing, run `uv run --locked smelt verify`. It checks Ruff, the
  formatting and Smelt for the whole repository.
- Never edit `.smelt/base.yml` or `.smelt/ruff.toml`. Deviations belong in
  `smelt.yml` and `pyproject.toml`.
- Run the relevant tests and the development checks in [CONTRIBUTING.md](CONTRIBUTING.md).
