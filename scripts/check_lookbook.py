"""Offline Chromium check. Run from a clean project root with python -m scripts.check_lookbook."""
import datetime as dt
import os
import secrets
import sqlite3
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from threading import Thread
from unittest.mock import patch


def fixture(*args, **kwargs):
    from flask import request
    from app.services.weather import DailySummary, WeatherError

    case = request.args.get("fixture")
    if case == "error":
        raise WeatherError("暂时无法获取气象数据")
    today = dt.date.today()
    day = DailySummary(date=str(today), ta_mean=18, ta_max=21, ta_min=15,
                       rh=55, wind_speed=2, weather_code=1)
    if case == "hot":
        day = replace(day, ta_mean=34, ta_max=37, ta_min=31)
    weather = day.to_weather(kwargs.get("city_name") or "测试市")
    weather.today_daily = None if case == "missing" else day
    weather.yesterday_daily = replace(day, date=str(today - dt.timedelta(days=1)),
                                      ta_mean=0, ta_max=4, ta_min=-3, weather_code=71)
    weather.tomorrow_daily = replace(day, date=str(today + dt.timedelta(days=1)),
                                     ta_mean=15, weather_code=61, precip_prob=87)
    if case == "stale":
        weather.stale_seconds = 7200
    return weather


def exercise(page, base, database, output):
    errors = []
    page.set_default_timeout(10000)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("response", lambda res: errors.append(res.url)
            if res.status >= 400 and "/static/" in res.url else None)
    page.route("**/*", lambda route: route.continue_()
               if route.request.url.startswith(base + "/") else route.abort())

    def capture(name):
        page.wait_for_timeout(250)
        page.evaluate("""Promise.all([...document.querySelectorAll('.flatlay img')].map(i => i.decode()))""")
        assert page.evaluate("innerWidth === document.documentElement.scrollWidth"), name
        page.screenshot(path=output / f"{name}.png")
        page.screenshot(path=output / f"{name}-full.png", full_page=True)
        print(name, page.viewport_size, flush=True)

    def submit(selector):
        with page.expect_navigation():
            page.locator(selector).first.click()

    mobile = {"width": 390, "height": 844}
    desktop = {"width": 1360, "height": 940}
    page.set_viewport_size(desktop)
    page.goto(base + "/")
    capture("guest")
    page.set_viewport_size(mobile)
    page.click('a[href="/auth/register"]')
    capture("register")
    password = secrets.token_hex(12)
    page.fill("#username", "trialuser")
    page.fill("#password", password)
    page.fill("#password2", password)
    submit("form button[type=submit]")
    capture("empty")
    page.click('form[action$="/apply-template/full"] button')
    submit(".modal-ok")
    capture("wardrobe")
    assert page.evaluate("""async () => {
        const images = [...document.querySelectorAll('.thumbnail')];
        await Promise.all(images.map(img => {img.loading = 'eager'; return img.decode()}));
        return new Set(images.map(img => img.src)).size === 26 &&
               images.every(img => img.src.endsWith('.webp') && img.naturalWidth >= 512);
    }""")
    page.click(".wardrobe-secondary-actions summary")
    page.click(".ak-danger-row")
    assert page.is_visible(".slide-ok-handle")
    page.keyboard.press("Escape")
    assert page.is_hidden("#confirmModal")
    page.click('.tabbar a[href="/"]')
    page.click(".activity summary")
    page.click("[data-value=walking]")
    capture("walking")
    page.set_viewport_size(desktop)
    capture("desktop")
    page.evaluate("""window.originals = [...document.querySelectorAll('.flatlay img')]
        .map(node => ({node, x: node.offsetLeft, y: node.offsetTop}))""")
    page.evaluate("""() => {
        window.transitions = [];
        const animate = Element.prototype.animate;
        Element.prototype.animate = function (...args) {
            if (this.dataset.garment) transitions.push(this);
            return animate.apply(this, args);
        };
    }""")
    page.click(".alt-switch label:nth-child(2)")
    assert page.evaluate("""[...document.querySelectorAll('.flatlay img')].every(img =>
        transitions.includes(img) === !originals.some(x => x.node === img))""")
    assert page.input_value("input[name=chose_index]:checked") == "1"
    assert page.evaluate("""originals.every(({node, x, y}) => {
        const match = [...document.querySelectorAll('.flatlay img')].find(
            img => node.dataset.id === img.dataset.id && node.src === img.src);
        return !match || (match === node && x === node.offsetLeft && y === node.offsetTop);
    })""")
    capture("alternate")
    page.set_viewport_size(mobile)
    capture("alternate-mobile")
    page.click(".response summary")
    page.click("label[for=woreYes]")
    page.click("label[for=tsv_cold]")
    capture("feedback")
    submit("#fb button[type=submit]")
    assert "activity=walking" in page.url and "反馈已记录" in page.inner_text("body")
    with sqlite3.connect(database) as conn:
        assert conn.execute("select chosen_index, wore_recommended from feedback").fetchall() == [(1, 1)]
    conn.close()
    capture("result")
    page.click("#themeToggle")
    page.click("[data-value=tomorrow]")
    assert page.is_visible("html[data-theme=dark] [data-sky=rain]")
    capture("rain")
    page.set_viewport_size(desktop)
    capture("rain-desktop")
    page.set_viewport_size(mobile)
    page.click("#themeToggle")
    page.click("[data-value=yesterday]")
    assert page.is_visible("[data-sky=snow]")
    capture("snow")
    page.goto(base + "/?city=TestCity&lat=30&lon=120&day=yesterday&activity=walking")
    assert "TestCity" in page.inner_text(".loc-name")
    page.click("#locToggle")
    page.keyboard.press("Escape")
    assert page.is_hidden("#locPanel")
    for selector in [".loc-chip", "#locResetBtn"]:
        page.click("#locToggle")
        submit(selector)
        assert "TestCity" not in page.inner_text(".loc-name") and "lat=" not in page.url
        assert "activity=walking" in page.url and "day=yesterday" in page.url
    for case, text in [("hot", "34°"), ("stale", "离线数据"), ("missing", "重试"), ("error", "重试")]:
        page.goto(base + "/?fixture=" + case + "&activity=walking")
        assert text in page.inner_text("body")
        capture(case)

    page.goto(base + "/wardrobe/")
    page.click("#manual summary")
    page.select_option("#categorySelect", label="短袖T恤")
    page.fill("#nickname", "测试棉衫")
    submit('form[action$="/add"] button')
    tabs = page.locator("[role=tab]")
    tabs.first.focus()
    page.keyboard.press("ArrowRight")
    assert tabs.nth(1).get_attribute("aria-selected") == "true"
    page.keyboard.press("ArrowLeft")
    item = page.locator(".list li").filter(has_text="测试棉衫").first
    item.locator("summary").click()
    item.locator("input[name=nickname]").fill("蓝色棉衫")
    capture("edit")
    with page.expect_navigation():
        item.locator('form[action$="/rename"] button').click()
    item = page.locator(".list li").filter(has_text="蓝色棉衫").first
    with page.expect_navigation():
        item.locator('form[action$="/toggle"] button').click()
    assert "启用" in item.inner_text()
    page.set_viewport_size(desktop)
    capture("wardrobe-desktop")
    page.click('.topbar-right a[href="/auth/logout"]')
    page.click('a[href="/auth/login"]')
    page.fill("#username", "trialuser")
    page.fill("#password", password)
    submit("form button[type=submit]")
    assert page.is_visible(".user-tag")
    page.emulate_media(reduced_motion="reduce")
    page.locator(".alt-switch input").first.focus()
    page.keyboard.press("ArrowRight")
    assert page.input_value("input[name=chose_index]:checked") == "1"
    assert page.evaluate("document.getAnimations().length") == 0
    assert not errors, errors

    # Simulate a transport failure without changing files or visiting an external host.
    page.route("**/*.webp", lambda route: route.abort())
    page.reload()
    page.wait_for_function("""[...document.querySelectorAll('.flatlay img')].every(
        img => img.src.endsWith('.svg') && img.naturalWidth > 0)""")
    page.click(".alt-switch label:nth-child(2)")
    page.wait_for_function("""[...document.querySelectorAll('.flatlay img')].every(
        img => img.src.endsWith('.svg') && img.naturalWidth > 0)""")
    assert not errors, errors


def main():
    if "app" in sys.modules or "config" in sys.modules:
        raise RuntimeError("Run this check in a fresh Python process.")
    import requests
    from playwright.sync_api import sync_playwright
    from werkzeug.serving import make_server

    output = Path(tempfile.mkdtemp(prefix="lookbook-shots-"))
    print(output, flush=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        database = Path(tmp) / "web.db"
        # app.db reads DATABASE_URL on first import. Only run as a fresh process.
        os.environ.update(DATABASE_URL="sqlite:///" + database.as_posix(), LOG_TO_FILE="0",
                          APP_ENV="development", SECRET_KEY=secrets.token_hex(32))
        with patch("requests.sessions.Session.request", side_effect=requests.ConnectionError("offline")):
            import run
            from app.routes import main as home, recommend
            home.get_weather_cached = recommend.get_weather_cached = fixture
            server = make_server("127.0.0.1", 0, run.app, threaded=True)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
                exercise(browser.new_page(), f"http://127.0.0.1:{server.server_port}", database, output)
                browser.close()
                print("Browser checks passed", flush=True)
            finally:
                server.shutdown()
                thread.join()
                server.server_close()


if __name__ == "__main__":
    main()
