# tests/test_editor.py
"""Phase 4.0b — raw editor fixes (backend + static contract checks)."""

from pathlib import Path

from tests.helpers import add_admin, add_page, login, login_as

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "static" / "raw"


def _admin(client, db):
    add_admin(db, "admin1")
    login(client, "admin1")


def test_editor_page_served_for_each_page_type(client, db_session):
    _admin(client, db_session)
    for slug, ptype in (("e-html", "html"), ("e-css", "css"), ("e-js", "js")):
        add_page(db_session, slug, type=ptype, html="x", labels=[])
        r = client.get(f"/anita/editor/{slug}")
        assert r.status_code == 200, ptype
        assert "Anita Editor" in r.text


def test_editor_shell_has_no_slug_template_substitution(client, db_session):
    """The old {{slug}} regex substitution was removed from editor_route."""
    _admin(client, db_session)
    add_page(db_session, "sub-test", type="html", html="<p>x</p>", labels=[])
    r = client.get("/anita/editor/sub-test")
    assert r.status_code == 200
    assert "{{" not in r.text
    src = (REPO / "routes" / "editor_route.py").read_text(encoding="utf-8")
    assert "re.compile" not in src and "pattern.sub" not in src


def test_legacy_editor_paths_redirect_to_anita(client, db_session):
    _admin(client, db_session)
    add_page(db_session, "legacy-page", type="html", html="<p>x</p>", labels=[])
    for old in ("/editor/legacy-page", "/editor/raw/legacy-page"):
        r = client.get(old, follow_redirects=False)
        assert r.status_code == 301, old
        assert r.headers["location"] == "/anita/editor/legacy-page", old


def test_editor_toolbar_and_navigation():
    html = (RAW / "index.html").read_text(encoding="utf-8")
    assert 'href="/anita/page"' in html          # back link to Pages
    assert "copyPrompt" not in html              # legacy Aina prompt button removed
    assert "pageTitle" in html and "publicUrl" in html and "pageType" in html
    assert "/static/vendor/ace/ace.js" in html


def test_editor_manager_draft_fallback_and_deploy_semantics():
    js = (RAW / "editorManager.js").read_text(encoding="utf-8")
    # draft -> deployed body -> starter template precedence (never template over a deployed page)
    assert "hasDraft" in js and "hasBody" in js
    # deploy clears the draft so the body is the source of truth
    assert "delete custom.raw_builder" in js
    # proper notification helper usage (the old add({type,message}) bug is gone)
    assert "notifications.add(" not in js
    assert "notifications.error(" in js and "notifications.success(" in js
    # dirty tracking + Ctrl/Cmd+S
    assert "Unsaved changes" in js
    assert "ctrlKey" in js
    # single fetch (no separate fetchAndRender pass)
    assert "fetchAndRender" not in js


def test_editor_js_is_syntax_ok():
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        return  # node is optional in CI
    tmp = REPO / ".pytest_cache" / "editor_check.mjs"
    tmp.parent.mkdir(exist_ok=True)
    shutil.copyfile(RAW / "editorManager.js", tmp)
    try:
        out = subprocess.run([node, "--check", str(tmp)], capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
    finally:
        tmp.unlink(missing_ok=True)
