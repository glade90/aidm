"""AIDM-DES-018.2.3 — the lit S25 battlefield on an Android-size screen, played by typing (25 Dec UAT, defect 2).

Purpose: The owner's phone showed bright ground in the dark. These tests play the integrated battle (not the lighting
         lab) and read the painted pixels of the battlefield canvas alone, with the SVG overlay and labels hidden, so
         they pass only when the 3D floor itself is dark or lit. The lit edge is measured one foot either side of the
         exact rule radius, in the top-down and the isometric view.
Usage:   python -m pytest aidm/web/test/test_battlefield_lighting_browser.py -q
         Optional: AIDM_TEST_BROWSER, AIDM_TEST_SCREENSHOTS as in test_lighting_lab_browser.py.
Limits:  An emulated phone uses this computer's graphics, not a phone's. Skipped where no browser is installed (CI).
"""
from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
pytest.importorskip("uvicorn")

from aidm.illumination.test.s25_live_rig import LANTERN, app_for, light, order  # noqa: E402
from aidm.web.test.test_geoviewer_browser import READY, TIMEOUT_MS, LiveServer, decode_png  # noqa: E402
from aidm.web.test.test_lighting_lab_browser import (LabSession, attrs, browser, playwright_driver, settled,  # noqa: E402,F401
                                                     shot)

PHONE = dict(viewport={"width": 412, "height": 915}, device_scale_factor=2, is_mobile=True, has_touch=True)
HOLD = "Sho-Rembo holds position."


@pytest.fixture()
def phone(browser):  # noqa: F811
    session = LabSession(browser, **PHONE)
    yield session
    session.close()


def begin(session, url):
    page = session.page
    page.goto(url)
    page.click("#battle-select")
    page.select_option("#battle-fixture", "reviewed-movement-v1")
    page.click("#combat-start")
    page.wait_for_function(READY, timeout=TIMEOUT_MS)
    page.wait_for_timeout(250)
    return page


def say(session, words):
    session.page.fill("#player-message", words)
    with session.page.expect_response("**/api/turn", timeout=TIMEOUT_MS) as reply:
        session.page.click("#send-button")
    version = str(reply.value.json()["combat"]["state_version"])
    settled(session, "document.querySelector('#geoviewer').dataset.stateVersion === arg.v"
                     " && !document.querySelector('#send-button').disabled", v=version)


def view(session, name):
    session.page.evaluate("(n) => [...document.querySelectorAll('#geoviewer button')]"
                          ".find((b) => b.textContent.trim() === n).click()", name)
    session.page.wait_for_timeout(200)


