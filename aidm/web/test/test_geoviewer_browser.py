"""AIDM-DES-018.2.2 — GeoViewer in a real browser (Chromium via Playwright, offline app, no network).

Purpose: Prove what only a browser can: the layout on desktop and phone, the Three.js picture actually painting,
         counter art loading under the app's security policy, click / hover / touch / keyboard / wheel / drag
         interaction, camera behaviour, repainting after an accepted combat change, and the no-WebGL fallback.
Usage:   python -m pip install playwright && python -m playwright install chromium
         python -m pytest aidm/web/test/test_geoviewer_browser.py -q
Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial browser tests.

These tests are skipped, not failed, when Playwright or its Chromium build is not installed (the canonical CI image
does not ship a browser). The same behaviour is also covered offline by aidm/web/test/geoviewer_*.test.mjs.
The app under test is the real FastAPI app with a fixed dice source, served on a loopback port: no model, no key.
"""
from __future__ import annotations

import json
import socket
import struct
import threading
import time
import zlib

import pytest

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
uvicorn = pytest.importorskip("uvicorn")

from aidm.combat.dice import FixedRollSource  # noqa: E402
from aidm.combat.fixtures import canonical_computed_scene  # noqa: E402
from aidm.combat.session import CombatSessionService  # noqa: E402
from aidm.combat.test.test_combat_session import WIN_FACES, FakeLogger  # noqa: E402
from aidm.config import load_config  # noqa: E402
from aidm.web import create_chat_app  # noqa: E402

FACES = WIN_FACES + (6, 2, 12, 5) * 40
READY = ("() => { const g = document.querySelector('#geoviewer');"
         " return g && g.dataset.state === 'ready' && g.dataset.renderer === 'ready' && Number(g.dataset.frames) > 1; }")
TIMEOUT_MS = 20_000
# Playwright waits are always given as functions ("() => ..."), never as bare expressions: a bare expression is
# evaluated with eval() inside the page, which the app's own Content-Security-Policy (correctly) refuses, and
# would show up here as a policy violation caused by the test tool rather than by the app.


# ── A real server on a loopback port ─────────────────────────────────────────

class LiveServer:
    def __init__(self, app):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.time() + 15
        while not self.server.started:
            if time.time() > deadline:
                raise RuntimeError("test server did not start")
            time.sleep(0.05)
        return self

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join(timeout=10)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/chat"


def build_app(*, computed: bool):
    kwargs = {"prototype_encounter": canonical_computed_scene().encounter} if computed else {}
    service = CombatSessionService(roll_source_factory=lambda: FixedRollSource(FACES), **kwargs)
    settings = load_config(environ={"AIDM_MODE": "test", "AIDM_REQUEST_TIMEOUT_SECONDS": "10"}, dotenv_path="/definitely/nonexistent/.env")
    return create_chat_app(settings=settings, logger=FakeLogger(), combat_session_handler=service)


@pytest.fixture(scope="module")
def computed_url():
    with LiveServer(build_app(computed=True)) as server:
        yield server.url


@pytest.fixture(scope="module")
def legacy_url():
    with LiveServer(build_app(computed=False)) as server:
        yield server.url


@pytest.fixture(scope="module")
def playwright_driver():
    with sync_api.sync_playwright() as driver:
        yield driver


@pytest.fixture(scope="module")
def browser(playwright_driver):
    try:
        instance = playwright_driver.chromium.launch()
    except Exception as error:                                       # browser binary not installed
        pytest.skip(f"Chromium is not available: {error}")
    yield instance
    instance.close()


class Session:
    """One page with error capture: console errors, page errors and CSP violations all fail the test."""

    def __init__(self, browser, **context_options):
        self.context = browser.new_context(**context_options)
        self.context.add_init_script(
            "window.__csp = []; document.addEventListener('securitypolicyviolation',"
            " (e) => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI));")
        self.page = self.context.new_page()
        self.problems: list[str] = []
        self.requests: list[str] = []
        self.page.on("pageerror", lambda e: self.problems.append(f"pageerror: {e}"))
        self.page.on("console", lambda m: m.type == "error" and self.problems.append(f"console: {m.text}"))
        self.page.on("response", lambda r: self.requests.append(f"{r.status} {r.url}"))

    def open(self, url: str, *, start: bool = True, ready: bool = True):
        self.page.goto(url)
        if start:
            self.page.click("#combat-start")
            if ready:
                self.page.wait_for_function(READY, timeout=TIMEOUT_MS)
                self.page.wait_for_timeout(250)
        return self

    def close(self):
        violations = self.page.evaluate("window.__csp || []") if not self.page.is_closed() else []
        self.context.close()
        assert violations == [], f"security policy violations: {violations}"
        assert self.problems == [], self.problems

    # helpers ---------------------------------------------------------------
    def attr(self, name):
        return self.page.evaluate("(n) => document.querySelector('#geoviewer').dataset[n]", name)

    def camera(self) -> dict:
        return json.loads(self.attr("camera"))

    def centre(self, actor_id):
        return self.page.evaluate(
            "(id) => { const r = document.querySelector(`.geo-pick[data-actor-id=\"${id}\"]`).getBoundingClientRect();"
            " return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; }", actor_id)

    def click_counter(self, actor_id):
        point = self.centre(actor_id)
        self.page.mouse.click(point["x"], point["y"])
        self.page.wait_for_timeout(120)

    def press(self, label, times=1):
        for _ in range(times):
            self.page.click(f'button[aria-label="{label}"]')
        self.page.wait_for_timeout(120)

    def lines(self):
        return self.page.evaluate(
            "() => [...document.querySelectorAll('.geo-line')].map((g) => ({ target: g.dataset.target, from: g.dataset.from,"
            " state: g.dataset.state, distance: g.dataset.distance, colour: g.querySelector('.geo-line-main').getAttribute('stroke'),"
            " dash: g.querySelector('.geo-line-main').getAttribute('stroke-dasharray'), text: g.querySelector('.geo-line-text').textContent }))")

    def box(self, selector):
        return self.page.evaluate(
            "(s) => { const b = document.querySelector(s).getBoundingClientRect(); return { x: b.x, y: b.y, w: b.width, h: b.height }; }", selector)

    def labels(self):
        return self.page.evaluate("() => [...document.querySelectorAll('.geo-label')].map((n) => n.textContent)")


