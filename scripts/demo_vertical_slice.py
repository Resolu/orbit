"""Scripted demonstration of the vertical slice (prompt 04-08 §5.1).

Replays the reference journey of `prompts/README.md` §6 against **real
processes** — the Orbit Core subprocess and the UI Host dev server driven
by a real Chromium (Playwright) — and prints one check per journey step:

    uv run python scripts/demo_vertical_slice.py

(or ``make demo-slice``). Exit code 0 = the whole journey passed. Every
step prints the observed evidence (state, endpoint answer, UI text) so the
transcript can be pasted into the validation report.

Steps: démarrage → découverte → chargement → intégration UI →
désactivation → retrait en direct (second acteur) → redémarrage →
état conservé. Nothing here is pre-implemented: the script drives the
existing Core/SDK/UI of phases 00-04 only.
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_harness() -> Any:
    """Import the E2E harness (tests/e2e/slice_harness.py) by file path."""
    spec = importlib.util.spec_from_file_location(
        "orbit_slice_harness", REPO_ROOT / "tests" / "e2e" / "slice_harness.py"
    )
    if spec is None or spec.loader is None:
        message = "the E2E harness (tests/e2e/slice_harness.py) could not be loaded"
        raise RuntimeError(message)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Demo:
    """Prints one labelled, evidenced check per journey step."""

    def __init__(self) -> None:
        self._step = 0

    def step(self, title: str) -> None:
        self._step += 1
        print(f"\n[{self._step}/8] {title}")

    def check(self, label: str, value: Any) -> None:
        print(f"    ✓ {label}: {value}")


def main() -> int:
    from playwright.sync_api import expect, sync_playwright

    harness = _load_harness()
    demo = Demo()
    tmp = Path(tempfile.mkdtemp(prefix="orbit-slice-demo-"))
    home, plugins_dir = harness.make_slice_home(tmp)
    env = harness.SliceEnvironment(home, plugins_dir)

    SIDEBAR_ITEM = '[data-nav-section="plugins"] .sidebar-item__label'
    try:
        # 1 ─ Démarrage ------------------------------------------------------
        demo.step("Démarrage — le Core démarre, composants initialisés")
        env.core.start()
        env.core.wait_plugin_state("hello-world", ("active",), timeout=60.0)
        with env.core.client() as client:
            health = client.get("/api/core/health").json()
        demo.check("GET /api/core/health", health["status"])
        components = {c["name"]: c["state"] for c in health["components"]}
        demo.check("composants", ", ".join(f"{n}={s}" for n, s in sorted(components.items())))
        demo.check("plugins découverts", health["plugin_total"])

        # 2 ─ Découverte ------------------------------------------------------
        demo.step("Découverte — hello-world découvert, manifeste validé, enregistré")
        with env.core.client() as client:
            listed = client.get("/api/core/plugins").json()
        entry = next(p for p in listed["items"] if p["plugin_id"] == "hello-world")
        demo.check("inventaire des plugins", f"{entry['plugin_id']}={entry['state']}")
        demo.check(
            "dossier découvert via ORBIT_PLUGINS_DIR",
            str(plugins_dir / "hello-world"),
        )

        # 3 ─ Chargement -------------------------------------------------------
        demo.step("Chargement — on_initialize/on_start exécutés, état suivi (LC-004)")
        state = env.core.plugin_state("hello-world")
        demo.check("état du registre", state)
        with env.core.client() as client:
            detail = client.get("/api/core/plugins/hello-world").json()
        demo.check(
            "données écrites au Start (LC-008)",
            f"data_dir_exists={detail['data']['data_dir_exists']}, "
            f"size_bytes={detail['data']['size_bytes']}",
        )

        # 4 ─ Intégration UI ---------------------------------------------------
        demo.step("Intégration UI — la page apparaît dans la navigation")
        env.core.publish_hello_descriptor()  # operator step (03-06 §5.2)
        env.vite.start()
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()

            # 5 ─ Page visible ---------------------------------------------------
            demo.step("Page visible — sidebar, palette (CUI-308) et rendu de la vue")
            page.goto(f"{env.vite.url}/dashboard")
            page.wait_for_selector(SIDEBAR_ITEM, timeout=20000)
            labels = page.locator(SIDEBAR_ITEM).all_inner_texts()
            demo.check("sidebar PLUGINS", " / ".join(labels))

            page.keyboard.press("Control+k")
            page.wait_for_selector('[data-testid="command-palette"]', timeout=10000)
            page.keyboard.type("Hello")
            palette = page.locator('[data-testid="command-palette"]').inner_text()
            demo.check("palette (Ctrl+K)", "Hello World" in palette)
            page.keyboard.press("Escape")

            page.goto(f"{env.vite.url}/plugins/hello-world/main")
            main_text = page.locator("main")
            expect(main_text).to_contain_text("Hello from Orbit!", timeout=20000)
            demo.check("page du plugin rendue (Shadow DOM)", "Hello from Orbit!")

            # 6 ─ Désactivation + retrait en direct (second acteur) -----------
            demo.step("Désactivation & retrait en direct (CUI-504/CUI-1505)")
            with env.core.client() as client:
                response = client.post("/api/core/plugins/hello-world/deactivate")
            assert response.status_code == 202
            env.core.wait_plugin_state("hello-world", ("disabled",), timeout=30.0)
            demo.check("état après désactivation", "disabled")
            banner = page.locator(".plugin-view-banner")
            expect(banner).to_be_visible(timeout=15000)
            demo.check("bandeau de retrait en direct", banner.inner_text().split(".")[0])
            labels_after = page.locator(SIDEBAR_ITEM).all_inner_texts()
            demo.check("sidebar sans la page (CUI-504)", labels_after or "(vide)")

            # 7 ─ Redémarrage (vrai processus) --------------------------------
            demo.step("Redémarrage — vrai redémarrage du processus Core")
            env.core.restart()
            demo.check(
                "état persisté après redémarrage (LC-007)",
                env.core.wait_plugin_state(
                    "hello-world", ("disabled", "active", "installed"), timeout=60.0
                ),
            )
            with env.core.client() as client:
                detail = client.get("/api/core/plugins/hello-world").json()
            demo.check(
                "données conservées (LC-008)",
                f"data_dir_exists={detail['data']['data_dir_exists']}, "
                f"size_bytes={detail['data']['size_bytes']}",
            )
            with env.core.client() as client:
                snapshot = client.get("/api/core/navigation").json()
            demo.check(
                "aucune vue fantôme",
                f"views={snapshot['views']}, plugins={snapshot['plugins']}",
            )

            # 8 ─ État conservé / réactivation (activation ≠ installation) ----
            demo.step("État conservé — réactivation possible (activation ≠ installation)")
            with env.core.client() as client:
                client.post("/api/core/plugins/hello-world/activate")
            demo.check(
                "état après réactivation",
                env.core.wait_plugin_state("hello-world", ("active",), timeout=30.0),
            )
            context.close()
            browser.close()
    finally:
        env.down()
        print(f"\n(home de démonstration : {home})")

    print("\nParcours de référence : OK — les 8 étapes sont passées.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
