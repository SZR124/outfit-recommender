"""Public lookbook contracts. Never fetch live weather."""
import csv
import re
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

import pytest

from app import create_app
from app.services.weather import DailySummary, WeatherError

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("code,sky", [(1, "sun"), (3, "cloud"), (61, "rain"), (71, "snow")])
def test_daily_context_and_garments(code, sky):
    day = DailySummary(date="2026-03-01", ta_mean=18, ta_max=21, ta_min=15,
                       weather_code=code, wind_speed=2)
    w = day.to_weather("测试市")
    w.today_daily = day
    w.stale_seconds = 7200
    with patch("app.routes.main.get_weather_cached", return_value=w):
        page = create_app().test_client().get("/?activity=walking&city=TestCity&lat=30&lon=120")
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert f'data-sky="{sky}"' in html
    assert "离线数据" in html and "2.0 小时" in html
    assert "类别示意" in html and 'name="chose_index"' in html
    assert "步行通勤" in html and "穿着反馈" not in html
    assert len(re.findall('data-garment=', html)) >= 3
    assert "activity=walking" in html
    assert "data-slots=" in html
    assert "city=TestCity" in html


def test_retry_remembers_activity():
    with patch("app.routes.main.get_weather_cached", side_effect=WeatherError("无法连接")):
        html = create_app().test_client().get("/?activity=walking").get_data(as_text=True)
    assert "无法连接" in html and 'href="/?activity=walking"' in html
    assert 'id="locToggle"' in html


def test_all_categories_have_local_artwork():
    with (ROOT / "data/garment_categories.csv").open(encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            name = row["name"].replace("/", "-")
            path = ROOT / "app/static/garments" / (name + ".svg")
            assert path.is_file()
            assert ElementTree.parse(path).getroot().get("viewBox")


def test_webp_manifest_matches_catalog():
    from hashlib import sha256
    folder = ROOT / "app/static/garments"
    with (folder / "manifest.csv").open(encoding="utf-8") as source:
        manifest = list(csv.DictReader(source))
    with (ROOT / "data/garment_categories.csv").open(encoding="utf-8-sig") as source:
        catalog = list(csv.DictReader(source))
    assert len(manifest) == len(catalog)
    for entry, category in zip(manifest, catalog):
        assert entry["category"] == category["name"]
        assert entry["layer"] == category["layer"]
        stem = category["name"].replace("/", "-")
        assert entry["file"] == stem + ".webp"
        assert entry["fallback"] == stem + ".svg"
        data = (folder / entry["file"]).read_bytes()
        assert sha256(data).hexdigest() == entry["sha256"]
        assert len(data) == int(entry["bytes"])
        assert data[8:16] == b"WEBPVP8X" and data[20] & 16  # Alpha channel


def test_missing_webp_selects_svg():
    app = create_app()
    with app.test_request_context("/"), patch.dict(app.jinja_env.globals,
                                                   has_local_asset=lambda name: False):
        source = app.jinja_env.get_template("_garment.html").module.source("薄夹克")
        assert ".svg" in source and ".webp" not in source


def test_zero_brand_shared_by_auth_and_recommendation():
    app = create_app()
    day = DailySummary(date="2026-03-01", ta_mean=18, ta_max=21, ta_min=15,
                       weather_code=1, wind_speed=2)
    w = day.to_weather("测试市")
    w.today_daily = day
    with patch("app.routes.main.get_weather_cached", return_value=w):
        with app.test_client() as client:
            for path in ("/", "/auth/login", "/auth/register"):
                page = client.get(path)
                assert page.status_code == 200
                html = page.get_data(as_text=True)
                assert "穿搭日刊" in html
                assert "img/zero-boat.webp" in html
                assert "img/zero-favicon.png" in html
            for path, mime in (("/static/img/zero-boat.webp", "image/webp"),
                               ("/static/img/zero-favicon.png", "image/png")):
                asset = client.get(path)
                assert asset.status_code == 200
                assert asset.content_type == mime
