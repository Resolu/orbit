# Orbit Examples

This directory contains reference plugin examples and manifest fixtures.

## `hello-world/`

Minimal reference plugin validating the Orbit SDK contract (`orbit.sdk` only,
ARCH-002):

- `orbit.plugin.yaml` — manifest declaring one navigation view (`main`, icon `bot`,
  route `/plugins/hello-world/main`) and a schema-validated `config` block.
- `plugin.py` & `orbit_plugin/` — `HelloWorldPlugin` implementing `on_initialize`,
  `on_start`, `on_pause`, `on_resume`, and `on_stop`.
- `schemas/config.schema.json` — JSON Schema Draft 2020-12 for plugin config.
- `assets/` — static icon and English i18n catalogue (`assets/i18n/en.json`).

## Running Orbit against `examples/`

Point `ORBIT_PLUGINS_DIR` to `examples/` without modifying `config/orbit.toml`:

```bash
ORBIT_PLUGINS_DIR=./examples ./.venv/bin/orbit run
```

Only valid plugin folders (such as `hello-world/`) are activated; `manifests/`
holds standalone manifest fixtures used by the test suite.
