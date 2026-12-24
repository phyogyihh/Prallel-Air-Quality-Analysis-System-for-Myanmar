"""
OpenMeteo Air Quality API client (free fallback, no API key required).
Corresponds to OpenMeteoClient.java in the Java project.
"""

import requests
from typing import Optional, Dict, Any

CITY_COORDINATES: Dict[str, tuple] = {
    "yangon":       (16.8661, 96.1951),
    "mandalay":     (21.9588, 96.0891),
    "naypyidaw":    (19.7633, 96.0785),
    "naypyitaw":    (19.7633, 96.0785),
    "taunggyi":     (20.7831, 97.0378),
    "taungoo":      (18.9427, 96.4344),
    "mawlamyine":   (16.4905, 97.6283),
    "pathein":      (16.7833, 94.7333),
    "bago":         (17.3350, 96.4815),
    "sagaing":      (21.8787, 95.9796),
    "magway":       (20.1496, 94.9514),
    "dawei":        (14.0854, 98.1866),
    "myitkyina":    (25.3833, 97.4000),
    "sittwe":       (20.1500, 92.9000),
    "lashio":       (22.9333, 97.7500),
    "hpa-an":       (16.8906, 97.6333),
    "pyay":         (18.8242, 95.2819),
    "monywa":       (22.1086, 95.1356),
    "meiktila":     (20.8787, 95.8617),
    "hakha":        (22.6445, 93.6108),
    "loikaw":       (19.6742, 97.2094),
    "pyin oo lwin": (22.0350, 96.4568),
    "myeik":        (12.4395, 98.6003),
    "pakokku":      (21.3349, 95.0866),
    "hinthada":     (17.6494, 95.4571),
    "kengtung":     (21.2917, 99.6083),
    "kalay":        (23.1886, 94.0539),
    "bhamo":        (24.2536, 97.2336),
    "kawthaung":    (9.9822,  98.5503),
    "thandwe":      (18.4658, 94.3661),
    "thaton":       (16.9206, 97.3714),
    "bangkok":      (13.7563, 100.5018),
    "singapore":    (1.3521,  103.8198),
    "jakarta":      (-6.2088, 106.8456),
    "tokyo":        (35.6762, 139.6503),
    "london":       (51.5074, -0.1278),
    "new york":     (40.7128, -74.0060)
}


def get_city_coords(city_name: str) -> Optional[tuple]:
    return CITY_COORDINATES.get(city_name.strip().lower())


def fetch_openmeteo(city_name: str, lat: Optional[float] = None, lon: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """
    Fetches real-time pollutants from OpenMeteo Air Quality API.
    Converts units from OpenMeteo metric standards to EPA standards:
    - PM2.5, PM10: ug/m3
    - O3: ug/m3 -> ppb (div 1.962)
    - NO2: ug/m3 -> ppb (div 1.880)
    - SO2: ug/m3 -> ppb (div 2.616)
    - CO: ug/m3 -> ppm (div 1145.0)
    """
    if lat is None or lon is None:
        coords = get_city_coords(city_name)
        if not coords:
            return None
        lat, lon = coords

    url = (
        "https://air-quality-api.open-meteo.com/v1/air-quality"
        f"?latitude={lat}&longitude={lon}"
        "&current=us_aqi,pm2_5,pm10,ozone,nitrogen_dioxide,sulphur_dioxide,carbon_monoxide"
        "&hourly=us_aqi&forecast_days=1"
    )

    try:
        resp = requests.get(url, timeout=5)
        if resp.status_code != 200:
            return None

        data = resp.json()
        current = data.get("current", {})
        if not current:
            return None

        hourly = data.get("hourly", {})
        times = hourly.get("time", [])[:24]
        aqi_series = hourly.get("us_aqi", [])[:24]
        forecast = [
            {"time": str(t)[-5:], "aqi": int(v or 0)}
            for t, v in zip(times, aqi_series)
        ]

        # Conversion to match EPA standard units
        pm25 = float(current.get("pm2_5", 0.0) or 0.0)
        pm10 = float(current.get("pm10", 0.0) or 0.0)
        o3_raw = float(current.get("ozone", 0.0) or 0.0)
        no2_raw = float(current.get("nitrogen_dioxide", 0.0) or 0.0)
        so2_raw = float(current.get("sulphur_dioxide", 0.0) or 0.0)
        co_raw = float(current.get("carbon_monoxide", 0.0) or 0.0)

        concs = {
            "PM2.5": round(pm25, 1),
            "PM10":  round(pm10, 1),
            "O3":    round(o3_raw / 1.962, 1),
            "NO2":   round(no2_raw / 1.880, 1),
            "SO2":   round(so2_raw / 2.616, 1),
            "CO":    round(co_raw / 1145.0, 2)
        }

        return {
            "city": city_name.strip().title(),
            "source": "openmeteo",
            "us_aqi": current.get("us_aqi"),
            "concs": concs,
            "forecast": forecast
        }
    except Exception:
        return None
