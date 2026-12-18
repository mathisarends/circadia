# Equipment

For offline work use a private saved discovery JSON file with `--inventory FILE`
on hardware commands. The sample below works without credentials.

```sh
uv run --locked circadia init --inventory examples/inventory.json --json
uv run --locked circadia init --inventory examples/inventory.json --output local/demo/home.yaml
uv run --locked circadia --config local/demo/home.yaml doctor --inventory examples/inventory.json --json
```

For a live home read `uv run --locked --env-file .env circadia discover --hue --json`.
Hue supplies lamp membership. Review sensor names and detected roles. An occupancy
property can come from a radar sensor. Confirm its intended role if unclear.
If no room is usable, supply known pairings to init with repeatable
`--assign "Aqara FP1=wohnzimmer"`. Preview first, then use `--output` once.

For an existing home use these subcommands after the config path.
Replace the examples with actual inventory names and YAML room keys.

```sh
doctor --json
assign "Aqara FP1" wohnzimmer --dry-run --json
move "Wohnzimmer/Sofa" flur --dry-run --json
ignore "Keller Sensor" --dry-run --json
sync --json
```

Remove `--dry-run` to save a requested operation. Assign also restores an ignored
sensor. Move preserves sensor settings. Ignore detaches the sensor and excludes
it from future proposals. Review hints about rooms losing their last detector.
For Hue changes, review sync proposals and accept specific keys with
`sync --accept KEY --json`. A removal may discard room settings.