@pytest.fixture()
def desktop(browser):
    session = Session(browser, viewport={"width": 1440, "height": 900})
    yield session
    session.close()


def angle_delta(a: float, b: float) -> float:
    return ((b - a + 180) % 360) - 180


# ── Layout ───────────────────────────────────────────────────────────────────

def test_desktop_layout_chat_left_viewer_upper_right_reserved_lower_right(desktop, computed_url):
    desktop.open(computed_url, start=False)
    page = desktop.page
    assert page.is_visible("#geoviewer"), "visible by default, before any battle"
    chat, viewer, reserved = desktop.box(".chat-app"), desktop.box("#geoviewer"), desktop.box("#geo-reserved")
    width, height = 1440, 900
    assert 0.4 * width <= chat["w"] <= 0.62 * width and chat["x"] < 30, "the conversation keeps the left half"
    assert viewer["x"] >= chat["x"] + chat["w"] - 1 and reserved["x"] >= chat["x"] + chat["w"] - 1
    assert viewer["y"] + viewer["h"] / 2 < height / 2, "viewer is in the upper-right quadrant"
    assert reserved["y"] + reserved["h"] / 2 > height / 2, "reserved panel is in the lower-right quadrant"
    assert reserved["y"] >= viewer["y"] + viewer["h"], "and the two never overlap"
    assert page.evaluate("document.querySelector('#geo-reserved').querySelectorAll('button, input, a, canvas').length") == 0
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_phone_layout_stacks_the_viewer_above_the_chat_without_sideways_scrolling(browser, playwright_driver, computed_url):
    session = Session(browser, **playwright_driver.devices["iPhone 13"])
    try:
        session.open(computed_url, start=False)
        assert session.page.evaluate("document.documentElement.scrollWidth") <= 390
        session.page.tap("#combat-start")
        session.page.wait_for_function(READY, timeout=TIMEOUT_MS)
        session.page.wait_for_timeout(300)
        viewer, chat = session.box("#geoviewer"), session.box(".chat-app")
        assert viewer["y"] + viewer["h"] <= chat["y"] + 1 or viewer["y"] < chat["y"], "stacked, viewer first"
        assert viewer["w"] <= 390 and viewer["h"] >= 280, "usable on a phone"
        assert session.page.evaluate("document.documentElement.scrollWidth") <= 390, "no sideways scrolling after the battle starts"
        assert session.page.evaluate("getComputedStyle(document.querySelector('#geo-reserved')).display") == "none"
        buttons = session.page.evaluate("[...document.querySelectorAll('.geo-toolbar button')].map((b) => b.getBoundingClientRect().height)")
        assert min(buttons) >= 36, "touch-sized controls"
    finally:
        session.close()


def test_the_private_trace_sidebar_still_fits_beside_chat_and_viewer(desktop, computed_url):
    desktop.open(computed_url)
    desktop.page.evaluate("document.getElementById('trace-sidebar').hidden = false")
    desktop.page.wait_for_timeout(400)
    trace, chat, column = desktop.box("#trace-sidebar"), desktop.box(".chat-app"), desktop.box("#geo-column")
    assert trace["x"] < 5 and chat["x"] >= trace["x"] + trace["w"] - 1 and column["x"] >= chat["x"] + chat["w"] - 1
    assert desktop.page.evaluate("document.documentElement.scrollWidth") <= 1440
    assert desktop.box(".geo-view")["w"] >= 300, "the picture stays usable with three columns"


def test_existing_combat_controls_and_journal_still_work(desktop, computed_url):
    desktop.open(computed_url)
    page = desktop.page
    for selector in ("#combat-start", "#combat-reset", "#combat-log", "#journal-toggle", "#chat-form", "#player-message", "#send-button"):
        assert page.locator(selector).count() == 1, selector
    assert "Alho" in page.inner_text("#party-status") or "Alho" in page.inner_text("#party-outcome")
    page.click("#journal-toggle")
    assert page.is_visible("#journal-details") or page.locator("#journal-details").count() == 1
    page.click("#combat-log")
    page.wait_for_function("() => document.querySelector('#combat-events').children.length > 0", timeout=TIMEOUT_MS)


# ── Rendering ────────────────────────────────────────────────────────────────

