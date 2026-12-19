# axe-core (test asset)

`axe.min.js` is the unmodified axe-core 4.14.1 accessibility engine, used only
by the Playwright E2E tests (`tests/e2e/test_plugin_web_ui.py`) to scan the Host
page and the sandboxed plugin iframe.

- Source: <https://www.npmjs.com/package/axe-core> (tarball `axe-core-4.14.1.tgz`)
- License: Mozilla Public License 2.0 (see `LICENSE`)
- It is a test asset only: neither the UI bundle nor the `ui-lab` plugin
  references it, and it is never served by the Core.

It is vendored instead of added as a dependency so the E2E suite stays
reproducible offline and does not touch the UI package graph.
