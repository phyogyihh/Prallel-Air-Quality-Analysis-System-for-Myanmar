"""
Centralized Shared Live AQI Data Service for AirIndx.

Provides a thread-safe 600-second (10-minute) server-side cache and single-flight
refresh coordinator shared across City Ranking (/compare, /api/rankings) and the
Live Air Quality Dashboard (/dashboard, /api/aqi/<city>).
"""

from __future__ import annotations

import math
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import config
from core.aqi_engine import MOCK_CITIES, compute_aqi_report, mock_for_unknown_city
from core.ai_analyzer import build_daily_recommendation
from core.waqi_client import fetch_waqi_city
from core.openmeteo_client import fetch_openmeteo, get_city_coords

CACHE_TTL_SECONDS = 600  # 10 minutes
MYANMAR_TZ = timezone(timedelta(hours=6, minutes=30), name="MMT")

# Authoritative registry of all tracked Myanmar cities across all 15 States, Regions & Union Territory.
# Consumed identically by City Ranking (/compare, /api/rankings) and Live Dashboard station markers.
TRACKED_MYANMAR_CITIES: List[Dict[str, Any]] = [
    {"name": "Yangon",       "lat": 16.8661, "lon": 96.1951, "region": "Yangon Region",             "state_key": "Yangon"},
    {"name": "Mandalay",     "lat": 21.9588, "lon": 96.0891, "region": "Mandalay Region",           "state_key": "Mandalay"},
    {"name": "Naypyidaw",    "lat": 19.7633, "lon": 96.0785, "region": "Naypyidaw Union Territory", "state_key": "Naypyitaw"},
    {"name": "Taunggyi",     "lat": 20.7831, "lon": 97.0378, "region": "Shan State",                "state_key": "Shan"},
    {"name": "Taungoo",      "lat": 18.9427, "lon": 96.4344, "region": "Bago Region",               "state_key": "Bago"},
    {"name": "Mawlamyine",   "lat": 16.4905, "lon": 97.6283, "region": "Mon State",                 "state_key": "Mon"},
    {"name": "Pathein",      "lat": 16.7833, "lon": 94.7333, "region": "Ayeyarwady Region",         "state_key": "Ayeyarwady"},
    {"name": "Bago",         "lat": 17.3350, "lon": 96.4815, "region": "Bago Region",               "state_key": "Bago"},
    {"name": "Sagaing",      "lat": 21.8787, "lon": 95.9796, "region": "Sagaing Region",            "state_key": "Sagaing"},
    {"name": "Magway",       "lat": 20.1496, "lon": 94.9514, "region": "Magway Region",             "state_key": "Magway"},
    {"name": "Dawei",        "lat": 14.0854, "lon": 98.1866, "region": "Tanintharyi Region",        "state_key": "Tanintharyi"},
    {"name": "Myitkyina",    "lat": 25.3833, "lon": 97.4000, "region": "Kachin State",              "state_key": "Kachin"},
    {"name": "Sittwe",       "lat": 20.1500, "lon": 92.9000, "region": "Rakhine State",             "state_key": "Rakhine"},
    {"name": "Lashio",       "lat": 22.9333, "lon": 97.7500, "region": "Shan State (North)",        "state_key": "Shan"},
    {"name": "Hpa-An",       "lat": 16.8906, "lon": 97.6333, "region": "Kayin State",               "state_key": "Kayin"},
    {"name": "Pyay",         "lat": 18.8242, "lon": 95.2819, "region": "Bago Region (West)",        "state_key": "Bago"},
    {"name": "Monywa",       "lat": 22.1086, "lon": 95.1356, "region": "Sagaing Region",            "state_key": "Sagaing"},
    {"name": "Meiktila",     "lat": 20.8787, "lon": 95.8617, "region": "Mandalay Region",           "state_key": "Mandalay"},
    {"name": "Hakha",        "lat": 22.6445, "lon": 93.6108, "region": "Chin State",                "state_key": "Chin"},
    {"name": "Loikaw",       "lat": 19.6742, "lon": 97.2094, "region": "Kayah State",               "state_key": "Kayah"},
    {"name": "Pyin Oo Lwin", "lat": 22.0350, "lon": 96.4568, "region": "Mandalay Region",           "state_key": "Mandalay"},
    {"name": "Myeik",        "lat": 12.4395, "lon": 98.6003, "region": "Tanintharyi Region",        "state_key": "Tanintharyi"},
    {"name": "Pakokku",      "lat": 21.3349, "lon": 95.0866, "region": "Magway Region",             "state_key": "Magway"},
    {"name": "Hinthada",     "lat": 17.6494, "lon": 95.4571, "region": "Ayeyarwady Region",         "state_key": "Ayeyarwady"},
    {"name": "Kengtung",     "lat": 21.2917, "lon": 99.6083, "region": "Shan State (East)",         "state_key": "Shan"},
    {"name": "Kalay",        "lat": 23.1886, "lon": 94.0539, "region": "Sagaing Region",            "state_key": "Sagaing"},
    {"name": "Bhamo",        "lat": 24.2536, "lon": 97.2336, "region": "Kachin State",              "state_key": "Kachin"},
    {"name": "Kawthaung",    "lat": 9.9822,  "lon": 98.5503, "region": "Tanintharyi Region",        "state_key": "Tanintharyi"},
    {"name": "Thandwe",      "lat": 18.4658, "lon": 94.3661, "region": "Rakhine State",             "state_key": "Rakhine"},
    {"name": "Thaton",       "lat": 16.9206, "lon": 97.3714, "region": "Mon State",                 "state_key": "Mon"},
]

