# Working on Circadia

- Before editing Python, run `uv run --locked smelt context <path> --guide` to
  see the rules for the file.
- After editing, run `uv run --locked smelt check --changed --fail-on warning --format concise`.
  Use `uv run --locked smelt explain <rule>` to investigate findings.
- When changing `smelt.yml`, run the full `uv run --locked smelt check --fail-on warning`.
- Run the relevant tests and the development checks in [CONTRIBUTING.md](CONTRIBUTING.md).
