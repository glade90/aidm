"""AIDM-DES-018.2.3 — Illumination GeoGraph and lighting lab in a real browser (Chromium via Playwright, offline app).

Purpose: Prove what only a browser can for the lighting story: the dark scene and the warm / pale lights actually paint,
         the exact radii reach the page, a referee control changes the engine and the GeoGraph follows on the next
         authoritative version, the camera is left alone by that update, hidden opponents are absent from the
         player-facing page data, and the lab panel obeys the app's Content-Security-Policy.
Usage:   python -m pip install playwright && python -m playwright install chromium
         python -m pytest aidm/web/test/test_lighting_lab_browser.py -q
         Optional: AIDM_TEST_BROWSER=/usr/bin/google-chrome   use an installed Chrome/Chromium instead of Playwright's
                   AIDM_TEST_SCREENSHOTS=/some/dir            keep a picture of each checked state for UAT evidence
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial browser tests.

Skipped, not failed, when Playwright or a browser is not installed (the canonical CI image ships none). The same
behaviour is covered offline by aidm/web/test/geoviewer_illumination.test.mjs and lighting_lab.test.mjs.
The app is the real FastAPI app with the host-owned lab switch on and a scripted offline planner: no model, no key.
"""
from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
pytest.importorskip("uvicorn")

from aidm.combat.live_policy import OpenAIResponsesPolicy  # noqa: E402
from aidm.combat.round_agent import CombatRoundAgent  # noqa: E402
from aidm.combat.test.test_combat_session import FakeLogger  # noqa: E402
from aidm.combat.test.test_target_reassessment import OfferedOptionsTransport  # noqa: E402
from aidm.config import load_config  # noqa: E402
from aidm.web import create_chat_app  # noqa: E402
from aidm.web.test.test_geoviewer_browser import READY, TIMEOUT_MS, LiveServer, Session  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
RIM = "lighting-lab-torch-rim-and-hands"
MAGIC = "lighting-lab-magic-and-daylight"
TIME = "lighting-lab-time-fuel-and-sources"
SOFTWARE_WEBGL = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
SHOTS = os.environ.get("AIDM_TEST_SCREENSHOTS")


def build_lab_app():
    managed = CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(
        api_key="test-only", model="configured-test-model", transport=OfferedOptionsTransport()))
    settings = load_config(environ={"AIDM_MODE": "test", "AIDM_LIGHTING_LAB": "1", "AIDM_REQUEST_TIMEOUT_SECONDS": "10"},
                           dotenv_path="/definitely/nonexistent/.env")
    return create_chat_app(settings=settings, logger=FakeLogger(), intent_policy=managed)