def decode_png(data: bytes):
    """Tiny PNG reader (8-bit RGB/RGBA, non-interlaced), so no imaging library is needed."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, header = 8, b"", None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
    width, height, depth, colour, _, _, interlace = header
    assert depth == 8 and interlace == 0 and colour in (2, 6)
    bpp = 3 if colour == 2 else 4
    stride = width * bpp
    raw = zlib.decompress(idat)
    rows, previous = [], bytearray(stride)
    for y in range(height):
        kind = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = previous[i]
            c = previous[i - bpp] if i >= bpp else 0
            if kind == 1:
                line[i] = (line[i] + a) & 255
            elif kind == 2:
                line[i] = (line[i] + b) & 255
            elif kind == 3:
                line[i] = (line[i] + ((a + b) >> 1)) & 255
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(line)
        previous = line
    return width, height, bpp, rows


def test_the_three_js_picture_paints_and_counter_art_loads_under_the_security_policy(desktop, computed_url):
    desktop.open(computed_url)
    page = desktop.page
    assert desktop.attr("renderer") == "ready"
    assert "image/webp" in page.evaluate("fetch('/assets/counters/alho.webp').then((r) => r.headers.get('content-type'))")
    # Hide the HTML/SVG overlay so only the WebGL canvas is photographed.
    page.evaluate("() => document.querySelectorAll('.geo-overlay, .geo-labels, .geo-card, .geo-tooltip, .geo-notice')"
                  ".forEach((n) => { n.style.visibility = 'hidden'; })")
    width, height, bpp, rows = decode_png(page.locator(".geo-canvas").screenshot())
    colours, backdrop, painted = set(), 0, 0
    for y in range(0, height, 2):
        line = rows[y]
        for x in range(0, width, 2):
            r, g, b = line[x * bpp], line[x * bpp + 1], line[x * bpp + 2]
            colours.add((r >> 4, g >> 4, b >> 4))
            painted += 1
            backdrop += abs(r - 42) < 6 and abs(g - 39) < 6 and abs(b - 35) < 6
    assert len(colours) >= 12, f"the canvas is not a flat colour: {len(colours)} distinct tones"
    assert backdrop / painted < 0.9, "the table surface and counters cover the view, not just the backdrop"
    served = [r for r in desktop.requests if "/assets/counters/" in r]
    assert any(r.startswith("200 ") and r.endswith("alho.webp") for r in served), served
    assert not any("orc" in r for r in served), "no art exists for orcs; none is requested from the server"
    assert all(r.split(" ", 1)[1].startswith("http://127.0.0.1") for r in desktop.requests), "no external requests"


def test_names_not_counter_numbers_and_roles_are_distinguishable(desktop, computed_url):
    desktop.open(computed_url)
    assert sorted(desktop.labels()) == ["Alho", "Evro", "Orc 1", "Orc 2", "Orc 3", "Sho-Rembo"]
    classes = desktop.page.evaluate("() => Object.fromEntries([...document.querySelectorAll('.geo-label')].map((n) => [n.textContent, n.className]))")
    assert "geo-label--pc" in classes["Alho"] and "geo-label--ally" in classes["Evro"] and "geo-label--hostile" in classes["Orc 1"]
    legend = desktop.page.inner_text(".geo-legend")
    for word in ("Melee", "Missile", "Blocked", "Out of range", "Unknown", "Distance only", "Player", "Allied NPC", "Hostile"):
        assert word in legend, word


# ── Interaction ──────────────────────────────────────────────────────────────

def test_click_selects_replaces_and_clears_with_authoritative_lines(desktop, computed_url):
    desktop.open(computed_url)
    assert desktop.lines() == [], "no lines until a combatant is selected"
    desktop.click_counter("alho")
    assert desktop.attr("selected") == "alho"
    rows = sorted(desktop.lines(), key=lambda row: row["target"])
    assert [(r["target"], r["state"], r["text"], r["colour"], r["dash"]) for r in rows] == [
        ("orc-01", "MELEE_IN_REACH", "5.0 ft", "#d9822b", None),
        ("orc-02", "OUT_OF_RANGE", "7.1 ft", "#6f6f6f", "2 5"),
        ("orc-03", "OUT_OF_RANGE", "11.2 ft", "#6f6f6f", "2 5"),
    ]
    assert {r["from"] for r in rows} == {"alho"}
    desktop.click_counter("evro")
    assert desktop.attr("selected") == "evro"
    assert {r["from"] for r in desktop.lines()} == {"evro"}, "selection replaced, nothing left over"
    box = desktop.box(".geo-view")
    desktop.page.mouse.click(box["x"] + 12, box["y"] + 12)
    desktop.page.wait_for_timeout(150)
    assert desktop.attr("selected") == "" and desktop.lines() == []


@pytest.mark.parametrize("mobile", [False, True], ids=["desktop", "touch"])
def test_distance_label_toggle_keeps_relationship_lines(browser, playwright_driver, computed_url, mobile):
    options = playwright_driver.devices["iPhone 13"] if mobile else {"viewport": {"width": 1440, "height": 900}}
    session = Session(browser, **options)
    try:
        page = session.page
        with page.expect_response(lambda r: r.url.endswith("/api/turn") and r.request.method == "POST") as reply:
            session.open(computed_url)
        payload = reply.value.json()["combat"]["geoviewer"]
        raw = {t["actor_id"]: t["distance_ft"] for row in payload["relations"]
               if row["actor_id"] == "alho" for t in row["targets"]}
        page.evaluate("window.scrollTo(0, 0)")
        point = session.centre("alho")
        if mobile:
            page.touchscreen.tap(point["x"], point["y"])
        else:
            page.mouse.click(point["x"], point["y"])
        page.wait_for_function("() => document.querySelector('#geoviewer').dataset.selected === 'alho'"
                               " && document.querySelectorAll('.geo-line').length === 3", timeout=TIMEOUT_MS)
        toggle = page.get_by_role("button", name="Distance labels", exact=True)
        label_visibility = lambda: page.locator(".geo-line-text:visible").count()
        line_visibility = lambda: page.evaluate("() => [...document.querySelectorAll('.geo-line-main')]"
                                                ".filter(n => getComputedStyle(n).display !== 'none'"
                                                " && getComputedStyle(n.parentElement).display !== 'none').length")
        assert toggle.get_attribute("aria-pressed") == "true"
        assert label_visibility() == line_visibility() == 3
        before = session.lines()
        assert {r["text"] for r in before} == {"5.0 ft", "7.1 ft", "11.2 ft"}
        assert {r["target"]: float(r["distance"]) for r in before} == raw
        initial_camera = session.camera()
        initial_version = session.attr("stateVersion")
        names = session.labels()
        toggle.tap() if mobile else toggle.click()
        assert toggle.get_attribute("aria-pressed") == "false"
        assert label_visibility() == 0 and page.locator(".geo-line-tag:visible").count() == 0
        assert line_visibility() == 3 and session.lines() == before
        assert session.labels() == names and session.attr("selected") == "alho"
        assert session.camera() == initial_camera and session.attr("stateVersion") == initial_version
        session.press("Zoom in")
        session.press("Orbit camera right")
        session.press("Pan right")
        assert label_visibility() == 0 and line_visibility() == 3
        assert session.lines() == before, "camera controls never alter authoritative line facts"
        session.press("Reset view")
        toggle.tap() if mobile else toggle.click()
        assert toggle.get_attribute("aria-pressed") == "true"
        assert label_visibility() == line_visibility() == 3
        assert session.lines() == before
        if mobile:
            assert page.evaluate("document.documentElement.scrollWidth") <= 390
    finally:
        session.close()


def test_selecting_an_opponent_shows_distance_only_and_no_private_statistics(desktop, computed_url):
    desktop.open(computed_url)
    desktop.click_counter("orc-01")
    assert {r["state"] for r in desktop.lines()} == {"NOT_DISCLOSED"}
    page = desktop.page
    assert page.get_attribute(".geo-card-toggle", "aria-expanded") == "false", "desktop cards start compact"
    page.click(".geo-card-toggle")
    page.wait_for_timeout(100)
    card = page.inner_text(".geo-card")
    assert "private" in card.lower()
    for forbidden in ("HP", "AC", "Weapon", "Longsword", "Flail", "Club", "Conditions"):
        assert forbidden not in card, forbidden
    # Nor does the opponent appear with statistics anywhere else on the page (the server sent none).
    rows = page.evaluate("() => [...document.querySelectorAll('.geo-roster-item')]"
                         ".filter((b) => b.dataset.actorId.startsWith('orc')).map((b) => b.textContent)")
    assert len(rows) == 3 and all("HP" not in row and "AC" not in row for row in rows), rows
    assert "HP" not in page.inner_text(".geo-legend")


def test_hover_shows_party_details_only_and_never_for_opponents(desktop, computed_url):
    desktop.open(computed_url)
    page = desktop.page
    point = desktop.centre("evro")
    page.mouse.move(point["x"], point["y"])
    page.wait_for_timeout(150)
    tooltip = page.inner_text(".geo-tooltip")
    for expected in ("Evro", "Allied NPC", "Human Fighter 1", "8 / 8", "Longsword", "none"):
        assert expected in tooltip, expected
    assert "AC" in tooltip
    point = desktop.centre("orc-02")
    page.mouse.move(point["x"], point["y"])
    page.wait_for_timeout(150)
    assert page.is_hidden(".geo-tooltip")
    page.mouse.move(5, 5)
    page.wait_for_timeout(100)
    assert page.is_hidden(".geo-tooltip")


def test_camera_buttons_rotate_360_tilt_zoom_pan_presets_and_reset(desktop, computed_url):
    desktop.open(computed_url)
    start = desktop.camera()
    assert abs(start["yawDeg"] - 45) < 0.01 and abs(start["pitchDeg"] - 35.26) < 0.01, "isometric by default"
    desktop.press("Orbit camera right", 18)
    assert abs(abs(angle_delta(start["yawDeg"], desktop.camera()["yawDeg"])) - 180) < 0.05, "18 steps is half a turn"
    desktop.press("Orbit camera right", 18)
    assert abs(angle_delta(start["yawDeg"], desktop.camera()["yawDeg"])) < 0.05, "36 steps is a full 360° turn"
    desktop.press("Raise camera", 12)
    assert desktop.camera()["pitchDeg"] == 90
    desktop.press("Lower camera", 14)
    assert desktop.camera()["pitchDeg"] == 10
    before = desktop.camera()
    desktop.press("Zoom in")
    assert desktop.camera()["viewHeightFt"] < before["viewHeightFt"]
    desktop.press("Zoom out", 2)
    assert desktop.camera()["viewHeightFt"] > before["viewHeightFt"]
    desktop.press("Pan right")
    assert desktop.camera()["target"] != before["target"]
    desktop.press("Top-down view")
    assert (desktop.camera()["pitchDeg"], desktop.camera()["yawDeg"]) == (90, 0)
    desktop.press("Isometric view")
    assert abs(desktop.camera()["pitchDeg"] - 35.26) < 0.01 and abs(desktop.camera()["yawDeg"] - 45) < 0.01
    desktop.press("Reset view")
    assert desktop.camera() == start


def test_camera_drag_modes_double_click_blank_space_without_camera_jump(desktop, computed_url):
    desktop.open(computed_url)
    page = desktop.page
    view = page.locator(".geo-view")
    toggle = page.get_by_role("button", name="Camera pan mode", exact=True)
    cursor = lambda: view.evaluate("(node) => getComputedStyle(node).cursor")
    initial = desktop.camera()
    version = desktop.attr("stateVersion")
    count = lambda: sum("/api/turn" in r for r in desktop.requests)
    turns = count()
    assert desktop.attr("dragMode") == "orbit"
    assert toggle.get_attribute("aria-pressed") == "false"
    assert cursor().startswith('url("data:image/png;base64,') and cursor().endswith("grab")
    point = desktop.centre("alho")
    page.mouse.dblclick(point["x"], point["y"])
    page.wait_for_function("() => document.querySelector('#geoviewer').dataset.selected === 'alho'")
    assert desktop.attr("dragMode") == "orbit", "counter double-click must not change mode"

    box = desktop.box(".geo-view")
    x, y = box["x"] + 12, box["y"] + 12
    page.mouse.click(x, y)
    page.wait_for_function("() => document.querySelector('#geoviewer').dataset.selected === ''")
    assert desktop.attr("dragMode") == "orbit"
    page.mouse.dblclick(x, y)
    assert desktop.attr("dragMode") == "pan"
    assert toggle.text_content() == "Pan drag" and toggle.get_attribute("aria-pressed") == "true"
    assert cursor() == "grab"
    assert desktop.camera() == initial
    page.mouse.move(x, y)
    page.mouse.down()
    assert cursor() == "grabbing"
    page.mouse.move(x + 45, y + 20, steps=5)
    page.mouse.up()
    assert cursor() == "grab"
    page.wait_for_function("(target) => JSON.stringify(JSON.parse(document.querySelector('#geoviewer').dataset.camera).target) !== JSON.stringify(target)", arg=initial["target"])
    panned = desktop.camera()
    assert panned["target"] != initial["target"]
    assert (panned["yawDeg"], panned["pitchDeg"]) == (initial["yawDeg"], initial["pitchDeg"])
    assert panned["viewHeightFt"] == initial["viewHeightFt"]

    page.mouse.dblclick(x, y)
    assert desktop.attr("dragMode") == "orbit"
    assert toggle.get_attribute("aria-pressed") == "false"
    assert desktop.camera() == panned
    assert cursor().startswith('url("data:image/png;base64,')
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 45, y + 20, steps=5)
    page.mouse.up()
    page.wait_for_timeout(150)
    rotated = desktop.camera()
    assert rotated["yawDeg"] != panned["yawDeg"]
    assert rotated["pitchDeg"] != panned["pitchDeg"]
    assert rotated["target"] == panned["target"]
    page.mouse.dblclick(x, y)
    assert desktop.attr("dragMode") == "pan"
    assert desktop.camera() == rotated
    desktop.press("Reset view")
    assert desktop.attr("dragMode") == "pan"
    assert desktop.camera() == initial
    assert desktop.attr("stateVersion") == version and count() == turns, "no combat requests or mutations"


def test_camera_drag_mode_toolbar_touch(browser, playwright_driver, computed_url):
    session = Session(browser, **playwright_driver.devices["iPhone 13"])
    try:
        session.open(computed_url)
        page = session.page
        page.evaluate("window.scrollTo(0, 0)")
        toggle = page.get_by_role("button", name="Camera pan mode", exact=True)
        initial = session.camera()
        version = session.attr("stateVersion")
        assert toggle.get_attribute("aria-pressed") == "false"
        toggle.tap()
        assert session.attr("dragMode") == "pan"
        assert toggle.get_attribute("aria-pressed") == "true"
        assert session.camera() == initial
        page.evaluate("window.scrollTo(0, 0)")
        point = session.centre("alho")
        page.touchscreen.tap(point["x"], point["y"])
        page.wait_for_function("() => document.querySelector('#geoviewer').dataset.selected === 'alho'")
        toggle.tap()
        assert session.attr("dragMode") == "orbit"
        assert toggle.get_attribute("aria-pressed") == "false"
        assert session.attr("selected") == "alho"
        assert session.camera() == initial
        assert session.attr("stateVersion") == version
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
    finally:
        session.close()


def test_wheel_zooms_drag_rotates_shift_drag_pans_and_a_drag_is_not_a_click(desktop, computed_url):
    desktop.open(computed_url)
    page = desktop.page
    box = desktop.box(".geo-view")
    centre = (box["x"] + box["w"] / 2, box["y"] + box["h"] / 2)
    start = desktop.camera()
    page.mouse.move(*centre)
    page.mouse.wheel(0, -240)
    page.wait_for_timeout(150)
    assert desktop.camera()["viewHeightFt"] < start["viewHeightFt"], "wheel up zooms in"
    page.mouse.wheel(0, 480)
    page.wait_for_timeout(150)
    assert desktop.camera()["viewHeightFt"] > start["viewHeightFt"] * 0.9

    before = desktop.camera()
    counter = desktop.centre("alho")
    page.mouse.move(counter["x"], counter["y"])
    page.mouse.down()
    page.mouse.move(counter["x"] + 90, counter["y"] + 10, steps=6)
    page.mouse.up()
    page.wait_for_timeout(150)
    assert desktop.attr("selected") == "", "dragging from a counter does not select it"
    assert abs(angle_delta(before["yawDeg"], desktop.camera()["yawDeg"])) > 10, "the drag rotated the view"

    rotated = desktop.camera()
    page.keyboard.down("Shift")
    page.mouse.move(box["x"] + 60, box["y"] + 60)
    page.mouse.down()
    page.mouse.move(box["x"] + 120, box["y"] + 90, steps=5)
    page.mouse.up()
    page.keyboard.up("Shift")
    page.wait_for_timeout(150)
    panned = desktop.camera()
    assert panned["yawDeg"] == rotated["yawDeg"] and panned["target"] != rotated["target"], "shift-drag pans without turning"


def test_keyboard_controls_work_from_the_focused_view(desktop, computed_url):
    desktop.open(computed_url)
    page = desktop.page
    start = desktop.camera()
    page.focus(".geo-view")
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(100)
    assert angle_delta(start["yawDeg"], desktop.camera()["yawDeg"]) == pytest.approx(-10, abs=0.05)
    page.keyboard.press("ArrowUp")
    page.keyboard.press("+")
    page.keyboard.press("Shift+ArrowRight")
    page.wait_for_timeout(100)
    moved = desktop.camera()
    assert moved["pitchDeg"] > start["pitchDeg"] and moved["viewHeightFt"] < start["viewHeightFt"] and moved["target"] != start["target"]
    page.keyboard.press("Home")
    page.wait_for_timeout(100)
    assert desktop.camera() == start
    desktop.click_counter("alho")
    page.focus(".geo-view")
    page.keyboard.press("Escape")
    page.wait_for_timeout(100)
    assert desktop.attr("selected") == ""


def test_touch_tap_selects_and_shows_the_details_a_mouse_would_get_on_hover(browser, playwright_driver, computed_url):
    session = Session(browser, **playwright_driver.devices["iPhone 13"])
    try:
        session.open(computed_url, start=False)
        session.page.tap("#combat-start")
        session.page.wait_for_function(READY, timeout=TIMEOUT_MS)
        session.page.wait_for_timeout(300)
        session.page.evaluate("window.scrollTo(0, 0)")
        point = session.centre("evro")
        session.page.touchscreen.tap(point["x"], point["y"])
        session.page.wait_for_timeout(250)
        assert session.attr("selected") == "evro"
        card = session.page.inner_text(".geo-card")
        for expected in ("Evro", "Human Fighter 1", "8 / 8", "Longsword"):
            assert expected in card, expected
        assert session.page.is_hidden(".geo-tooltip"), "no hover on touch: the card carries the facts"
        assert session.page.evaluate("document.documentElement.scrollWidth") <= 390
    finally:
        session.close()


# ── Following the game ───────────────────────────────────────────────────────

def test_accepted_combat_changes_repaint_the_viewer_and_keep_the_camera(desktop, legacy_url):
    desktop.open(legacy_url)
    page = desktop.page
    desktop.press("Orbit camera right", 3)
    desktop.press("Zoom in", 2)
    mine = desktop.camera()
    desktop.press("Distance labels")
    assert page.get_by_role("button", name="Distance labels").get_attribute("aria-pressed") == "false"
    version = int(desktop.attr("stateVersion"))
    assert version == 0 and not [n for n in desktop.labels() if "(down)" in n]
    with page.expect_response(lambda r: r.url.endswith("/api/turn") and r.request.method == "POST") as reply:
        page.fill("#player-message", "HOLD")
        page.click("#send-button")
    body = reply.value.json()
    page.wait_for_function("(v) => Number(document.querySelector('#geoviewer').dataset.stateVersion) > v", arg=version, timeout=TIMEOUT_MS)
    page.wait_for_timeout(250)
    scene = body["combat"]["geoviewer"]
    assert int(desktop.attr("stateVersion")) == scene["state_version"] == body["combat"]["state_version"], "one coherent version"
    fallen = sorted(c["name"] for c in scene["combatants"] if c["status"] == "DOWN")
    assert fallen, "the scripted round downs at least one orc"
    assert sorted(n.replace(" (down)", "") for n in desktop.labels() if "(down)" in n) == fallen
    assert desktop.camera() == mine, "the camera is preserved across accepted state changes"
    desktop.click_counter("alho")
    assert page.get_by_role("button", name="Distance labels").get_attribute("aria-pressed") == "false"
    assert page.locator(".geo-line-text:visible").count() == 0
    before = desktop.lines()
    assert before and page.evaluate("() => [...document.querySelectorAll('.geo-line-main')].every(n => "
                                    "getComputedStyle(n).display !== 'none' && getComputedStyle(n.parentElement).display !== 'none')")
    desktop.press("Distance labels")
    assert page.locator(".geo-line-text:visible").count() > 0 and desktop.lines() == before
    assert all(r["target"] not in {c["actor_id"] for c in scene["combatants"] if c["status"] == "DOWN"} for r in desktop.lines()), \
        "no line is drawn to a fallen enemy"


def test_a_rejected_command_does_not_change_the_picture(desktop, legacy_url):
    desktop.open(legacy_url)
    page = desktop.page
    before = (desktop.attr("stateVersion"), desktop.labels())
    with page.expect_response(lambda r: r.url.endswith("/api/turn") and r.request.method == "POST"):
        page.fill("#player-message", "I cast a spell at the moon")
        page.click("#send-button")
    page.wait_for_function("() => !document.querySelector('#send-button').disabled", timeout=TIMEOUT_MS)
    page.wait_for_timeout(250)
    assert (desktop.attr("stateVersion"), desktop.labels()) == before


def test_the_viewer_never_shows_a_name_the_server_did_not_send(desktop, computed_url):
    with desktop.page.expect_response(lambda r: r.url.endswith("/api/turn")) as reply:
        desktop.page.goto(computed_url)
        desktop.page.click("#combat-start")
    names = {c["name"] for c in reply.value.json()["combat"]["geoviewer"]["combatants"]}
    desktop.page.wait_for_function(READY, timeout=TIMEOUT_MS)
    assert set(desktop.labels()) <= names


# ── Failure and scale ────────────────────────────────────────────────────────

def test_without_webgl_a_flat_battlefield_and_the_list_keep_the_viewer_useful(playwright_driver, computed_url):
    try:
        plain = playwright_driver.chromium.launch(args=["--disable-webgl", "--disable-webgl2", "--disable-3d-apis", "--disable-gpu"])
    except Exception as error:
        pytest.skip(f"Chromium is not available: {error}")
    session = Session(plain, viewport={"width": 1440, "height": 900})
    try:
        session.page.goto(computed_url)
        session.page.click("#combat-start")
        session.page.wait_for_function("() => document.querySelector('#geoviewer').dataset.renderer === 'failed'", timeout=TIMEOUT_MS)
        session.page.wait_for_timeout(300)
        assert "3D view is unavailable on this device" in session.page.inner_text(".geo-notice")
        assert session.page.locator(".geo-flat").count() == 6
        assert session.page.evaluate("document.querySelector('.geo-roster').open") is True
        session.click_counter("alho")
        assert len(session.lines()) == 3 and session.attr("selected") == "alho"
        session.page.click('.geo-roster-item[data-actor-id="evro"]')
        assert session.attr("selected") == "evro"
        # Combat itself is unaffected by the missing 3D view.
        session.page.fill("#player-message", "HOLD")
        session.page.click("#send-button")
        session.page.wait_for_function("() => Number(document.querySelector('#geoviewer').dataset.stateVersion) > 0", timeout=TIMEOUT_MS)
    finally:
        session.problems = [p for p in session.problems if "WebGL" not in p and "GPU" not in p]
        session.close()
        plain.close()


def test_a_lost_graphics_context_is_reported_and_recovers(desktop, computed_url):
    desktop.open(computed_url)
    page = desktop.page
    page.evaluate("() => { window.__lose = document.querySelector('.geo-canvas').getContext('webgl2').getExtension('WEBGL_lose_context'); window.__lose.loseContext(); }")
    page.wait_for_function("() => document.querySelector('#geoviewer').dataset.renderer === 'lost'", timeout=5000)
    assert "graphics context was lost" in page.inner_text(".geo-notice")
    page.evaluate("window.__lose.restoreContext()")
    page.wait_for_function("() => document.querySelector('#geoviewer').dataset.renderer === 'ready'", timeout=5000)
    frames = int(desktop.attr("frames"))
    desktop.press("Orbit camera left")
    assert int(desktop.attr("frames")) > frames
    desktop.problems[:] = [p for p in desktop.problems if "WebGL" not in p and "context" not in p.lower()]


@pytest.mark.parametrize("count", [1, 12, 40, 120])
def test_arbitrary_encounter_sizes_stay_responsive_and_readable(desktop, computed_url, count):
    desktop.open(computed_url, start=False)
    page = desktop.page
    result = page.evaluate("""async (count) => {
      const { mountGeoViewer } = await import('/static/geoviewer/viewer.mjs');
      const viewer = mountGeoViewer(document);
      const states = ['MELEE_IN_REACH', 'MISSILE_CLEAR', 'MISSILE_BLOCKED', 'OUT_OF_RANGE', 'UNKNOWN_RANGE', 'UNKNOWN_LOS'];
      const party = Math.max(1, Math.round(count * 0.35)), foes = Math.max(1, count - party);
      const combatants = [];
      for (let i = 0; i < party; i++) combatants.push({ actor_id: `pc-${i}`, name: `Hero ${i + 1}`, role: i % 5 === 4 ? 'ALLIED_NPC' : 'PLAYER_CHARACTER', status: 'ACTIVE',
        position: { x_ft: (i % 4) * 5, y_ft: Math.floor(i / 4) * 5, z_ft: 0 }, counter: null,
        details: { race: 'Human', character_class: 'Fighter', level: 3, hp_current: 12, hp_max: 14, armor_class: 4, weapon: 'Sword', weapon_mode: 'MELEE', conditions: [] } });
      for (let i = 0; i < foes; i++) combatants.push({ actor_id: `orc-${i}`, name: `Orc ${i + 1}`, role: 'HOSTILE', status: 'ACTIVE',
        position: { x_ft: 40 + (i % 6) * 5, y_ft: Math.floor(i / 6) * 5, z_ft: i % 7 === 0 ? 10 : 0 }, counter: null, details: null });
      const relations = combatants.filter((c) => c.role !== 'HOSTILE').map((c, k) => ({ actor_id: c.actor_id,
        targets: combatants.filter((f) => f.role === 'HOSTILE').map((f, j) => ({ actor_id: f.actor_id,
          distance_ft: Math.hypot(f.position.x_ft - c.position.x_ft, f.position.y_ft - c.position.y_ft), los: 'CLEAR', state: states[(k + j) % states.length] })) }));
      viewer.update({ geoviewer: { contract: 'aidm.geoviewer.v1', encounter_id: 'scale', state_version: 1, graph_snapshot_version: 1, status: 'AVAILABLE',
        round: 1, provenance: 'SYNTHETIC_COMPUTED_TEST', distance_basis: 'COMPUTED_GEOMETRY', combatants, relations } });
      await new Promise((r) => setTimeout(r, 900));
      viewer.select('pc-0');
      await new Promise((r) => setTimeout(r, 200));
      const t0 = performance.now();
      for (let i = 0; i < 20; i++) viewer.redraw();
      const drawMs = (performance.now() - t0) / 20;
      const rects = [...document.querySelectorAll('.geo-label:not(.is-hidden)')].map((n) => n.getBoundingClientRect());
      let overlaps = 0;
      for (let i = 0; i < rects.length; i++) for (let j = i + 1; j < rects.length; j++) {
        const a = rects[i], b = rects[j];
        if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1) overlaps++;
      }
      return { picks: document.querySelectorAll('.geo-pick').length, labels: document.querySelectorAll('.geo-label').length, shown: rects.length,
        overlaps, drawMs, renderer: document.querySelector('#geoviewer').dataset.renderer, selectedLines: document.querySelectorAll('.geo-line').length, foes };
    }""", count)
    assert result["picks"] == result["labels"] == max(1, round(count * 0.35)) + result["foes"]
    assert result["renderer"] == "ready"
    assert result["overlaps"] == 0, "no two visible names overlap"
    assert result["shown"] >= 1
    assert result["selectedLines"] == result["foes"], "one line per visible enemy for the selected combatant"
    assert result["drawMs"] < 250, f"{result['drawMs']:.1f} ms per frame (software WebGL)"


def test_combat014_immediate_weapon_switch_repaints_without_round_or_reload(desktop):
    """Reproduce ESTER's S25 selected-PC HOLD then Party equip sequence in Chromium."""
    from aidm.combat.test.test_immediate_weapon_switch import (
        misrouted_switch, switch, immutable_mechanics, detail, relationships,
    )
    from aidm.combat.test.test_sensible_intentions import reviewed, row, proposal, dm_action, update
    from aidm.combat.test.test_read_only_queries import Transport as DMTransport

    words = "Alho switches to her Shortbow"
    back = "Alho switches to her Flail"
    hold = row("sho-rembo", None, action="HOLD", approach=False)
    dm = DMTransport([
        dm_action(update("sho-rembo", "Hold position.")),
        misrouted_switch(words), switch(words, "Shortbow"),
        misrouted_switch(back, "Flail", "flail"), switch(back, "Flail", "flail"),
    ])
    app, svc, fixture, planning, dice, _ = reviewed([proposal(hold)], dm)

    with LiveServer(app) as server:
        desktop.open(server.url, start=False)
        page = desktop.page
        page.click("#battle-select")
        page.select_option("#battle-fixture", fixture.fixture_id)
        page.click("#combat-start")
        page.wait_for_function(READY, timeout=TIMEOUT_MS)
        page.wait_for_function("() => !document.querySelector('#send-button').disabled", timeout=TIMEOUT_MS)
        page.select_option("#active-speaker", "sho-rembo")

        def say(utterance):
            page.fill("#player-message", utterance)
            with page.expect_response("**/api/turn", timeout=TIMEOUT_MS) as reply:
                page.click("#send-button")
            body = reply.value.json()
            assert body["status"] == "NEEDS_PLAYER_INPUT", body
            v = body["combat"]
            page.wait_for_function(
                "(v) => document.querySelector('#geoviewer').dataset.stateVersion === String(v)"
                " && !document.querySelector('#send-button').disabled",
                arg=v["state_version"], timeout=TIMEOUT_MS)
            assert v["current_round"] == 1 and v["phase_label"] == "PRE_INITIATIVE"
            return v

        initial = say("Hold position.")
        active = next(iter(svc._sessions.values()))
        engine = active.engine
        assert active.round_draft == (hold,)
        mechanics = immutable_mechanics(engine, dice)
        page.select_option("#active-speaker", "")
        # The accessible roster is visually hidden while the 3D viewer is active.
        # Use the same visible counter interaction as a player.
        desktop.click_counter("alho")
        assert desktop.attr("selected") == "alho"
        if page.get_attribute(".geo-card-toggle", "aria-expanded") == "false":
            page.click(".geo-card-toggle")
        page.wait_for_function("() => document.querySelector('.geo-card').innerText.includes('Flail')")
        assert detail(initial, "alho")["weapon"] == "Flail"
        before = desktop.lines()
        assert before

        bow = say(words)
        page.wait_for_function("() => document.querySelector('.geo-card').innerText.includes('Shortbow')")
        assert bow["state_version"] > initial["state_version"]
        assert desktop.attr("selected") == "alho"
        assert detail(bow, "alho")["weapon"] == "Shortbow"
        assert engine._wielded_refs["alho"] == "shortbow"
        assert relationships(bow, "alho") != relationships(initial, "alho")
        page.wait_for_function(
            "(old) => [...document.querySelectorAll('.geo-line')].some(g => "
            "old.some(r => r.target === g.dataset.target && "
            "r.colour !== g.querySelector('.geo-line-main').getAttribute('stroke')))",
            arg=before, timeout=TIMEOUT_MS)
        assert immutable_mechanics(engine, dice) == mechanics
        assert active.round_draft == (hold,) and len(planning.calls) == 1

        flail = say(back)
        page.wait_for_function("() => document.querySelector('.geo-card').innerText.includes('Flail')")
        assert flail["state_version"] > bow["state_version"]
        assert desktop.attr("selected") == "alho"
        assert detail(flail, "alho")["weapon"] == "Flail"
        assert engine._wielded_refs["alho"] == "flail"
        assert relationships(flail, "alho") == relationships(initial, "alho")
        page.wait_for_function(
            "(old) => [...document.querySelectorAll('.geo-line')].length === old.length && "
            "[...document.querySelectorAll('.geo-line')].every(g => old.some(r => "
            "r.target === g.dataset.target && r.state === g.dataset.state && "
            "r.colour === g.querySelector('.geo-line-main').getAttribute('stroke')))",
            arg=before, timeout=TIMEOUT_MS)
        assert immutable_mechanics(engine, dice) == mechanics
        assert active.round_draft == (hold,) and len(planning.calls) == 1
        assert len(dm.calls) == 5
        assert all("WEAPON_CHOICE_DISPOSITION_REQUIRED" in json.dumps(dm.calls[n]) for n in (2, 4))