def ground(session, points):
    """Mean brightness (0-255) and warmth (red minus blue) of the canvas alone at AIDM floor points."""
    page = session.page
    page.query_selector(".geo-canvas").scroll_into_view_if_needed()
    spots = page.evaluate("""async (points) => {
        const Cam = await import('/static/geoviewer/camera.mjs');
        const saved = JSON.parse(document.querySelector('#geoviewer').dataset.camera);
        const cam = { ...Cam.createCamera(), yaw: saved.yawDeg * Cam.DEG, pitch: saved.pitchDeg * Cam.DEG,
                      viewHeightFt: saved.viewHeightFt, target: saved.target };
        const box = document.querySelector('.geo-canvas').getBoundingClientRect();
        return points.map(([x, y]) => { const p = Cam.project(cam, { width: box.width, height: box.height }, { x, y, z: 0 });
                                        return [p.x, p.y, p.x > 3 && p.y > 3 && p.x < box.width - 3 && p.y < box.height - 3]; }); }""", points)
    toggle = "(v) => { for (const n of document.querySelectorAll('.geo-overlay, .geo-labels')) n.style.visibility = v; }"
    page.evaluate(toggle, "hidden")
    width, height, bpp, rows = decode_png(page.query_selector(".geo-canvas").screenshot())
    pixel = lambda px, py: rows[min(height - 1, py)][min(width - 1, px) * bpp:][:3]
    page.evaluate(toggle, "")
    scale, found = PHONE["device_scale_factor"], []
    for x, y, inside in spots:
        if not inside:
            found.append(None)
            continue
        near = [pixel(int(x * scale) + i, int(y * scale) + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]
        found.append((sum(sum(p) for p in near) / 27, sum(p[0] - p[2] for p in near) / 9))
    return found


def around(centre, radius):
    from math import cos, pi, sin
    return [(centre[0] + radius * cos(i * pi / 12), centre[1] + radius * sin(i * pi / 12)) for i in range(24)]


def source_point(service):
    engine = service._sessions[next(iter(service._sessions))].engine
    (row,) = [s for s in engine.lighting_state(scope="authority")["sources"] if s["source_id"] == LANTERN]
    return tuple(row["point_ft"])[:2]


def assert_dark(session):
    for name in ("Top-down", "Isometric"):
        view(session, name)
        seen = [v for v in ground(session, [(x, y) for x in range(-20, 60, 5) for y in range(-20, 60, 5)]) if v]
        plain = sorted(v[0] for v in seen)[: int(len(seen) * 0.9)]          # a counter or ring may cover a few points
        assert len(seen) > 30 and max(plain) < 70, f"{name}: unlit ground must be dark, brightest {max(plain):.0f} of 255"


def assert_lit(session, centre, radius=30):
    for name in ("Top-down", "Isometric"):
        view(session, name)
        inner, outer = ground(session, around(centre, radius - 1)), ground(session, around(centre, radius + 1))
        pairs = [(a, b) for a, b in zip(inner, outer) if a and b]
        crisp = [a[0] > 130 and b[0] < 70 for a, b in pairs]
        assert len(pairs) >= 4 and sum(crisp) >= len(pairs) - 2, f"{name}: the light must end at {radius} ft: {pairs}"
        near = [v for v in ground(session, around(centre, 7)) if v]
        rim = [a for a, _ in pairs if a[0] > 130]
        warmth = lambda rows: sorted(v[1] for v in rows)[len(rows) // 2]
        assert warmth(near) > warmth(rim) + 15, f"{name}: the glow is warm and strongest near the flame"


def test_the_integrated_battlefield_follows_the_lantern_on_a_phone(phone):
    out, relight = "Alho extinguishes her lantern.", "Alho lights her lantern."
    drop, pick, attack = "Alho drops the lantern.", "Alho picks up the lantern.", "Alho attacks Goblin 1."
    app, service, _, planner = app_for([
        light("EXTINGUISH", out), order("sho-rembo", HOLD), light("IGNITE", relight), order("sho-rembo", HOLD),
        light("DROP", drop), light("PICK_UP", pick), order("sho-rembo", HOLD),
        order("alho", attack, ordinary_attack=True, target_id="b1-s25-goblin-01"), order("sho-rembo", HOLD)],
        attacks={})
    with LiveServer(app) as server:
        page = begin(phone, server.url)
        lights = lambda: attrs(phone)["lights"]
        shown = lambda: page.locator(".geo-pick").count()
        assert page.locator(".geo-illumination").get_attribute("data-floor") == "webgl"
        start = source_point(service)
        assert lights() == "1" and shown() == 5, "three party members and the two goblins inside the lantern"
        assert_lit(phone, start)
        shot(phone, "s25_phone_lit")

        say(phone, out)
        assert lights() == "0" and shown() == 3, "only the party remains visible"
        assert_dark(phone)
        shot(phone, "s25_phone_dark")
        say(phone, HOLD)

        say(phone, relight)
        assert lights() == "1"
        assert_lit(phone, source_point(service))
        say(phone, HOLD)

        say(phone, drop)
        assert page.locator(".geo-light-flame").get_attribute("data-grounded") == "true"
        assert_lit(phone, source_point(service))
        say(phone, pick)
        assert page.locator(".geo-light-flame").get_attribute("data-grounded") == "false"
        assert "What should Alho" not in page.locator("body").inner_text()
        say(phone, HOLD)

        planner.attacks["alho"] = "b1-s25-goblin-01"
        say(phone, attack)
        say(phone, HOLD)
        moved = source_point(service)
        assert abs(moved[0] - start[0]) + abs(moved[1] - start[1]) > 5, "Alho carried the lantern forward"
        view(phone, "Reset")
        assert_lit(phone, moved)
        shot(phone, "s25_phone_moved")
    assert phone.problems == []


def test_a_phone_that_cannot_compile_the_floor_light_falls_back_to_the_dark_sheet(phone):
    """The ground must never be shown bright because of a graphics fault."""
    phone.context.add_init_script("""{
        const original = WebGL2RenderingContext.prototype.shaderSource;
        WebGL2RenderingContext.prototype.shaderSource = function (shader, text) {
            return original.call(this, shader, text.includes('uNight') ? 'broken' : text); }; }""")
    app, *_ = app_for([])
    with LiveServer(app) as server:
        page = begin(phone, server.url)
        page.wait_for_function("() => document.querySelector('.geo-illumination').dataset.floor === 'overlay'", timeout=TIMEOUT_MS)
        assert page.locator(".geo-darkness").get_attribute("display") is None
        assert page.locator(".geo-lit-hole").count() == 1
