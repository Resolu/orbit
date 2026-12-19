"""Static guard: the Host never evaluates or injects plugin content (15-11).

WEB-010 / DEC-T10: the only execution container of a plugin web view is the
sandboxed iframe. The Host may not `eval`, build a function, dynamically import
plugin-provided code, or write plugin content as HTML. This is a source scan,
not a runtime proof; the runtime isolation is proven by the Playwright E2E.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOST_SOURCE = REPO_ROOT / "ui" / "src"

FORBIDDEN = (
    "innerHTML",
    "outerHTML =",
    "document.write",
    "eval(",
    "new Function(",
    "insertAdjacentHTML",
)

#: The only dynamic import of the Host is the developer component gallery,
#: a trusted local module loaded on demand (never plugin content).
ALLOWED_DYNAMIC_IMPORT = re.compile(r"import\('@/dev/ComponentGallery\.vue'\)")


def _sources() -> list[Path]:
    return sorted(path for pattern in ("*.ts", "*.vue") for path in HOST_SOURCE.rglob(pattern))


def test_the_host_sources_exist() -> None:
    assert _sources(), "the Host source tree must be found"


def test_no_eval_function_constructor_or_html_injection() -> None:
    offenders: list[str] = []
    for path in _sources():
        text = path.read_text(encoding="utf-8")
        for pattern in FORBIDDEN:
            if pattern in text:
                offenders.append(f"{path.relative_to(REPO_ROOT)}: {pattern}")
    assert offenders == []


def test_dynamic_imports_are_local_and_static() -> None:
    offenders: list[str] = []
    for path in _sources():
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"\bimport\s*\(", text):
            line = text[match.start() : text.find("\n", match.start())]
            if ALLOWED_DYNAMIC_IMPORT.search(line):
                continue
            offenders.append(f"{path.relative_to(REPO_ROOT)}: {line.strip()}")
    assert offenders == []
