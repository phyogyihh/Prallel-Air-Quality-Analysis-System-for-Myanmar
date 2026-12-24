"""
US-EPA AQI Calculation Engine and Breakpoint Tables.
Corresponds to Implementation.java and NodeEngine.java in the Java project.
"""

import math
import hashlib
from typing import Dict, Any, Tuple, Optional
from core import i18n

POLLUTANTS = ["PM2.5", "PM10", "O3", "NO2", "SO2", "CO"]
UNITS = {
    "PM2.5": "µg/m³",
    "PM10": "µg/m³",
    "O3": "ppb",
    "NO2": "ppb",
    "SO2": "ppb",
    "CO": "ppm"
}

# EPA Breakpoints: (C_low, C_high, I_low, I_high)
BREAKPOINTS: Dict[str, list] = {
    "PM2.5": [
        (0.0, 12.0, 0, 50),
        (12.1, 35.4, 51, 100),
        (35.5, 55.4, 101, 150),
        (55.5, 150.4, 151, 200),
        (150.5, 250.4, 201, 300),
        (250.5, 350.4, 301, 400),
        (350.5, 500.4, 401, 500)
    ],
    "PM10": [
        (0.0, 54.0, 0, 50),
        (55.0, 154.0, 51, 100),
        (155.0, 254.0, 101, 150),
        (255.0, 354.0, 151, 200),
        (355.0, 424.0, 201, 300),
        (425.0, 504.0, 301, 400),
        (505.0, 604.0, 401, 500)
    ],
    "O3": [
        (0.0, 54.0, 0, 50),
        (55.0, 70.0, 51, 100),
        (71.0, 85.0, 101, 150),
        (86.0, 105.0, 151, 200),
        (106.0, 200.0, 201, 300)
    ],
    "NO2": [
        (0.0, 53.0, 0, 50),
        (54.0, 100.0, 51, 100),
        (101.0, 360.0, 101, 150),
        (361.0, 649.0, 151, 200),
        (650.0, 1249.0, 201, 300)
    ],
    "SO2": [
        (0.0, 35.0, 0, 50),
        (36.0, 75.0, 51, 100),
        (76.0, 185.0, 101, 150),
        (186.0, 304.0, 151, 200),
        (305.0, 604.0, 201, 300)
    ],
    "CO": [
        (0.0, 4.4, 0, 50),
        (4.5, 9.4, 51, 100),
        (9.5, 12.4, 101, 150),
        (12.5, 15.4, 151, 200),
        (15.5, 30.4, 201, 300),
        (30.5, 40.4, 301, 400),
        (40.5, 50.4, 401, 500)
    ]
}