CITY_ALIASES: Dict[str, str] = {
    "naypyitaw": "Naypyidaw",
    "nay pyi taw": "Naypyidaw",
    "nay pyi daw": "Naypyidaw",
    "hpa_an": "Hpa-An",
    "hpa an": "Hpa-An",
    "hpaan": "Hpa-An",
    "pyinoolwin": "Pyin Oo Lwin",
    "pyin_oo_lwin": "Pyin Oo Lwin",
    "kalaymyo": "Kalay",
    "kale": "Kalay",
    "rangoon": "Yangon",
    "moulmein": "Mawlamyine",
}


def _normalize_city_key(name: str) -> str:
    clean = " ".join(str(name or "").strip().lower().replace("_", " ").split())
    return clean


def resolve_tracked_city(name: str) -> Optional[Dict[str, Any]]:
    """Resolves a city name (case-insensitive, alias-aware) to its tracked metadata dict."""
    if not name:
        return None
    raw_low = str(name).strip().lower()
    norm = _normalize_city_key(name)
    canonical = CITY_ALIASES.get(raw_low) or CITY_ALIASES.get(norm)
    target = (canonical or str(name).strip()).lower()

    for meta in TRACKED_MYANMAR_CITIES:
        m_low = meta["name"].lower()
        if m_low == target or _normalize_city_key(m_low) == norm:
            return meta
    return None