def build_demo_app():
    """The offline demo launcher's app: the four labs, scripted dice and a scripted planner that can carry a light."""
    spec = importlib.util.spec_from_file_location("illumination_demo", REPO / "scripts" / "illumination_demo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.create_demo_app()


@pytest.fixture(scope="module")
def lab_url():
    with LiveServer(build_lab_app()) as server:
        yield server.url


@pytest.fixture(scope="module")
def demo_url():
    with LiveServer(build_demo_app()) as server:
        yield server.url


@pytest.fixture(scope="module")
def playwright_driver():
    with sync_api.sync_playwright() as driver:
        yield driver


@pytest.fixture(scope="module")
def browser(playwright_driver):
    executable = os.environ.get("AIDM_TEST_BROWSER") or None
    try:
        instance = playwright_driver.chromium.launch(executable_path=executable, args=SOFTWARE_WEBGL if executable else [])
    except Exception as error:                                       # browser binary not installed
        pytest.skip(f"Chromium is not available: {error}")
    yield instance
    instance.close()


class LabSession(Session):
    """The shared session, plus: this test server has no favicon, and an installed Chrome (unlike Playwright's own
    headless build) asks for one. An empty answer keeps that browser difference out of the error capture."""

    def __init__(self, browser, **context_options):
        super().__init__(browser, **context_options)
        self.context.route("**/favicon.ico", lambda route: route.fulfill(status=204, body=""))


@pytest.fixture()
def desktop(browser):
    session = LabSession(browser, viewport={"width": 1440, "height": 900})
    yield session
    session.close()


def start_lab(session: Session, url: str, fixture_id: str) -> Session:
    session.page.goto(url)
    session.page.click("#battle-select")                       # the selector is collapsed until asked for
    session.page.select_option("#battle-fixture", fixture_id)
    session.page.click("#combat-start")
    session.page.wait_for_function(READY, timeout=TIMEOUT_MS)
    session.page.wait_for_function(
        "() => { const p = document.querySelector('#lighting-lab'); return p && !p.hidden"
        " && document.querySelector('#lab-body table.lab-sources') !== null; }", timeout=TIMEOUT_MS)
    session.page.wait_for_timeout(250)
    return session


def shot(session: Session, name: str) -> None:
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        session.page.screenshot(path=str(Path(SHOTS) / f"{name}.png"))


def settled(session: Session, expression: str, **arg):
    """Wait for a condition evaluated in the page (always a function, never a bare expression: the page forbids eval)."""
    session.page.wait_for_function(f"(arg) => {{ return {expression}; }}", arg=arg or None, timeout=TIMEOUT_MS)
    session.page.wait_for_timeout(120)


def attrs(session: Session) -> dict:
    return session.page.evaluate("() => ({ ...document.querySelector('#geoviewer').dataset })")


def rims(session: Session) -> list[dict]:
    return session.page.evaluate(
        "() => [...document.querySelectorAll('.geo-light-rim')].map((n) => ({ id: n.dataset.sourceId,"
        " emission: n.dataset.emission, radius: Number(n.dataset.radiusFt), stroke: n.getAttribute('stroke') }))")


def flames(session: Session) -> list[dict]:
    return session.page.evaluate(
        "() => [...document.querySelectorAll('.geo-light-flame')].map((n) => ({ id: n.dataset.sourceId,"
        " emission: n.dataset.emission, grounded: n.dataset.grounded, shape: n.firstElementChild.getAttribute('d') }))")


def pickable(session: Session) -> list[str]:
    return session.page.evaluate("() => [...document.querySelectorAll('.geo-pick')].map((n) => n.dataset.actorId).sort()")


def press_lab(session: Session, text: str) -> None:
    session.page.locator("#lab-body button.lab-btn", has_text=re.compile(text)).first.click()


def waits_for_next_version(session: Session) -> int:
    return int(attrs(session)["stateVersion"])


def test_lab_1_paints_a_dark_scene_with_an_exact_amber_rim_and_follows_the_engine_without_touching_the_camera(desktop, lab_url):
    session = start_lab(desktop, lab_url, RIM)
    page = session.page
    state = attrs(session)
    assert state["illumination"] == "darkness" and state["lights"] == "1"
    assert page.locator(".geo-illumination").get_attribute("data-floor") == "webgl", "the 3D floor carries the darkness"
    carried = [r for r in rims(session) if r["id"] == "t1"]
    assert [(r["emission"], r["radius"]) for r in carried] == [("PHYSICAL", 30)], "the exact rule radius reaches the page"
    assert [f["grounded"] for f in flames(session) if f["id"] == "t1"] == ["false"], "the carried torch shows a flame mark"
    assert "wild-2" not in pickable(session), "the opponent beyond 30 ft is absent from the player-facing page data"
    assert {"wild-0", "wild-1"} <= set(pickable(session)), "opponents inside the rim (8 ft and exactly 30 ft) are present"
    assert page.locator(".geo-label", has_text="Creature 3").count() == 0
    assert "Creature 3" not in page.locator("#combat-events").inner_text()
    shot(session, "lab1_lit")

    session.press("Zoom in", 2)
    session.press("Orbit camera left")
    before = session.camera()
    rim_before = page.evaluate("() => document.querySelector('.geo-light-rim[data-source-id=\"t1\"]').getAttribute('d')")

    version = waits_for_next_version(session)                       # 1. put the torch down (free at the declaration boundary)
    press_lab(session, "Drop Torch")
    settled(session, "Number(document.querySelector('#geoviewer').dataset.stateVersion) > arg.v", v=version)
    assert [f["grounded"] for f in flames(session) if f["id"] == "t1"] == ["true"], "the dropped torch is shown on the ground"
    rim_after = page.evaluate("() => document.querySelector('.geo-light-rim[data-source-id=\"t1\"]').getAttribute('d')")
    assert rim_after == rim_before, "a dropped torch keeps lighting exactly the same ground"
    assert {"wild-0", "wild-1"} <= set(pickable(session)) and "wild-2" not in pickable(session)
    shot(session, "lab1_dropped")

    version = waits_for_next_version(session)                       # 2. someone puts it out
    press_lab(session, "Extinguish")
    settled(session, "Number(document.querySelector('#geoviewer').dataset.stateVersion) > arg.v", v=version)
    assert rims(session) == [] and flames(session) == [] and attrs(session)["lights"] == "0"
    assert not {"wild-0", "wild-1", "wild-2"} & set(pickable(session)), "nobody can see anything in the dark"
    assert page.locator("#lab-status").inner_text() != ""
    shot(session, "lab1_extinguished")

    version = waits_for_next_version(session)                       # 3. another explorer lights a torch lying elsewhere
    press_lab(session, "Ignite Spare torch A")
    settled(session, "Number(document.querySelector('#geoviewer').dataset.stateVersion) > arg.v", v=version)
    assert [(r["id"], r["emission"], r["radius"]) for r in rims(session)] == [("spare-a", "PHYSICAL", 30)]
    assert [(f["id"], f["grounded"]) for f in flames(session)] == [("spare-a", "true")]
    assert {"wild-0", "wild-1"} <= set(pickable(session)), "30.0 ft and 8 ft from that torch: both inside its rim"
    assert "wild-2" not in pickable(session), "still dark where it stands"
    shot(session, "lab1_other_torch")
    assert session.camera() == before, "no lighting update moved the camera"


def test_lab_2_draws_magical_light_pale_and_half_the_size_of_a_torch_and_daylight_removes_the_darkness(desktop, lab_url):
    session = start_lab(desktop, lab_url, MAGIC)
    page = session.page
    by_id = {r["id"]: r for r in rims(session)}
    assert (by_id["s1"]["emission"], by_id["s1"]["radius"]) == ("MAGICAL", 15), "the Light spell is a 15 ft radius, not 30"
    assert (by_id["t1"]["emission"], by_id["t1"]["radius"]) == ("PHYSICAL", 30)
    assert by_id["s1"]["stroke"] != by_id["t1"]["stroke"], "magical light is visibly distinct from physical light"
    marks = {f["id"]: f for f in flames(session)}
    assert marks["s1"]["shape"] != marks["t1"]["shape"], "the magical source uses its own mark"
    assert "wild-1" not in pickable(session), "the opponent 15.0078 ft from the spell is not visible"
    shot(session, "lab2_magic")

    camera = session.camera()
    press_lab(session, "^Daylight$")
    settled(session, "document.querySelector('#geoviewer').dataset.illumination === 'daylight'")
    assert page.locator(".geo-illumination").get_attribute("data-floor") == "none", "no darkness of any kind in daylight"
    assert "wild-1" in pickable(session), "in daylight the same opponent is simply visible"
    assert session.camera() == camera
    shot(session, "lab2_daylight")

    press_lab(session, "^Darkness$")
    settled(session, "document.querySelector('#geoviewer').dataset.illumination === 'darkness'")
    assert "wild-1" not in pickable(session) and session.camera() == camera


def test_the_lab_panel_reports_a_clean_leak_audit_and_the_lighting_layer_stays_cheap(desktop, lab_url):
    session = start_lab(desktop, lab_url, RIM)
    page = session.page
    assert "CLEAN" in page.locator(".lab-audit").inner_text().upper()
    for text in ("Extinguish", "Ignite"):
        before = int(attrs(session)["stateVersion"])
        press_lab(session, text)
        settled(session, "Number(document.querySelector('#geoviewer').dataset.stateVersion) > arg.v", v=before)
    cost = attrs(session)
    draws, last, worst = int(cost["lightDraws"]), float(cost["lightMs"]), float(cost["lightMaxMs"])
    assert draws >= 3 and worst < 1000, f"the lighting layer redraws cheaply: {draws} draws, worst {worst} ms, last {last} ms"
    print(f"\nPERF lighting layer: draws={draws} last={last} ms worst={worst} ms (software WebGL, 1440x900)")
    assert "CLEAN" in page.locator(".lab-audit").inner_text().upper()


def test_the_tall_lab_panel_is_never_clipped_in_the_multi_column_layout_and_the_mode_control_is_on_screen(desktop, lab_url):
    """BON's UAT defect: at desktop width the panel shrank to the column's height and its lower tables were cut off."""
    session = start_lab(desktop, lab_url, TIME)
    page = session.page
    measured = page.evaluate("""() => {
        const panel = document.querySelector('#lighting-lab'), column = panel.closest('.geo-column');
        return { clipped: panel.scrollHeight > panel.clientHeight + 1, panelHeight: panel.clientHeight,
                 bodyHeight: document.querySelector('#lab-body').scrollHeight, columnScrolls: column.scrollHeight > column.clientHeight,
                 columns: getComputedStyle(document.querySelector('.app-layout')).flexDirection }; }""")
    assert measured["columns"] == "row", "this test must run in the multi-column layout"
    assert measured["clipped"] is False and measured["panelHeight"] >= measured["bodyHeight"], measured
    assert measured["columnScrolls"] is True, "the column, not the panel, scrolls"
    reach = page.evaluate("""() => {
        const column = document.querySelector('#lighting-lab').closest('.geo-column');
        const last = document.querySelector('#lab-body .lab-deferred');
        last.scrollIntoView({ block: 'end' });
        const c = column.getBoundingClientRect(), r = last.getBoundingClientRect();
        return { top: r.top >= c.top - 1, bottom: r.bottom <= c.bottom + 1 }; }""")
    assert reach == {"top": True, "bottom": True}, "the last element of the panel can be scrolled into view"
    page.locator("#lab-body .lab-mode").scroll_into_view_if_needed()
    assert [b.inner_text() for b in page.locator("#lab-body .lab-mode button").all()] == ["Exploration", "Encounter", "Combat"]
    shot(session, "lab-panel-multicolumn")


def positions(session: Session) -> dict:
    """On-screen centres (px) of every light's rim and every counter, from the page's own geometry."""
    return session.page.evaluate("""() => {
        const centre = (n) => { const r = n.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; };
        const rims = {}; const counters = {};
        for (const n of document.querySelectorAll('.geo-light-rim')) rims[n.dataset.sourceId] = centre(n);
        for (const n of document.querySelectorAll('.geo-pick')) counters[n.dataset.actorId] = centre(n);
        return { rims, counters }; }""")


def test_a_scripted_round_carries_the_lit_lantern_across_the_floor_and_leaves_the_other_lights_where_they_were(desktop, demo_url):
    session = start_lab(desktop, demo_url, TIME)
    page = session.page
    before = positions(session)
    assert set(before["rims"]) == {"short", "lantern", "ground-torch"}
    gap_before = [a - b for a, b in zip(before["rims"]["lantern"], before["counters"]["exp-1"])]
    version = int(attrs(session)["stateVersion"])
    camera = session.camera()
    page.fill("#player-message", "Everyone fights what they can.")
    page.click("#send-button")
    settled(session, "Number(document.querySelector('#geoviewer').dataset.stateVersion) > arg.v", v=version)
    page.wait_for_timeout(400)
    after = positions(session)
    moved = [a - b for a, b in zip(after["rims"]["lantern"], before["rims"]["lantern"])]
    assert max(abs(v) for v in moved) > 20, f"the lantern's lit area moved across the floor: {moved}"
    gap_after = [a - b for a, b in zip(after["rims"]["lantern"], after["counters"]["exp-1"])]
    assert all(abs(a - b) < 1.5 for a, b in zip(gap_before, gap_after)), "and it stays centred on the bearer"
    for stayed in ("ground-torch", "short"):
        assert all(abs(a - b) < 0.5 for a, b in zip(before["rims"][stayed], after["rims"][stayed])), f"{stayed} did not move"
    assert session.camera() == camera, "the update left the camera alone"
    assert int(attrs(session)["lights"]) == 3
    shot(session, "lab3_lantern_carried")

def test_a_refuel_is_seen_in_the_panel_to_spend_the_spare_flask(desktop, lab_url):
    """BON's UAT02 could not observe the oil: the combatants table now carries a stock column, and a refuel moves it."""
    session = start_lab(desktop, lab_url, TIME)
    page = session.page
    read_oil = """() => {
        const table = document.querySelector('#lab-body table.lab-combatants');
        const column = [...table.querySelectorAll('th')].map((h) => h.textContent).indexOf('Oil flasks');
        return Object.fromEntries([...table.querySelectorAll('tr')].slice(1)
            .map((row) => { const cells = row.querySelectorAll('td'); return [cells[0].textContent, cells[column].textContent]; }));
    }"""
    before = page.evaluate(read_oil)
    holders = [name for name, oil in before.items() if oil == "1"]
    assert len(holders) == 1 and set(before.values()) <= {"0", "1"}, "Lab 3 holds exactly one spare flask in the party"
    press_lab(session, "Refuel")
    settled(session, "document.querySelector('#lab-body .lab-result--ok') !== null")
    after = page.evaluate(read_oil)
    assert after[holders[0]] == "0" and "1" not in after.values(), "one flask was spent and nothing was duplicated"
    assert "refuelled" in page.locator("#lab-body .lab-result").inner_text()
    shot(session, "lab3_refuelled")