# Deterministic Mock Data for offline usage and development
MOCK_CITIES: Dict[str, Dict[str, float]] = {
    "Yangon":       {"PM2.5": 24.0, "PM10": 48.0, "O3": 40.0, "NO2": 30.0, "SO2": 12.0, "CO": 1.4},
    "Mandalay":     {"PM2.5": 40.0, "PM10": 70.0, "O3": 55.0, "NO2": 45.0, "SO2": 20.0, "CO": 1.8},
    "Naypyidaw":    {"PM2.5": 8.0,  "PM10": 25.0, "O3": 45.0, "NO2": 22.0, "SO2": 8.0,  "CO": 0.9},
    "Taunggyi":     {"PM2.5": 18.0, "PM10": 40.0, "O3": 46.0, "NO2": 28.0, "SO2": 10.0, "CO": 1.1},
    "Taungoo":      {"PM2.5": 19.0, "PM10": 42.0, "O3": 44.0, "NO2": 26.0, "SO2": 10.0, "CO": 1.1},
    "Mawlamyine":   {"PM2.5": 22.0, "PM10": 52.0, "O3": 44.0, "NO2": 32.0, "SO2": 11.0, "CO": 1.3},
    "Pathein":      {"PM2.5": 16.0, "PM10": 38.0, "O3": 42.0, "NO2": 25.0, "SO2": 9.0,  "CO": 1.0},
    "Bago":         {"PM2.5": 28.0, "PM10": 58.0, "O3": 48.0, "NO2": 35.0, "SO2": 14.0, "CO": 1.5},
    "Sagaing":      {"PM2.5": 35.0, "PM10": 65.0, "O3": 50.0, "NO2": 40.0, "SO2": 18.0, "CO": 1.6},
    "Magway":       {"PM2.5": 30.0, "PM10": 60.0, "O3": 52.0, "NO2": 38.0, "SO2": 16.0, "CO": 1.4},
    "Dawei":        {"PM2.5": 14.0, "PM10": 32.0, "O3": 38.0, "NO2": 20.0, "SO2": 7.0,  "CO": 0.8},
    "Myitkyina":    {"PM2.5": 15.0, "PM10": 35.0, "O3": 40.0, "NO2": 22.0, "SO2": 8.0,  "CO": 0.9},
    "Sittwe":       {"PM2.5": 17.0, "PM10": 39.0, "O3": 42.0, "NO2": 24.0, "SO2": 9.0,  "CO": 1.0},
    "Lashio":       {"PM2.5": 20.0, "PM10": 45.0, "O3": 48.0, "NO2": 29.0, "SO2": 11.0, "CO": 1.2},
    "Hpa-An":       {"PM2.5": 21.0, "PM10": 46.0, "O3": 45.0, "NO2": 27.0, "SO2": 10.0, "CO": 1.2},
    "Pyay":         {"PM2.5": 19.5, "PM10": 43.0, "O3": 43.0, "NO2": 26.0, "SO2": 10.0, "CO": 1.1},
    "Monywa":       {"PM2.5": 26.0, "PM10": 54.0, "O3": 47.0, "NO2": 33.0, "SO2": 13.0, "CO": 1.4},
    "Meiktila":     {"PM2.5": 23.0, "PM10": 49.0, "O3": 46.0, "NO2": 29.0, "SO2": 11.0, "CO": 1.2},
    "Hakha":        {"PM2.5": 9.5,  "PM10": 22.0, "O3": 36.0, "NO2": 14.0, "SO2": 5.0,  "CO": 0.6},
    "Loikaw":       {"PM2.5": 13.5, "PM10": 30.0, "O3": 39.0, "NO2": 18.0, "SO2": 7.0,  "CO": 0.8},
    "Pyin Oo Lwin": {"PM2.5": 14.5, "PM10": 31.0, "O3": 41.0, "NO2": 20.0, "SO2": 8.0,  "CO": 0.9},
    "Myeik":        {"PM2.5": 12.5, "PM10": 29.0, "O3": 37.0, "NO2": 19.0, "SO2": 7.0,  "CO": 0.8},
    "Pakokku":      {"PM2.5": 27.0, "PM10": 56.0, "O3": 49.0, "NO2": 34.0, "SO2": 14.0, "CO": 1.3},
    "Hinthada":     {"PM2.5": 17.5, "PM10": 39.0, "O3": 41.0, "NO2": 24.0, "SO2": 9.0,  "CO": 1.0},
    "Kengtung":     {"PM2.5": 16.5, "PM10": 36.0, "O3": 43.0, "NO2": 21.0, "SO2": 8.0,  "CO": 0.9},
    "Kalay":        {"PM2.5": 18.5, "PM10": 41.0, "O3": 42.0, "NO2": 23.0, "SO2": 9.0,  "CO": 1.0},
    "Bhamo":        {"PM2.5": 15.5, "PM10": 34.0, "O3": 39.0, "NO2": 20.0, "SO2": 8.0,  "CO": 0.9},
    "Kawthaung":    {"PM2.5": 11.0, "PM10": 26.0, "O3": 35.0, "NO2": 17.0, "SO2": 6.0,  "CO": 0.7},
    "Thandwe":      {"PM2.5": 12.0, "PM10": 28.0, "O3": 36.0, "NO2": 18.0, "SO2": 6.5,  "CO": 0.7},
    "Thaton":       {"PM2.5": 20.5, "PM10": 45.0, "O3": 43.0, "NO2": 27.0, "SO2": 10.0, "CO": 1.1},
    "Jakarta":      {"PM2.5": 58.0, "PM10": 85.0, "O3": 54.0, "NO2": 40.0, "SO2": 20.0, "CO": 1.2},
    "Singapore":    {"PM2.5": 9.0,  "PM10": 30.0, "O3": 40.0, "NO2": 20.0, "SO2": 10.0, "CO": 0.8},
    "Bangkok":      {"PM2.5": 32.0, "PM10": 62.0, "O3": 45.0, "NO2": 36.0, "SO2": 15.0, "CO": 1.3},
    "Tokyo":        {"PM2.5": 13.0, "PM10": 30.0, "O3": 55.0, "NO2": 40.0, "SO2": 9.0,  "CO": 1.0},
    "London":       {"PM2.5": 14.0, "PM10": 33.0, "O3": 48.0, "NO2": 45.0, "SO2": 12.0, "CO": 0.9},
    "New York":     {"PM2.5": 10.0, "PM10": 28.0, "O3": 42.0, "NO2": 25.0, "SO2": 8.0,  "CO": 0.7}
}


