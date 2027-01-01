# Working on Circadia

- Write code in the style of its neighbors. After editing, run
  `uv run --locked smelt check --changed` and fix the findings.
  `uv run --locked smelt explain <rule>` describes a rule.
- Before finishing, run these checks for the whole repository:

  ```sh
  uv run --locked smelt style sync --check --active
  uv run --locked ruff check --no-fix --no-fix-only
  uv run --locked ruff format --check
  uv run --locked smelt check
  ```

- Never edit `.smelt/style.yml`. Project choices belong in `smelt.yml`.
- Run the relevant tests and the development checks in [CONTRIBUTING.md](CONTRIBUTING.md).
