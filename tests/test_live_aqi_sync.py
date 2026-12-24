"""
Comprehensive Phase 1–4 test suite for Shared Live AQI Data Service,
City Ranking (/compare, /api/rankings), and Live Dashboard (/dashboard, /api/aqi/<city>).
"""

import json
import re
import threading
import time
import unittest
from datetime import datetime, timedelta

import app as flask_app_module
from storage import local_store
from core.live_aqi_service import (
    CACHE_TTL_SECONDS,
    MYANMAR_TZ,
    TRACKED_MYANMAR_CITIES,
    LiveAQIService,
)


class FakeClock:
    def __init__(self, initial_mono: float = 1000.0, initial_dt: datetime = None):
        self.mono = initial_mono
        self.dt = initial_dt or datetime(2026, 12, 8, 21, 45, 0, tzinfo=MYANMAR_TZ)

    def monotonic(self) -> float:
        return self.mono

    def now(self) -> datetime:
        return self.dt

    def advance(self, seconds: float) -> None:
        self.mono += seconds
        self.dt = self.dt + timedelta(seconds=seconds)


def _extract_monitoring_stations_json(dashboard_html: str):
    match = re.search(r"var\s+monitoringStations\s*=\s*(\[.*?\]);", dashboard_html, re.DOTALL)
    if not match:
        raise AssertionError("monitoringStations JSON declaration not found in dashboard HTML")
    return json.loads(match.group(1))