def test_combat014_lit_stock_s25_browser_refusal_drop_and_switch(desktop):
    """Replay the second live UAT trace with the authoritative carried lantern."""
    from aidm.combat.test.test_immediate_weapon_switch import (
        lit_stock_s25_recovery, immutable_mechanics, detail, relationships, events,
    )

    app, svc, fixture, planning, dice, dm, hold, words, drop, back = lit_stock_s25_recovery()
    with LiveServer(app) as server:
        desktop.open(server.url, start=False)
        page = desktop.page
        page.click("#battle-select")
        page.select_option("#battle-fixture", fixture.fixture_id)
        page.click("#combat-start")
        page.wait_for_function(READY, timeout=TIMEOUT_MS)
        page.wait_for_function("() => !document.querySelector('#send-button').disabled", timeout=TIMEOUT_MS)
        page.select_option("#active-speaker", "sho-rembo")

        def say(utterance):
            page.fill("#player-message", utterance)
            with page.expect_response("**/api/turn", timeout=TIMEOUT_MS) as reply:
                page.click("#send-button")
            body = reply.value.json()
            assert body["status"] == "NEEDS_PLAYER_INPUT", body
            v = body["combat"]
            page.wait_for_function(
                "(v) => document.querySelector('#geoviewer').dataset.stateVersion === String(v)"
                " && !document.querySelector('#send-button').disabled",
                arg=v["state_version"], timeout=TIMEOUT_MS)
            assert v["current_round"] == 1 and v["phase_label"] == "PRE_INITIATIVE"
            return body

        def weapon(name):
            # Exact equipment row, not the ammo row (which also names the bow).
            page.wait_for_function(
                "(name) => [...document.querySelectorAll('.geo-card-rows dt')].some(t => "
                "t.textContent === 'Weapon' && t.nextElementSibling.textContent === name "
                "&& t.nextElementSibling.getClientRects().length > 0)",
                arg=name, timeout=TIMEOUT_MS)

        initial = say("Hold position")["combat"]
        active = next(iter(svc._sessions.values()))
        engine = active.engine
        assert active.round_draft == (hold,)
        mechanics = immutable_mechanics(engine, dice)
        light = engine.lighting_state(scope="player")
        page.select_option("#active-speaker", "")
        desktop.click_counter("alho")
        assert desktop.attr("selected") == "alho"
        if page.get_attribute(".geo-card-toggle", "aria-expanded") == "false":
            page.click(".geo-card-toggle")
        weapon("Flail")
        before = desktop.lines()
        assert before
        rejected = say(words)
        assert "needs both hands" in rejected["message"] and "Lantern" in rejected["message"]
        assert rejected["combat"]["state_version"] == initial["state_version"]
        weapon("Flail")
        assert desktop.lines() == before
        assert engine.lighting_state(scope="player") == light
        assert immutable_mechanics(engine, dice) == mechanics
        assert active.round_draft == (hold,) and not events(engine, "WEAPON_EQUIPPED")

        dropped = say(drop)["combat"]
        weapon("Flail")
        page.wait_for_function(
            "() => document.querySelector('.geo-light-flame')?.dataset.grounded === 'true'",
            timeout=TIMEOUT_MS)
        assert engine.weapon_hands_facts("alho", "shortbow")["fits_now"]
        assert not engine.light_action_spent("alho")
        assert active.round_draft == (hold,)
        assert immutable_mechanics(engine, dice) == mechanics
        before = desktop.lines()
        assert before
        planned = len(planning.calls)

        bow = say(words)["combat"]
        weapon("Shortbow")
        assert bow["state_version"] > dropped["state_version"]
        assert detail(bow, "alho")["weapon"] == "Shortbow"
        assert relationships(bow, "alho") != relationships(dropped, "alho")
        assert desktop.attr("selected") == "alho"
        page.wait_for_function(
            "(old) => [...document.querySelectorAll('.geo-line')].some(g => "
            "old.some(r => r.target === g.dataset.target && "
            "r.colour !== g.querySelector('.geo-line-main').getAttribute('stroke')))",
            arg=before, timeout=TIMEOUT_MS)

        flail = say(back)["combat"]
        weapon("Flail")
        assert flail["state_version"] > bow["state_version"]
        assert detail(flail, "alho")["weapon"] == "Flail"
        assert desktop.attr("selected") == "alho"
        assert relationships(flail, "alho") == relationships(dropped, "alho")
        page.wait_for_function(
            "(old) => [...document.querySelectorAll('.geo-line')].length === old.length && "
            "[...document.querySelectorAll('.geo-line')].every(g => old.some(r => "
            "r.target === g.dataset.target && r.state === g.dataset.state && "
            "r.colour === g.querySelector('.geo-line-main').getAttribute('stroke')))",
            arg=before, timeout=TIMEOUT_MS)
        assert immutable_mechanics(engine, dice) == mechanics
        assert active.round_draft == (hold,) and len(planning.calls) == planned
        assert len(dm.calls) == 5 and len(events(engine, "WEAPON_EQUIPPED")) == 2