def calculate_sub_index(pollutant: str, conc: float) -> int:
    """Calculates EPA sub-index using linear interpolation."""
    if conc <= 0 or math.isnan(conc) or pollutant not in BREAKPOINTS:
        return 0
    bps = BREAKPOINTS[pollutant]
    for b_lo, b_hi, i_lo, i_hi in bps:
        if conc <= b_hi:
            return round(((i_hi - i_lo) / (b_hi - b_lo)) * (conc - b_lo) + i_lo)
    return bps[-1][3]


def get_risk_level(aqi: int) -> Tuple[str, str, str]:
    """Returns (Risk Category, Hex Color, CSS Class)."""
    if aqi <= 50:
        return "Good", "#00E676", "lv0"
    if aqi <= 100:
        return "Moderate", "#FFEA00", "lv1"
    if aqi <= 150:
        return "Unhealthy for Sensitive Groups", "#FFA000", "lv2"
    if aqi <= 200:
        return "Unhealthy", "#FF4D4D", "lv3"
    if aqi <= 300:
        return "Very Unhealthy", "#B26BFF", "lv4"
    return "Hazardous", "#E05A97", "lv5"


def mock_for_unknown_city(city: str) -> Dict[str, float]:
    """Deterministic fallback for any unknown city across process restarts."""
    city_bytes = city.strip().lower().encode("utf-8")
    seed = int(hashlib.md5(city_bytes).hexdigest(), 16)
    return {
        "PM2.5": round(10.0 + (seed % 80), 1),
        "PM10":  round(30.0 + (seed % 120), 1),
        "O3":    round(30.0 + (seed % 60), 1),
        "NO2":   round(20.0 + (seed % 40), 1),
        "SO2":   round(8.0  + (seed % 20), 1),
        "CO":    round(0.5  + ((seed % 20) / 10.0), 1)
    }


def compute_aqi_report(city_name: str, concs: Optional[Dict[str, float]] = None, locale: str = "en") -> Dict[str, Any]:
    """
    Computes complete AQI report for a city, identifying dominant pollutant,
    overall AQI, category, color, sub-indices, and advisory health tips.
    """
    city_key = city_name.strip()
    clean_name = city_key.title() if city_key else "Yangon"

    if concs is None:
        matched = None
        for k in MOCK_CITIES:
            if k.lower() == clean_name.lower():
                matched = MOCK_CITIES[k]
                clean_name = k
                break
        concs = matched if matched else mock_for_unknown_city(clean_name)

    sub_indices: Dict[str, int] = {}
    max_sub = 0
    dominant = "PM2.5"

    for pol in POLLUTANTS:
        val = concs.get(pol, 0.0)
        sub = calculate_sub_index(pol, float(val) if val is not None else 0.0)
        sub_indices[pol] = sub
        if sub > max_sub:
            max_sub = sub
            dominant = pol

    category, color, lv_class = get_risk_level(max_sub)
    risk_key_map = {
        "Good": "good",
        "Moderate": "moderate",
        "Unhealthy for Sensitive Groups": "usg",
        "Unhealthy": "unhealthy",
        "Very Unhealthy": "very_unhealthy",
        "Hazardous": "hazardous"
    }
    risk_key = risk_key_map.get(category, "good")
    norm_locale = i18n.normalize_locale(locale)
    localized_category = i18n.translate(f"aqi.category.{risk_key}", norm_locale)
    localized_advisory = i18n.translate(f"aqi.advisory.{risk_key}", norm_locale)

    return {
        "city": clean_name,
        "overall_aqi": max_sub,
        "dominant_pollutant": dominant,
        "category": localized_category,
        "color": color,
        "level_class": lv_class,
        "advisory": localized_advisory,
        "sub_indices": sub_indices,
        "concentrations": concs,
        "units": UNITS
    }