def build_fallback_forecast(base_aqi: int, ref_dt: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Deterministic 24-hour curve used only when an API source omits hourly forecast."""
    now_h = (ref_dt or datetime.now(MYANMAR_TZ)).hour
    out = []
    for i in range(24):
        h = (now_h + i) % 24
        wave = round(math.sin((i / 24.0) * math.pi * 2) * max(4, base_aqi * 0.12))
        out.append({"time": f"{h:02d}:00", "aqi": max(5, base_aqi + wave)})
    return out


def _default_mock_concs(city_name: str) -> Tuple[str, Dict[str, float]]:
    for k, v in MOCK_CITIES.items():
        if k.lower() == city_name.strip().lower():
            return k, dict(v)
    clean = city_name.strip().title() if city_name and city_name.strip() else "Yangon"
    return clean, mock_for_unknown_city(clean)


class LiveAQIService:
    """
    Centralized thread-safe AQI data service with 600-second caching and
    single-flight refresh protection.
    """

    def __init__(
        self,
        ttl_seconds: int = CACHE_TTL_SECONDS,
        max_workers: int = 8,
        clock: Callable[[], float] = time.monotonic,
        now_fn: Optional[Callable[[], datetime]] = None,
        waqi_fetcher: Optional[Callable[[str, str], Optional[Dict[str, Any]]]] = None,
        openmeteo_fetcher: Optional[Callable[..., Optional[Dict[str, Any]]]] = None,
        waqi_token_getter: Optional[Callable[[], str]] = None,
        tracked_cities: Optional[List[Dict[str, Any]]] = None,
    ):
        self.ttl_seconds = int(ttl_seconds)
        self.max_workers = int(max_workers)
        self._clock = clock
        self._now_fn = now_fn or (lambda: datetime.now(MYANMAR_TZ))
        self._waqi_fetcher = waqi_fetcher
        self._openmeteo_fetcher = openmeteo_fetcher
        self._waqi_token_getter = waqi_token_getter
        self._tracked_cities = list(tracked_cities) if tracked_cities is not None else list(TRACKED_MYANMAR_CITIES)

        # Tracked cities batch snapshot + single-flight synchronization
        self._cond = threading.Condition(threading.Lock())
        self._is_refreshing = False
        self._snapshot: Optional[Dict[str, Any]] = None
        self._refresh_count = 0

        # Secondary 600s cache + per-key single-flight for untracked townships / custom map clicks
        self._adhoc_cond = threading.Condition(threading.Lock())
        self._adhoc_inflight: set = set()
        self._adhoc_cache: Dict[str, Dict[str, Any]] = {}

    def _get_waqi_token(self) -> str:
        if self._waqi_token_getter is not None:
            return str(self._waqi_token_getter() or "").strip()
        return str(getattr(config, "WAQI_API_KEY", "") or "").strip()

    def _call_waqi(self, city_name: str, token: str) -> Optional[Dict[str, Any]]:
        fn = self._waqi_fetcher or fetch_waqi_city
        return fn(city_name, token)

    def _call_openmeteo(
        self,
        city_name: str,
        lat: Optional[float] = None,
        lon: Optional[float] = None
    ) -> Optional[Dict[str, Any]]:
        fn = self._openmeteo_fetcher or fetch_openmeteo
        return fn(city_name, lat=lat, lon=lon)

    def clear_cache(self) -> None:
        """Clears both tracked dataset snapshot and ad-hoc location cache."""
        with self._cond:
            self._snapshot = None
        with self._adhoc_cond:
            self._adhoc_cache.clear()

    @property
    def refresh_count(self) -> int:
        with self._cond:
            return self._refresh_count

    def _resolve_tracked(self, name: str) -> Optional[Dict[str, Any]]:
        if not name:
            return None
        raw_low = str(name).strip().lower()
        norm = _normalize_city_key(name)
        canonical = CITY_ALIASES.get(raw_low) or CITY_ALIASES.get(norm)
        target = (canonical or str(name).strip()).lower()
        for meta in self._tracked_cities:
            m_low = meta["name"].lower()
            if m_low == target or _normalize_city_key(m_low) == norm:
                return meta
        return None

    def _fetch_single_raw(
        self,
        city_name: str,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        region: str = "",
        state_key: str = "",
        allow_waqi: bool = True,
        ref_dt: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Fetches raw concentrations for a single city using consistent source priority:
          1. WAQI Station API (when WAQI_API_KEY is configured and allow_waqi=True)
          2. OpenMeteo Live API (primary when no WAQI key, or configured fallback when WAQI fails)
          3. Offline Mock Fallback (explicitly marked is_mock=True, is_live=False; never labeled live)
        """
        t0 = time.perf_counter()
        now_dt = ref_dt or self._now_fn()
        waqi_token = self._get_waqi_token() if allow_waqi else ""
        waqi_attempted = False

        concs: Optional[Dict[str, float]] = None
        forecast: List[Dict[str, Any]] = []
        api_source = "Offline Mock Fallback"
        origin_status = "mock"  # "live" | "fallback" | "mock"
        is_live = False
        is_fallback = False
        is_mock = False

        # 1. Try WAQI Station API first when token is configured
        if waqi_token:
            waqi_attempted = True
            try:
                waqi_res = self._call_waqi(city_name, waqi_token)
            except Exception:
                waqi_res = None
            if waqi_res and waqi_res.get("concs"):
                concs = dict(waqi_res["concs"])
                forecast = list(waqi_res.get("forecast") or [])
                api_source = "WAQI Station API"
                origin_status = "live"
                is_live = True
                is_fallback = False
                is_mock = False

        # 2. Try OpenMeteo Live API (primary if no WAQI token; fallback if WAQI failed/unavailable)
        if concs is None:
            resolved_lat, resolved_lon = lat, lon
            if resolved_lat is None or resolved_lon is None:
                coords = get_city_coords(city_name)
                if coords:
                    resolved_lat, resolved_lon = coords
            try:
                om_res = self._call_openmeteo(city_name, lat=resolved_lat, lon=resolved_lon)
            except Exception:
                om_res = None
            if om_res and om_res.get("concs"):
                concs = dict(om_res["concs"])
                forecast = list(om_res.get("forecast") or [])
                api_source = "OpenMeteo Live API"
                is_live = True
                is_mock = False
                if waqi_attempted:
                    origin_status = "fallback"
                    is_fallback = True
                else:
                    origin_status = "live"
                    is_fallback = False
                lat = resolved_lat
                lon = resolved_lon

        # 3. Deterministic Offline Mock Fallback (never silently labeled as live!)
        canonical_name = city_name.strip() if city_name and city_name.strip() else "Yangon"
        if concs is None:
            canonical_name, concs = _default_mock_concs(canonical_name)
            api_source = "Offline Mock Fallback"
            origin_status = "mock"
            is_live = False
            is_fallback = True
            is_mock = True
            if lat is None or lon is None:
                coords = get_city_coords(canonical_name)
                if coords:
                    lat, lon = coords

        base_report = compute_aqi_report(canonical_name, concs, locale="en")
        if not forecast:
            forecast = build_fallback_forecast(base_report.get("overall_aqi", 50), ref_dt=now_dt)

        fetch_ms = round((time.perf_counter() - t0) * 1000, 1)
        next_dt = now_dt + timedelta(seconds=self.ttl_seconds)

        return {
            "city": canonical_name,
            "lat": round(float(lat), 4) if lat is not None else None,
            "lon": round(float(lon), 4) if lon is not None else None,
            "region": region,
            "state_key": state_key,
            "concs": concs,
            "forecast": forecast,
            "api_source": api_source,
            "origin_status": origin_status,
            "is_live": is_live,
            "is_fallback": is_fallback,
            "is_mock": is_mock,
            "fetch_latency_ms": fetch_ms,
            "last_updated": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "last_updated_short": now_dt.strftime("%H:%M:%S"),
            "last_updated_iso": now_dt.isoformat(timespec="seconds"),
            "next_update_iso": next_dt.isoformat(timespec="seconds"),
            "timezone": "UTC+06:30",
        }

    def _refresh_tracked_snapshot(self) -> Dict[str, Any]:
        """Concurrently fetches all tracked Myanmar cities and builds an immutable cache snapshot."""
        t0 = time.perf_counter()
        fetched_mono = self._clock()
        now_dt = self._now_fn()
        next_dt = now_dt + timedelta(seconds=self.ttl_seconds)

        raw_by_key: Dict[str, Dict[str, Any]] = {}
        workers = max(1, min(self.max_workers, len(self._tracked_cities)))

        with ThreadPoolExecutor(max_workers=workers) as pool:
            future_to_meta = {
                pool.submit(
                    self._fetch_single_raw,
                    meta["name"],
                    meta["lat"],
                    meta["lon"],
                    meta.get("region", ""),
                    meta.get("state_key", ""),
                    True,
                    now_dt,
                ): meta
                for meta in self._tracked_cities
            }
            for fut in as_completed(future_to_meta):
                meta = future_to_meta[fut]
                try:
                    entry = fut.result()
                except Exception:
                    _, fallback_concs = _default_mock_concs(meta["name"])
                    base_rep = compute_aqi_report(meta["name"], fallback_concs, locale="en")
                    entry = {
                        "city": meta["name"],
                        "lat": round(float(meta["lat"]), 4),
                        "lon": round(float(meta["lon"]), 4),
                        "region": meta.get("region", ""),
                        "state_key": meta.get("state_key", ""),
                        "concs": fallback_concs,
                        "forecast": build_fallback_forecast(base_rep["overall_aqi"], ref_dt=now_dt),
                        "api_source": "Offline Mock Fallback",
                        "origin_status": "mock",
                        "is_live": False,
                        "is_fallback": True,
                        "is_mock": True,
                        "fetch_latency_ms": 0.1,
                        "last_updated": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
                        "last_updated_short": now_dt.strftime("%H:%M:%S"),
                        "last_updated_iso": now_dt.isoformat(timespec="seconds"),
                        "next_update_iso": next_dt.isoformat(timespec="seconds"),
                        "timezone": "UTC+06:30",
                    }
                # Preserve exact canonical city name & metadata from tracked registry
                entry["city"] = meta["name"]
                entry["lat"] = round(float(meta["lat"]), 4)
                entry["lon"] = round(float(meta["lon"]), 4)
                entry["region"] = meta.get("region", "")
                entry["state_key"] = meta.get("state_key", "")
                # Unify batch timestamp so Ranking and Dashboard share the exact same dataset timestamp
                entry["last_updated"] = now_dt.strftime("%Y-%m-%d %H:%M:%S")
                entry["last_updated_short"] = now_dt.strftime("%H:%M:%S")
                entry["last_updated_iso"] = now_dt.isoformat(timespec="seconds")
                entry["next_update_iso"] = next_dt.isoformat(timespec="seconds")
                raw_by_key[meta["name"].lower()] = entry

        ordered_entries = [
            raw_by_key[meta["name"].lower()]
            for meta in self._tracked_cities
            if meta["name"].lower() in raw_by_key
        ]
        total_ms = round((time.perf_counter() - t0) * 1000, 1)

        return {
            "fetched_mono": fetched_mono,
            "last_updated": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "last_updated_short": now_dt.strftime("%H:%M:%S"),
            "last_updated_iso": now_dt.isoformat(timespec="seconds"),
            "next_update_iso": next_dt.isoformat(timespec="seconds"),
            "timezone": "UTC+06:30",
            "refresh_elapsed_ms": total_ms,
            "entries": ordered_entries,
            "by_key": raw_by_key,
        }

    def _ensure_snapshot(self, force_refresh: bool = False) -> Tuple[Dict[str, Any], bool]:
        """
        Returns (snapshot, cache_hit) with single-flight locking so simultaneous
        requests never trigger duplicate external API refreshes.
        """
        with self._cond:
            now_mono = self._clock()
            if (
                not force_refresh
                and self._snapshot is not None
                and (now_mono - self._snapshot["fetched_mono"]) < self.ttl_seconds
            ):
                return self._snapshot, True

            if self._is_refreshing:
                while self._is_refreshing:
                    self._cond.wait()
                if self._snapshot is not None:
                    return self._snapshot, True

            self._is_refreshing = True

        try:
            new_snapshot = self._refresh_tracked_snapshot()
        except Exception:
            with self._cond:
                self._is_refreshing = False
                self._cond.notify_all()
            raise

        with self._cond:
            self._snapshot = new_snapshot
            self._refresh_count += 1
            self._is_refreshing = False
            self._cond.notify_all()
            return new_snapshot, False

    def _format_entry(
        self,
        raw_entry: Dict[str, Any],
        locale: str,
        cache_hit: bool,
        fetched_mono: float,
    ) -> Dict[str, Any]:
        """Builds localized AQI report enriched with live/cached/fallback/mock status metadata."""
        report = compute_aqi_report(raw_entry["city"], raw_entry["concs"], locale=locale)
        report["city"] = raw_entry["city"]

        is_mock = bool(raw_entry.get("is_mock", False))
        is_fallback = bool(raw_entry.get("is_fallback", False))
        is_live = bool(raw_entry.get("is_live", not is_mock))
        origin_status = raw_entry.get("origin_status", "mock" if is_mock else "live")

        # Never label mock data as "live" or "cached live"!
        if is_mock:
            data_status = "mock"
        elif cache_hit:
            data_status = "cached"
        elif is_fallback:
            data_status = "fallback"
        else:
            data_status = "live"

        age_sec = max(0, int(round(self._clock() - fetched_mono)))
        rem_sec = max(0, self.ttl_seconds - age_sec)

        rec = build_daily_recommendation(
            report.get("overall_aqi", 0),
            report.get("dominant_pollutant", "PM2.5"),
            locale=locale,
        )

        report["api_source"] = raw_entry["api_source"]
        report["source"] = raw_entry["api_source"]
        report["origin_status"] = origin_status
        report["data_status"] = data_status
        report["is_live"] = is_live
        report["is_cached"] = bool(cache_hit)
        report["is_fallback"] = is_fallback
        report["is_mock"] = is_mock
        report["latency_ms"] = 0.2 if cache_hit else raw_entry.get("fetch_latency_ms", 0.0)
        report["forecast"] = list(raw_entry.get("forecast") or [])
        report["lat"] = raw_entry.get("lat")
        report["lon"] = raw_entry.get("lon")
        report["region"] = raw_entry.get("region", "")
        report["state_key"] = raw_entry.get("state_key", "")
        report["last_updated"] = raw_entry["last_updated"]
        report["last_updated_short"] = raw_entry["last_updated_short"]
        report["last_updated_iso"] = raw_entry["last_updated_iso"]
        report["next_update_iso"] = raw_entry["next_update_iso"]
        report["timezone"] = raw_entry.get("timezone", "UTC+06:30")
        report["cache_ttl_seconds"] = self.ttl_seconds
        report["cache_age_seconds"] = age_sec
        report["ttl_remaining_seconds"] = rem_sec
        report["headline"] = rec["headline"]
        report["daily_recommendation"] = rec["daily_recommendation"]
        return report

    def get_rankings_dataset(self, locale: str = "en", force_refresh: bool = False) -> Dict[str, Any]:
        """
        Returns the complete tracked cities dataset sorted by AQI descending,
        plus station markers and dataset-level cache/source metadata.
        """
        snapshot, cache_hit = self._ensure_snapshot(force_refresh=force_refresh)
        fetched_mono = snapshot["fetched_mono"]

        cities = [
            self._format_entry(entry, locale=locale, cache_hit=cache_hit, fetched_mono=fetched_mono)
            for entry in snapshot["entries"]
        ]
        cities_sorted = sorted(cities, key=lambda r: (-r["overall_aqi"], r["city"]))

        all_mock = all(c["is_mock"] for c in cities_sorted) if cities_sorted else False
        any_mock = any(c["is_mock"] for c in cities_sorted)
        any_fallback = any(c["is_fallback"] and not c["is_mock"] for c in cities_sorted)

        if all_mock:
            dataset_status = "mock"
        elif cache_hit:
            dataset_status = "cached"
        elif any_fallback or any_mock:
            dataset_status = "fallback"
        else:
            dataset_status = "live"

        sources_present = []
        for c in cities_sorted:
            src = c["api_source"]
            if src not in sources_present:
                sources_present.append(src)

        age_sec = max(0, int(round(self._clock() - fetched_mono)))
        rem_sec = max(0, self.ttl_seconds - age_sec)

        # Station list in canonical map order for D3 station pins
        stations = [
            {
                "name": c["city"],
                "label": c["city"],
                "coords": [c["lon"], c["lat"]],
                "lat": c["lat"],
                "lon": c["lon"],
                "aqi": c["overall_aqi"],
                "pm25": c["concentrations"].get("PM2.5", 0),
                "category": c["category"],
                "dominant_pollutant": c["dominant_pollutant"],
                "color": c["color"],
                "region": c["region"],
                "state_key": c["state_key"],
                "api_source": c["api_source"],
                "data_status": c["data_status"],
                "origin_status": c["origin_status"],
                "is_live": c["is_live"],
                "is_cached": c["is_cached"],
                "is_fallback": c["is_fallback"],
                "is_mock": c["is_mock"],
                "last_updated": c["last_updated"],
                "last_updated_iso": c["last_updated_iso"],
            }
            for c in cities
        ]

        # Build live state heatmap colors from highest AQI city in each state/region
        state_max_color: Dict[str, Tuple[int, str]] = {}
        for c in cities:
            sk = c.get("state_key")
            if sk:
                prev = state_max_color.get(sk)
                if prev is None or c["overall_aqi"] > prev[0]:
                    state_max_color[sk] = (c["overall_aqi"], c["color"])
        state_heatmap = {
            sk: f"{hex_color}38"
            for sk, (_, hex_color) in state_max_color.items()
        }

        return {
            "cities": cities_sorted,
            "stations": stations,
            "state_heatmap": state_heatmap,
            "total_cities": len(cities_sorted),
            "dataset_status": dataset_status,
            "is_cached": bool(cache_hit),
            "is_mock": all_mock,
            "has_mock_fallback": any_mock,
            "sources": sources_present,
            "primary_source": sources_present[0] if sources_present else "Offline Mock Fallback",
            "last_updated": snapshot["last_updated"],
            "last_updated_short": snapshot["last_updated_short"],
            "last_updated_iso": snapshot["last_updated_iso"],
            "next_update_iso": snapshot["next_update_iso"],
            "timezone": snapshot["timezone"],
            "cache_ttl_seconds": self.ttl_seconds,
            "refresh_interval_ms": self.ttl_seconds * 1000,
            "cache_age_seconds": age_sec,
            "ttl_remaining_seconds": rem_sec,
        }

    def get_city_aqi(
        self,
        city_name: str,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        locale: str = "en",
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """
        Returns AQI report for a single city or clicked map coordinate.
        If the request matches a tracked Myanmar city (by name when coords omitted,
        or by name + matching station coordinates), serves directly from the shared
        tracked cities snapshot so Ranking and Dashboard are 100% identical.
        """
        tracked_meta = self._resolve_tracked(city_name)
        if tracked_meta is not None:
            coords_match = (
                lat is None
                or lon is None
                or (
                    abs(float(lat) - tracked_meta["lat"]) <= 0.08
                    and abs(float(lon) - tracked_meta["lon"]) <= 0.08
                )
            )
            if coords_match:
                snapshot, cache_hit = self._ensure_snapshot(force_refresh=force_refresh)
                raw_entry = snapshot["by_key"][tracked_meta["name"].lower()]
                return self._format_entry(
                    raw_entry,
                    locale=locale,
                    cache_hit=cache_hit,
                    fetched_mono=snapshot["fetched_mono"],
                )

        # Untracked township or custom coordinate query -> 600s ad-hoc cache with single-flight per key
        has_custom_coords = lat is not None and lon is not None
        norm_name = _normalize_city_key(city_name or "Geo Coordinate")
        if has_custom_coords:
            cache_key = f"coord:{norm_name}:{round(float(lat), 3)}:{round(float(lon), 3)}"
        else:
            cache_key = f"city:{norm_name}"

        with self._adhoc_cond:
            now_mono = self._clock()
            cached = self._adhoc_cache.get(cache_key)
            if (
                not force_refresh
                and cached is not None
                and (now_mono - cached["fetched_mono"]) < self.ttl_seconds
            ):
                return self._format_entry(
                    cached["entry"],
                    locale=locale,
                    cache_hit=True,
                    fetched_mono=cached["fetched_mono"],
                )

            if cache_key in self._adhoc_inflight:
                while cache_key in self._adhoc_inflight:
                    self._adhoc_cond.wait()
                cached = self._adhoc_cache.get(cache_key)
                if cached is not None:
                    return self._format_entry(
                        cached["entry"],
                        locale=locale,
                        cache_hit=True,
                        fetched_mono=cached["fetched_mono"],
                    )

            self._adhoc_inflight.add(cache_key)

        try:
            # For custom off-station map coordinates, query OpenMeteo at exact (lat, lon);
            # for named non-Myanmar cities without coords, use full WAQI -> OpenMeteo -> Mock chain.
            raw_entry = self._fetch_single_raw(
                city_name=city_name or "Geo Coordinate",
                lat=lat,
                lon=lon,
                allow_waqi=not has_custom_coords,
            )
            fetched_mono = self._clock()
        except Exception:
            with self._adhoc_cond:
                self._adhoc_inflight.discard(cache_key)
                self._adhoc_cond.notify_all()
            raise

        with self._adhoc_cond:
            self._adhoc_cache[cache_key] = {
                "fetched_mono": fetched_mono,
                "entry": raw_entry,
            }
            self._adhoc_inflight.discard(cache_key)
            self._adhoc_cond.notify_all()

        return self._format_entry(
            raw_entry,
            locale=locale,
            cache_hit=False,
            fetched_mono=fetched_mono,
        )


# Shared application-wide singleton instance
live_aqi_service = LiveAQIService(ttl_seconds=CACHE_TTL_SECONDS)