class TestPhase1BackendService(unittest.TestCase):
    def test_all_tracked_cities_registered_with_coordinates(self):
        self.assertEqual(len(TRACKED_MYANMAR_CITIES), 30)
        names = [c["name"] for c in TRACKED_MYANMAR_CITIES]
        self.assertEqual(len(names), len(set(names)))
        for city in TRACKED_MYANMAR_CITIES:
            self.assertIsInstance(city["lat"], float)
            self.assertIsInstance(city["lon"], float)
            self.assertTrue(9.0 <= city["lat"] <= 28.5, f"Invalid lat for {city['name']}")
            self.assertTrue(92.0 <= city["lon"] <= 101.5, f"Invalid lon for {city['name']}")
            self.assertTrue(city["region"])

    def test_cache_prevents_unnecessary_requests_and_refreshes_after_600s(self):
        clock = FakeClock()
        om_calls = []
        multiplier = 1.0

        def fake_openmeteo(city_name, lat=None, lon=None):
            om_calls.append(city_name)
            pm25 = (15.0 + (len(city_name) * 1.5)) * multiplier
            return {
                "city": city_name,
                "source": "openmeteo",
                "concs": {"PM2.5": round(pm25, 1), "PM10": 40.0, "O3": 30.0, "NO2": 15.0, "SO2": 5.0, "CO": 0.6},
                "forecast": [{"time": "12:00", "aqi": 65}, {"time": "13:00", "aqi": 68}],
            }

        svc = LiveAQIService(
            ttl_seconds=CACHE_TTL_SECONDS,
            clock=clock.monotonic,
            now_fn=clock.now,
            waqi_token_getter=lambda: "",
            openmeteo_fetcher=fake_openmeteo,
        )

        # Initial fetch
        ds1 = svc.get_rankings_dataset(locale="en")
        self.assertEqual(len(om_calls), len(TRACKED_MYANMAR_CITIES))
        self.assertEqual(ds1["dataset_status"], "live")
        self.assertFalse(ds1["is_cached"])
        ts1 = ds1["last_updated_iso"]
        ygn_aqi_1 = next(c["overall_aqi"] for c in ds1["cities"] if c["city"] == "Yangon")

        # Repeated calls within 600s hit cache -> 0 new external calls
        clock.advance(300)
        ds2 = svc.get_rankings_dataset(locale="en")
        ygn_single = svc.get_city_aqi("Yangon", lat=16.8661, lon=96.1951, locale="en")
        self.assertEqual(len(om_calls), len(TRACKED_MYANMAR_CITIES))
        self.assertEqual(ds2["dataset_status"], "cached")
        self.assertTrue(ds2["is_cached"])
        self.assertEqual(ds2["last_updated_iso"], ts1)
        self.assertEqual(ygn_single["overall_aqi"], ygn_aqi_1)
        self.assertEqual(ygn_single["data_status"], "cached")
        self.assertEqual(ygn_single["last_updated_iso"], ts1)

        # Still valid at 599s
        clock.advance(299)
        _ = svc.get_city_aqi("Mandalay")
        self.assertEqual(len(om_calls), len(TRACKED_MYANMAR_CITIES))

        # At 600s -> expires and refreshes with updated upstream data
        multiplier = 1.8
        clock.advance(1)
        ds3 = svc.get_rankings_dataset(locale="en")
        self.assertEqual(len(om_calls), len(TRACKED_MYANMAR_CITIES) * 2)
        self.assertEqual(ds3["dataset_status"], "live")
        self.assertFalse(ds3["is_cached"])
        self.assertNotEqual(ds3["last_updated_iso"], ts1)
        ygn_aqi_3 = next(c["overall_aqi"] for c in ds3["cities"] if c["city"] == "Yangon")
        self.assertGreater(ygn_aqi_3, ygn_aqi_1)

    def test_single_flight_prevents_duplicate_simultaneous_refreshes(self):
        clock = FakeClock()
        call_lock = threading.Lock()
        api_calls = 0

        def slow_openmeteo(city_name, lat=None, lon=None):
            nonlocal api_calls
            time.sleep(0.025)
            with call_lock:
                api_calls += 1
            return {
                "city": city_name,
                "source": "openmeteo",
                "concs": {"PM2.5": 20.0, "PM10": 35.0, "O3": 25.0, "NO2": 12.0, "SO2": 4.0, "CO": 0.5},
            }

        subset = TRACKED_MYANMAR_CITIES[:6]
        svc = LiveAQIService(
            ttl_seconds=600,
            clock=clock.monotonic,
            now_fn=clock.now,
            waqi_token_getter=lambda: "",
            openmeteo_fetcher=slow_openmeteo,
            tracked_cities=subset,
        )

        timestamps = []
        barrier = threading.Barrier(12)

        def worker(idx):
            barrier.wait()
            if idx % 2 == 0:
                res = svc.get_rankings_dataset()
                timestamps.append(res["last_updated_iso"])
            else:
                res = svc.get_city_aqi("Yangon", lat=16.8661, lon=96.1951)
                timestamps.append(res["last_updated_iso"])

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(svc.refresh_count, 1)
        self.assertEqual(api_calls, len(subset))
        self.assertEqual(len(set(timestamps)), 1)

    def test_api_fallback_priority_and_strict_mock_labeling(self):
        clock = FakeClock()

        def partial_waqi(city_name, token):
            if city_name == "Yangon":
                return {
                    "city": "Yangon",
                    "source": "waqi",
                    "waqi_aqi": 78,
                    "concs": {"PM2.5": 25.0, "PM10": 45.0, "O3": 30.0, "NO2": 18.0, "SO2": 6.0, "CO": 0.8},
                }
            raise RuntimeError("WAQI connection timeout")

        def partial_openmeteo(city_name, lat=None, lon=None):
            if city_name == "Mandalay":
                return {
                    "city": "Mandalay",
                    "source": "openmeteo",
                    "concs": {"PM2.5": 38.0, "PM10": 68.0, "O3": 44.0, "NO2": 22.0, "SO2": 9.0, "CO": 1.1},
                }
            return None

        subset = [c for c in TRACKED_MYANMAR_CITIES if c["name"] in ("Yangon", "Mandalay", "Taungoo")]
        svc = LiveAQIService(
            ttl_seconds=600,
            clock=clock.monotonic,
            now_fn=clock.now,
            waqi_token_getter=lambda: "test-waqi-token",
            waqi_fetcher=partial_waqi,
            openmeteo_fetcher=partial_openmeteo,
            tracked_cities=subset,
        )

        ds = svc.get_rankings_dataset()
        by_city = {c["city"]: c for c in ds["cities"]}

        # Primary WAQI succeeded
        self.assertEqual(by_city["Yangon"]["api_source"], "WAQI Station API")
        self.assertEqual(by_city["Yangon"]["data_status"], "live")
        self.assertTrue(by_city["Yangon"]["is_live"])
        self.assertFalse(by_city["Yangon"]["is_fallback"])
        self.assertFalse(by_city["Yangon"]["is_mock"])

        # WAQI failed -> Open-Meteo fallback succeeded
        self.assertEqual(by_city["Mandalay"]["api_source"], "OpenMeteo Live API")
        self.assertEqual(by_city["Mandalay"]["data_status"], "fallback")
        self.assertTrue(by_city["Mandalay"]["is_live"])
        self.assertTrue(by_city["Mandalay"]["is_fallback"])
        self.assertFalse(by_city["Mandalay"]["is_mock"])

        # Both failed -> Offline Mock Fallback (never labeled live)
        self.assertEqual(by_city["Taungoo"]["api_source"], "Offline Mock Fallback")
        self.assertEqual(by_city["Taungoo"]["data_status"], "mock")
        self.assertFalse(by_city["Taungoo"]["is_live"])
        self.assertTrue(by_city["Taungoo"]["is_mock"])

        # Subsequent cached read must STILL mark mock data as mock (never live)
        clock.advance(120)
        cached_mock = svc.get_city_aqi("Taungoo")
        self.assertEqual(cached_mock["data_status"], "mock")
        self.assertFalse(cached_mock["is_live"])
        self.assertTrue(cached_mock["is_mock"])


