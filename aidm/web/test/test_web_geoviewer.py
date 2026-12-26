"""AIDM-DES-018.2.2 — GeoViewer web contract: page layout, assets, counter art, vendored Three.js, CSP.

Purpose: Prove the served page and files the GeoViewer depends on, without a browser: every existing control is
         still present, the viewer is visible by default beside the chat with a reserved empty panel, the security
         policy is unchanged (no inline code, no CDN), read-only counter art is served safely, the vendored Three.js
         is byte-identical to the recorded release, and the combat reply carries the validated scene.
Usage:   python -m pytest aidm/web/test/test_web_geoviewer.py -q
Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial tests.

JavaScript behaviour is covered by the offline Node tests (geoviewer_*.test.mjs) and the real-browser test
test_geoviewer_browser.py; pytest does not execute JavaScript.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import re

import pytest
from fastapi.testclient import TestClient

from aidm.combat.test.test_combat_session import make_app, start
from aidm.meta.geoviewer_view import GeoViewerView

STATIC = Path(__file__).resolve().parents[1] / "static"
REPO = Path(__file__).resolve().parents[3]

THREE_SHA256 = "08fd7545d13d2c7fb65ab691530a802dafefd638596501854f267d0fb13c39e7"
THREE_BYTES = 691_648
THREE_LICENSE_SHA256 = "4c40a1ef62450b857c3b2aaf294936304cd552d965fbcd9d32d4c5bcf4ba4454"
THREE_TARBALL_SHA1 = "6087f97aab79e9e9312f9c89fcef6808642dfbb7"
THREE_TARBALL_SHA256 = "4a608a355dcaba72e0e5383cdc814303f5b6060b43c238cdf6932dceb699238d"

# Every control the page had before the GeoViewer: none may be removed or renamed.
EXISTING_IDS = (
    "active-speaker", "app-title", "battle-fixture", "battle-select", "battle-selection-status", "battle-selector",
    "build-identity", "chat-form", "combat-board", "combat-events", "combat-log", "combat-reset", "combat-start",
    "combat-status", "game-clock", "input-help", "journal-details", "journal-toggle", "party-outcome", "party-status",
    "player-message", "player-message-label", "send-button", "service-status", "speaker-control", "trace-after",
    "trace-before", "trace-body", "trace-comment-position", "trace-comment-text", "trace-export-comments",
    "trace-export-entire", "trace-export-refresh", "trace-export-selected", "trace-export-session",
    "trace-export-status", "trace-export-summary", "trace-graph", "trace-graph-status", "trace-live", "trace-new",
    "trace-next", "trace-previous", "trace-selection", "trace-sidebar", "trace-toggle", "trace-turns", "transcript",
)
GEO_IDS = ("geo-body", "geo-collapse", "geo-column", "geo-reserved", "geo-status", "geo-title", "geoviewer")
GEO_MODULES = ("camera.mjs", "labels.mjs", "model.mjs", "scene.mjs", "viewer.mjs")


@pytest.fixture()
def client():
    app, _service, _sources = make_app()
    with TestClient(app) as test_client:
        yield test_client


def page(client) -> str:
    response = client.get("/chat")
    assert response.status_code == 200
    return response.text


def ids_in(html: str) -> set[str]:
    return set(re.findall(r'\bid="([^"]+)"', html))


# ── Page structure ───────────────────────────────────────────────────────────

def test_every_existing_control_survives_and_the_geoviewer_regions_are_added(client):
    html = page(client)
    present = ids_in(html)
    assert set(EXISTING_IDS) <= present, sorted(set(EXISTING_IDS) - present)
    assert set(GEO_IDS) <= present, sorted(set(GEO_IDS) - present)
    assert len(re.findall(r'\bid="([^"]+)"', html)) == len(present), "element ids must stay unique"


def test_desktop_layout_chat_left_viewer_upper_right_reserved_lower_right(client):
    html = page(client)
    order = [html.index(marker) for marker in ('class="chat-app"', 'id="geo-column"', 'id="geoviewer"', 'id="geo-reserved"')]
    assert order == sorted(order), "chat, then the right-hand column: viewer above the reserved panel"
    assert 'class="app-layout app-layout--battlefield"' in html
    # Visible by default, not collapsed and not hidden.
    viewer_tag = re.search(r"<section id=\"geoviewer\"[^>]*>", html).group(0)
    assert "hidden" not in viewer_tag
    assert 'aria-expanded="true" aria-controls="geo-body"' in html
    # The lower-right quadrant is reserved and empty: a label only, nothing interactive.
    reserved = re.search(r'<section id="geo-reserved".*?</section>', html, re.S).group(0)
    assert not re.search(r"<(button|input|select|textarea|a|script|canvas|iframe)\b", reserved)
    assert "Reserved" in reserved
    # The private trace sidebar is still the first region and still hidden until a trace is armed.
    assert html.index('id="trace-sidebar"') < html.index('class="chat-app"')
    assert re.search(r'<aside id="trace-sidebar" hidden', html)


def test_the_page_stays_inside_the_security_policy_no_inline_code_and_no_cdn(client):
    response = client.get("/chat")
    html = response.text
    policy = response.headers["content-security-policy"]
    assert policy == (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ), "the policy is unchanged by the GeoViewer"
    assert response.headers["cache-control"] == "no-store"
    assert all("src=" in tag for tag in re.findall(r"<script\b[^>]*>", html)), "no inline script"
    assert "<style" not in html and not re.search(r'\sstyle="', html), "no inline style"
    assert not re.search(r"\son[a-z]+=", html), "no inline event handlers"
    assert not re.search(r"https?://", html), "no external resources"
    assert 'href="./static/geoviewer.css"' in html and 'src="./static/chat.mjs"' in html


def test_stylesheet_gives_stacked_phone_layout_and_two_columns_from_901px(client):
    css = client.get("/static/geoviewer.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")
    text = css.text
    assert "@media (min-width: 901px)" in text, "side-by-side only on wide screens"
    base, wide = text.split("@media (min-width: 901px)", 1)
    assert "flex-direction: column" in base, "phones and tablets stack the page"
    assert ".geo-column" in base and "order: -1" in base, "viewer first when stacked"
    assert "flex-direction: row" in wide and ".geo-panel--reserved { display: flex" in wide
    assert "display: none" in base.split(".geo-panel--reserved", 1)[1][:200], "reserved panel is desktop-only"
    assert "@media (pointer: coarse)" in text, "touch-sized controls"
    assert "@media (max-width: 600px)" in text
    assert re.search(r"\[hidden\]", text), "hidden elements stay hidden despite explicit display rules"


# ── Static modules and the vendored library ─────────────────────────────────

@pytest.mark.parametrize("name", GEO_MODULES)
def test_geoviewer_modules_are_served_as_javascript(client, name):
    response = client.get(f"/static/geoviewer/{name}")
    assert response.headers["cache-control"] == "no-cache", "a new candidate must never run on yesterday's modules"
    again = client.get(f"/static/geoviewer/{name}", headers={"If-None-Match": response.headers["etag"]})
    assert again.status_code == 304 and again.headers["cache-control"] == "no-cache"
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert response.content == (STATIC / "geoviewer" / name).read_bytes()


def test_modules_are_also_reachable_behind_the_aidm_prefix(client):
    for path in ("/aidm/static/geoviewer/viewer.mjs", "/aidm/static/geoviewer.css", "/aidm/assets/counters/alho.webp",
                 "/aidm/static/vendor/three/three.module.min.js"):
        assert client.get(path).status_code == 200, path


def test_javascript_types_do_not_depend_on_the_host_mime_registry(monkeypatch):
    """The Windows CI runner reported application/javascript for .js; some desktops map it to text/plain, which
    browsers refuse for module scripts. The app pins both module extensions, whatever the host registry says."""
    import mimetypes
    mimetypes.init()
    monkeypatch.setitem(mimetypes.types_map, ".js", "text/plain")
    monkeypatch.setitem(mimetypes.types_map, ".mjs", "text/plain")
    app, _service, _sources = make_app()
    with TestClient(app) as hostile_host:
        for path in ("/static/vendor/three/three.module.min.js", "/static/geoviewer/viewer.mjs"):
            reply = hostile_host.get(path)
            assert reply.status_code == 200 and reply.headers["content-type"].startswith("text/javascript"), (path, reply.headers["content-type"])


def test_vendored_three_js_is_the_recorded_release_byte_for_byte(client):
    served = client.get("/static/vendor/three/three.module.min.js")
    assert served.status_code == 200 and served.headers["content-type"].startswith("text/javascript")
    assert len(served.content) == THREE_BYTES
    assert sha256(served.content).hexdigest() == THREE_SHA256
    assert sha256(served.content).hexdigest() == sha256((STATIC / "vendor/three/three.module.min.js").read_bytes()).hexdigest()
    assert b"\r" not in served.content, "line endings must never be rewritten"
    assert served.content.startswith(b"/**\n * @license\n * Copyright 2010-2024 Three.js Authors\n * SPDX-License-Identifier: MIT")
    assert b'const t="170"' in served.content[:400], "r170, the last single-file module build"
    licence = (STATIC / "vendor/three/LICENSE").read_bytes()
    assert sha256(licence).hexdigest() == THREE_LICENSE_SHA256
    assert licence.startswith(b"The MIT License")


def test_vendor_provenance_is_recorded_and_the_files_are_protected_from_line_ending_rewrites():
    readme = (STATIC / "vendor/three/README.md").read_text(encoding="utf-8")
    for recorded in (THREE_SHA256, THREE_LICENSE_SHA256, THREE_TARBALL_SHA1, THREE_TARBALL_SHA256, "three-0.170.0.tgz", "MIT"):
        assert recorded in readme, recorded
    attributes = (REPO / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "aidm/web/static/vendor/** -text" in attributes


def test_only_one_third_party_script_exists_and_it_is_loaded_lazily_by_the_renderer_alone():
    scene = (STATIC / "geoviewer" / "scene.mjs").read_text(encoding="utf-8")
    viewer = (STATIC / "geoviewer" / "viewer.mjs").read_text(encoding="utf-8")
    assert viewer.count("vendor/three/three.module.min.js") == 1 and "import(" in viewer
    static_three = re.compile(r"^\s*import\b[^;\n]*?(?:\bfrom\s+)?[\"'][^\"']*vendor/three[^\"']*[\"']", re.M)
    importers = [p.name for p in (STATIC / "geoviewer").glob("*.mjs") if static_three.search(p.read_text(encoding="utf-8"))]
    assert importers == [], f"Three.js must be loaded dynamically, never statically: {importers}"
    assert "THREE" not in (STATIC / "chat.mjs").read_text(encoding="utf-8")
    assert "OrbitControls" not in scene, "no extra library: camera maths is local and tested"
    assert sorted(p.name for p in (STATIC / "vendor").iterdir()) == ["three"]


# ── Counter art ──────────────────────────────────────────────────────────────

def test_counter_art_is_served_read_only_with_validators(client):
    response = client.get("/assets/counters/alho.webp")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-cache"
    assert response.content[:4] == b"RIFF" and response.content[8:12] == b"WEBP"
    etag = response.headers["etag"]
    assert etag == f'"{sha256(response.content).hexdigest()}"'
    revalidated = client.get("/assets/counters/alho.webp", headers={"If-None-Match": etag})
    assert revalidated.status_code == 304 and revalidated.content == b""
    assert client.get("/assets/counters/alho.webp", headers={"If-None-Match": '"stale"'}).status_code == 200


def test_counter_art_matches_the_release_manifest_exactly(client):
    repo_file = (REPO / "assets/images/counters/evro.webp").read_bytes()
    assert client.get("/assets/counters/evro.webp").content == repo_file


@pytest.mark.parametrize("name", [
    "orc-01.webp",                    # no art for this creature: the page draws its own neutral counter
    "alho.png", "alho", "alho.webp.bak", "ALHO.webp", ".webp", "manifest.json", "README.md",
    "..%2f..%2fapp.py", "%2e%2e%2fmanifest.json", "..%5cmanifest.json", "a/b.webp", "alho.webp%00.png",
    "x" * 300 + ".webp",
])
def test_counter_route_refuses_anything_that_is_not_a_manifest_listed_webp(client, name):
    response = client.get(f"/assets/counters/{name}")
    assert response.status_code in (404, 400, 307)
    assert response.headers.get("content-type", "").startswith("image/") is False
    assert response.headers.get("x-content-type-options", "nosniff") == "nosniff"


def test_counter_route_is_get_only(client):
    for method in ("post", "put", "delete", "patch"):
        assert getattr(client, method)("/assets/counters/alho.webp").status_code == 405


# ── The combat reply carries the validated scene ─────────────────────────────

def test_start_reply_carries_a_scene_that_passes_the_strict_schema_and_hides_opponent_data(client):
    combat = start(client)["combat"]
    scene = GeoViewerView.model_validate(combat["geoviewer"])       # extra fields are forbidden
    assert scene.contract == "aidm.geoviewer.v1" and scene.status == "AVAILABLE"
    assert scene.state_version == combat["state_version"]
    assert scene.encounter_id == combat["encounter_id"]
    assert {c.role for c in scene.combatants} == {"PLAYER_CHARACTER", "ALLIED_NPC", "HOSTILE"}
    assert all(c.details is None for c in scene.combatants if c.role == "HOSTILE")
    assert all(c.details is not None for c in scene.combatants if c.role != "HOSTILE")
    assert scene.illumination is not None and scene.illumination.status == "UNAVAILABLE"
    # Existing combat fields are untouched by the addition.
    for key in ("encounter_id", "state_version", "current_round", "next_decision", "party_status", "log_next_cursor"):
        assert key in combat, key


def test_the_browser_module_that_wires_the_viewer_into_the_chat_is_small_and_isolated():
    chat = (STATIC / "chat.mjs").read_text(encoding="utf-8")
    assert 'import { mountGeoViewer } from "./geoviewer/viewer.mjs"' in chat
    assert chat.count("geoViewer?.update(view)") == 1
    update = chat.index("geoViewer?.update(view)")
    assert "try {" in chat[update - 40:update] and "GeoViewer update failed" in chat[update:update + 320], "a viewer fault is contained"


# ── The UAT demo launcher ────────────────────────────────────────────────────

def _demo_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("geoviewer_demo", REPO / "scripts" / "geoviewer_demo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("computed, basis, provenance", [
    (True, "COMPUTED_GEOMETRY", "SYNTHETIC_COMPUTED_TEST"),
    (False, "AUTHORED_RELATION", "SYNTHETIC_LEGACY_COMBAT_FIXTURE"),
])
def test_demo_launcher_serves_the_real_app_offline_with_the_requested_scene(computed, basis, provenance):
    app = _demo_module().create_demo_app(computed=computed)
    with TestClient(app) as demo:
        assert demo.get("/chat").status_code == 200
        reply = demo.post("/api/turn", json={"session_id": "demo", "correlation_id": "demo-1", "combat": {"kind": "START"}})
        assert reply.status_code == 200
        scene = GeoViewerView.model_validate(reply.json()["combat"]["geoviewer"])
        assert (scene.distance_basis, scene.provenance) == (basis, provenance)
        assert [c.actor_id for c in scene.combatants] == ["alho", "evro", "sho-rembo", "orc-01", "orc-02", "orc-03"]


def test_demo_launcher_is_loopback_only_and_needs_no_credentials():
    source = (REPO / "scripts" / "geoviewer_demo.py").read_text(encoding="utf-8")
    assert 'HOST = "127.0.0.1"' in source and "0.0.0.0" not in source
    for secret_word in ("api_key", "OPENAI", "token", "password"):
        assert secret_word.lower() not in source.lower(), secret_word
