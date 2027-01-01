# tests/test_assets.py
"""Static asset integrity: the Studio shells must be 100% self-hosted."""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "static"
SHELLS = ["anita/index.html", "auth/index.html", "raw/index.html"]

SRC_HREF_RE = re.compile(r'(?:src|href)=["\']([^"\']+)["\']')
IMPORT_RE = re.compile(r"""from\s+["']([^"']+)["']""")
ABSOLUTE_URL_RE = re.compile(r"""(?:src|href)=["']https?://""")


def _strip_suffix(ref: str) -> str:
    return ref.split("#")[0].split("?")[0]


def test_studio_shells_only_reference_existing_local_files():
    for shell in SHELLS:
        html = (STATIC / shell).read_text(encoding="utf-8")
        refs = [r for r in SRC_HREF_RE.findall(html) if r.startswith("/static/")]
        assert refs, f"{shell} references no static assets?"
        for ref in refs:
            rel = _strip_suffix(ref)[len("/static/"):]
            assert (STATIC / rel).is_file(), f"{shell}: missing asset {ref}"


def test_no_external_asset_urls_in_studio_html():
    for folder in ("anita", "auth", "raw"):
        for path in (STATIC / folder).rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            assert not ABSOLUTE_URL_RE.search(text), f"external src/href in {path.relative_to(REPO)}"


def test_js_module_imports_resolve_locally():
    for folder in ("anita", "auth", "raw"):
        for path in (STATIC / folder).rglob("*.js"):
            text = path.read_text(encoding="utf-8")
            for spec in IMPORT_RE.findall(text):
                if spec.startswith("http://") or spec.startswith("https://"):
                    raise AssertionError(f"external import {spec!r} in {path.relative_to(REPO)}")
                if spec.startswith("/static/"):
                    target = STATIC / _strip_suffix(spec)[len("/static/"):]
                elif spec.startswith("/"):
                    raise AssertionError(f"unexpected absolute import {spec!r} in {path.relative_to(REPO)}")
                elif spec.startswith("."):
                    target = (path.parent / spec).resolve()
                else:
                    continue  # bare specifier (not used in this codebase)
                assert target.is_file(), f"unresolved import {spec!r} in {path.relative_to(REPO)}"


def test_hikarin_is_gone():
    assert not (STATIC / "hikarin").exists()
    for pattern in ("*.html", "*.js"):
        for path in STATIC.rglob(pattern):
            if "vendor" in path.parts:
                continue
            assert "hikarin" not in path.read_text(encoding="utf-8").lower(), f"hikarin reference left in {path}"


def test_vendored_libraries_present():
    expected = [
        "vendor/anita.css",
        "vendor/fonts.css",
        "vendor/tailwind/tailwind.js",
        "vendor/alpine.esm.js",
        "vendor/alpine-sort.esm.js",
        "vendor/htmx.min.js",
        "vendor/ace/ace.js",
        "vendor/fontawesome/css/all.min.css",
        "vendor/fontawesome/webfonts/fa-solid-900.woff2",
        "vendor/fonts/nunito/nunito-latin-var.woff2",
        "js/notifications.js",
    ]
    for rel in expected:
        assert (STATIC / rel).is_file(), f"missing vendored asset static/{rel}"
    assert (STATIC / "vendor/tailwind/tailwind.js").stat().st_size > 100_000


def test_studio_uses_compiled_css_not_play_script():
    html = (STATIC / "anita/index.html").read_text(encoding="utf-8")
    assert "/static/anita/anita.css" in html
    assert "tailwind.js" not in html


def test_raw_editor_is_fully_local():
    html = (STATIC / "raw/index.html").read_text(encoding="utf-8")
    main_js = (STATIC / "raw/main.js").read_text(encoding="utf-8")
    assert "/static/vendor/ace/ace.js" in html
    assert "esm.sh" not in html and "esm.sh" not in main_js
    assert "jsdelivr" not in main_js and "unpkg" not in main_js
    assert "/static/vendor/ace/" in main_js
    # Ace slim build loads ext-searchbox lazily for Ctrl-F / Ctrl-H — vendor it locally.
    assert (STATIC / "vendor/ace/ext-searchbox.js").is_file()
    assert "setUseWrapMode(true)" in main_js
    # Preview renders on demand (Render button / Ctrl+Enter), not on every keystroke.
    manager_js = (STATIC / "raw/editorManager.js").read_text(encoding="utf-8")
    assert "@click=\"renderPreview\"" in html
    assert "renderPreview()" in manager_js
    assert "_previewTimer" not in manager_js