class TestFullStackSynchronization(unittest.TestCase):
    def setUp(self):
        self.orig_notifications = local_store.load_table("notifications")
        self.orig_service = flask_app_module.live_aqi_service
        self.clock = FakeClock()
        self.api_hit_count = 0
        self.pm25_offset = 0.0
        self.force_all_fail = False

        def controlled_openmeteo(city_name, lat=None, lon=None):
            self.api_hit_count += 1
            if self.force_all_fail:
                return None
            # Deterministic distinct live values different from MOCK_CITIES
            idx = sum(ord(ch) for ch in city_name) % 35
            pm25 = round(11.5 + idx + self.pm25_offset, 1)
            return {
                "city": city_name,
                "source": "openmeteo",
                "concs": {
                    "PM2.5": pm25,
                    "PM10": round(pm25 * 1.6, 1),
                    "O3": 34.0,
                    "NO2": 19.0,
                    "SO2": 6.0,
                    "CO": 0.7,
                },
                "forecast": [{"time": "10:00", "aqi": 55}, {"time": "11:00", "aqi": 58}],
            }

        self.test_service = LiveAQIService(
            ttl_seconds=600,
            clock=self.clock.monotonic,
            now_fn=self.clock.now,
            waqi_token_getter=lambda: "",
            openmeteo_fetcher=controlled_openmeteo,
        )
        flask_app_module.live_aqi_service = self.test_service
        flask_app_module.app.config["TESTING"] = True
        self.client = flask_app_module.app.test_client()
        with self.client.session_transaction() as sess:
            sess["user_email"] = "test_sync_user@airindx.local"
            sess["user_name"] = "Sync Tester"
            sess["user_role"] = "user"

    def tearDown(self):
        flask_app_module.live_aqi_service = self.orig_service
        local_store.save_table("notifications", self.orig_notifications)

    def test_ranking_and_dashboard_return_identical_aqi_source_and_timestamp(self):
        # 1. Hit City Ranking page (/compare) and /api/rankings
        r_compare = self.client.get("/compare")
        self.assertEqual(r_compare.status_code, 200)
        compare_html = r_compare.get_data(as_text=True)

        r_rankings = self.client.get("/api/rankings")
        self.assertEqual(r_rankings.status_code, 200)
        rankings_json = r_rankings.get_json()
        self.assertEqual(len(rankings_json["cities"]), 30)

        # Verify all 30 cities appear in /compare HTML with exact AQI values
        for city_item in rankings_json["cities"]:
            expected_row_attr = f'data-city="{city_item["city"]}" data-aqi="{city_item["overall_aqi"]}"'
            self.assertIn(expected_row_attr, compare_html)

        # 2. Check Dashboard HTML + embedded station pins + /api/aqi/<city> for multiple cities
        rank_by_city = {c["city"]: c for c in rankings_json["cities"]}
        r_dash = self.client.get("/dashboard?city=Mandalay")
        self.assertEqual(r_dash.status_code, 200)
        dash_html = r_dash.get_data(as_text=True)
        dash_stations = _extract_monitoring_stations_json(dash_html)
        self.assertEqual(len(dash_stations), 30)

        # Every single map station marker on Dashboard must match City Ranking identically
        for st in dash_stations:
            rc = rank_by_city[st["name"]]
            self.assertEqual(st["aqi"], rc["overall_aqi"], f"AQI mismatch for {st['name']}")
            self.assertEqual(st["pm25"], rc["concentrations"]["PM2.5"], f"PM2.5 mismatch for {st['name']}")
            self.assertEqual(st["color"], rc["color"], f"Color mismatch for {st['name']}")
            self.assertEqual(st["api_source"], rc["api_source"], f"Source mismatch for {st['name']}")
            self.assertEqual(st["last_updated_iso"], rc["last_updated_iso"], f"Timestamp mismatch for {st['name']}")

        # Direct /api/aqi/<city>?lat=...&lon=... calls (as triggered when clicking map stations) must also match
        for check_city in ["Yangon", "Mandalay", "Taungoo", "Hakha", "Loikaw", "Pyin Oo Lwin", "Hpa-An"]:
            rc = rank_by_city[check_city]
            r_city = self.client.get(
                f"/api/aqi/{check_city}?lat={rc['lat']}&lon={rc['lon']}&silent=1"
            )
            self.assertEqual(r_city.status_code, 200)
            city_payload = r_city.get_json()
            self.assertEqual(city_payload["data"]["overall_aqi"], rc["overall_aqi"])
            self.assertEqual(city_payload["source"], rc["api_source"])
            self.assertEqual(city_payload["last_updated_iso"], rankings_json["last_updated_iso"])

        # Total upstream API calls must still be exactly 30 (served from 600s shared cache!)
        self.assertEqual(self.api_hit_count, 30)

    def test_dashboard_opens_selected_city_from_query_param(self):
        for target_city in ["Mandalay", "Yangon", "Hakha", "Pyin Oo Lwin", "Hpa-An"]:
            resp = self.client.get(f"/dashboard?city={target_city}")
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)
            self.assertIn(f'id="display-city" data-raw-city="{target_city}">{target_city}</div>', html)
            self.assertIn(f'var ACTIVE_RAW_CITY = "{target_city}";', html)
            # Ensure legacy hardcoded Taungoo override is gone
            self.assertNotIn("var initialStation = monitoringStations[0];", html)
            self.assertIn("initializeSelectedCity();", html)

        # Alias normalization (?city=naypyitaw -> Naypyidaw)
        resp_alias = self.client.get("/dashboard?city=naypyitaw")
        self.assertEqual(resp_alias.status_code, 200)
        self.assertIn('data-raw-city="Naypyidaw"', resp_alias.get_data(as_text=True))

    def test_frontend_auto_refresh_intervals_and_endpoints_after_600s(self):
        # Verify 10-minute (600,000 ms) auto-refresh hooks exist on both pages
        compare_html = self.client.get("/compare").get_data(as_text=True)
        self.assertIn("var REFRESH_INTERVAL_MS = 600000;", compare_html)
        self.assertIn("setInterval(refreshCityRankings, REFRESH_INTERVAL_MS);", compare_html)
        self.assertIn('fetch("/api/rankings"', compare_html)

        dash_html = self.client.get("/dashboard?city=Yangon").get_data(as_text=True)
        self.assertIn("var REFRESH_INTERVAL_MS = 600000;", dash_html)
        self.assertIn("setInterval(refreshDashboardLive, REFRESH_INTERVAL_MS);", dash_html)
        self.assertIn('fetch("/api/rankings"', dash_html)

        # Simulate frontend auto-refresh JSON poll after 600 seconds without page reload
        initial_rank = self.client.get("/api/rankings").get_json()
        ygn_initial = next(c["overall_aqi"] for c in initial_rank["cities"] if c["city"] == "Yangon")
        ts_initial = initial_rank["last_updated_iso"]

        self.pm25_offset = 22.0
        self.clock.advance(600)

        refreshed_rank = self.client.get("/api/rankings").get_json()
        refreshed_city = self.client.get("/api/aqi/Yangon?lat=16.8661&lon=96.1951&silent=1").get_json()
        ygn_refreshed = next(c["overall_aqi"] for c in refreshed_rank["cities"] if c["city"] == "Yangon")

        self.assertNotEqual(refreshed_rank["last_updated_iso"], ts_initial)
        self.assertGreater(ygn_refreshed, ygn_initial)
        self.assertEqual(refreshed_city["data"]["overall_aqi"], ygn_refreshed)
        self.assertEqual(refreshed_city["last_updated_iso"], refreshed_rank["last_updated_iso"])

    def test_offline_mock_fallback_is_never_labeled_as_live(self):
        self.force_all_fail = True
        self.test_service.clear_cache()

        # 1. Check /api/rankings JSON
        rankings_json = self.client.get("/api/rankings").get_json()
        self.assertEqual(rankings_json["dataset_status"], "mock")
        self.assertTrue(rankings_json["is_mock"])
        for c in rankings_json["cities"]:
            self.assertEqual(c["data_status"], "mock")
            self.assertEqual(c["api_source"], "Offline Mock Fallback")
            self.assertTrue(c["is_mock"])
            self.assertFalse(c["is_live"])

        # 2. Check /compare HTML markup (excluding inline <script> templates)
        compare_html = self.client.get("/compare").get_data(as_text=True)
        compare_markup = compare_html.split("<script")[0]
        self.assertIn('id="ranking-status-badge" class="badge badge-gray" data-status="mock"', compare_markup)
        self.assertNotIn('data-status="live"', compare_markup)
        self.assertNotIn('data-source-status="live"', compare_markup)

        # 3. Check /dashboard HTML markup & /api/aqi/Yangon JSON
        dash_html = self.client.get("/dashboard?city=Yangon").get_data(as_text=True)
        dash_markup = dash_html.split("<script")[0]
        self.assertIn('<span class="badge badge-gray" data-status="mock">● Offline Mock Fallback</span>', dash_markup)
        self.assertNotIn('data-status="live"', dash_markup)

        city_json = self.client.get("/api/aqi/Yangon?silent=1").get_json()
        self.assertEqual(city_json["data_status"], "mock")
        self.assertTrue(city_json["is_mock"])
        self.assertFalse(city_json["is_live"])

    def test_dashboard_removes_hardcoded_station_tooltips_and_preserves_ui_controls(self):
        dash_html = self.client.get("/dashboard").get_data(as_text=True)
        # No hardcoded legacy station AQI literals in template
        self.assertNotIn('{ name: "Taungoo", label: "Taungoo", coords: [96.4344, 18.9427], aqi: 62', dash_html)
        self.assertNotIn('{ name: "Mandalay", label: "Mandalay", coords: [96.0891, 21.9588], aqi: 112', dash_html)
        # Preserve accessible zoom controls
        self.assertIn('id="zoom-in" title="Zoom in" aria-label="Zoom in"', dash_html)
        self.assertIn('id="zoom-out" title="Zoom out" aria-label="Zoom out"', dash_html)
        self.assertIn('id="zoom-reset" title="Reset view" aria-label="Reset map view"', dash_html)

    def test_untracked_custom_coordinates_also_cache_for_600s(self):
        r1 = self.client.get("/api/aqi/Pinlebu?lat=24.0812&lon=95.3688&silent=1").get_json()
        hits_after_first = self.api_hit_count
        self.assertEqual(r1["data_status"], "live")
        self.assertTrue(r1["is_live"])

        self.clock.advance(200)
        r2 = self.client.get("/api/aqi/Pinlebu?lat=24.0812&lon=95.3688&silent=1").get_json()
        self.assertEqual(self.api_hit_count, hits_after_first)
        self.assertEqual(r2["data_status"], "cached")
        self.assertEqual(r2["data"]["overall_aqi"], r1["data"]["overall_aqi"])
        self.assertEqual(r2["last_updated_iso"], r1["last_updated_iso"])

    def test_frontend_js_auto_refresh_updates_dom_without_page_reload(self):
        import shutil
        import subprocess

        if not shutil.which("node"):
            self.skipTest("Node.js not available")

        compare_html = self.client.get("/compare").get_data(as_text=True)
        script_match = re.search(r"<script>(.*?)</script>", compare_html, re.DOTALL)
        self.assertIsNotNone(script_match)

        # Advance 600s and produce updated payload from Flask /api/rankings
        self.pm25_offset = 18.0
        self.clock.advance(600)
        updated_payload = self.client.get("/api/rankings").get_json()

        harness = f"""
        const elements = {{
          "ranking-status-badge": {{ className: "", textContent: "", attrs: {{}}, setAttribute(k,v){{ this.attrs[k]=v; }} }},
          "ranking-count-badge": {{ textContent: "" }},
          "ranking-last-updated": {{ textContent: "", attrs: {{}}, setAttribute(k,v){{ this.attrs[k]=v; }} }},
          "ranking-tbody": {{ innerHTML: "" }}
        }};
        global.window = {{}};
        global.document = {{
          hidden: false,
          getElementById(id) {{ return elements[id] || null; }},
          addEventListener() {{}}
        }};
        global.setInterval = function(fn, ms) {{ window._intervalMs = ms; return 1; }};
        global.fetch = function() {{
          return Promise.resolve({{
            ok: true,
            json: () => Promise.resolve({json.dumps(updated_payload)})
          }});
        }};
        {script_match.group(1)}
        window.refreshCityRankings().then(() => {{
          console.log(JSON.stringify({{
            intervalMs: window._intervalMs,
            statusAttr: elements["ranking-status-badge"].attrs["data-status"],
            countText: elements["ranking-count-badge"].textContent,
            updatedIso: elements["ranking-last-updated"].attrs["data-iso"],
            rowCount: (elements["ranking-tbody"].innerHTML.match(/<tr /g) || []).length,
            hasTopCity: elements["ranking-tbody"].innerHTML.includes({json.dumps(updated_payload["cities"][0]["city"])})
          }}));
        }});
        """
        proc = subprocess.run(["node", "-"], input=harness, capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        dom_result = json.loads(proc.stdout.strip())
        self.assertEqual(dom_result["intervalMs"], 600000)
        self.assertEqual(dom_result["statusAttr"], "live")
        self.assertEqual(dom_result["updatedIso"], updated_payload["last_updated_iso"])
        self.assertEqual(dom_result["rowCount"], 30)
        self.assertTrue(dom_result["hasTopCity"])

    def test_bilingual_locale_switching_preserves_cache_and_identical_aqi(self):
        en_rank = self.client.get("/api/rankings").get_json()
        self.assertEqual(self.api_hit_count, 30)

        with self.client.session_transaction() as sess:
            sess["locale"] = "my"

        my_rank = self.client.get("/api/rankings").get_json()
        # Switching language must NOT trigger new external API calls
        self.assertEqual(self.api_hit_count, 30)
        self.assertEqual(en_rank["last_updated_iso"], my_rank["last_updated_iso"])

        en_ygn = next(c for c in en_rank["cities"] if c["city"] == "Yangon")
        my_ygn = next(c for c in my_rank["cities"] if c["city"] == "Yangon")
        self.assertEqual(en_ygn["overall_aqi"], my_ygn["overall_aqi"])
        self.assertEqual(my_ygn["localized_city"], "ရန်ကုန်")


if __name__ == "__main__":
    unittest.main()
