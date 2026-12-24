"""
WAQI (AQICN) API client.
Corresponds to WaqiClient.java in the Java project.
"""

import requests
import urllib.parse
from typing import Optional, Dict, Any, List

DEFAULT_CITIES = ["Yangon", "Mandalay", "Naypyidaw", "Taunggyi", "Mawlamyine"]


def fetch_waqi_city(city_name: str, token: str) -> Optional[Dict[str, Any]]:
    """
    Fetches real-time air quality metrics for a single city from WAQI.
    Extracts individual pollutant concentrations (iaqi).
    """
    if not token or not token.strip():
        return None

    safe_city = urllib.parse.quote(city_name.strip())
    url = f"https://api.waqi.info/feed/{safe_city}/?token={token.strip()}"

    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code != 200:
            return None

        result = resp.json()
        if result.get("status") != "ok":
            return None

        data = result.get("data", {})
        aqi = data.get("aqi", 0)
        if not aqi or aqi <= 0:
            return None

        iaqi = data.get("iaqi", {})
        concs = {
            "PM2.5": float(iaqi.get("pm25", {}).get("v", 0.0) or 0.0),
            "PM10":  float(iaqi.get("pm10", {}).get("v", 0.0) or 0.0),
            "O3":    float(iaqi.get("o3", {}).get("v", 0.0) or 0.0),
            "NO2":   float(iaqi.get("no2", {}).get("v", 0.0) or 0.0),
            "SO2":   float(iaqi.get("so2", {}).get("v", 0.0) or 0.0),
            "CO":    float(iaqi.get("co", {}).get("v", 0.0) or 0.0)
        }

        return {
            "city": city_name.strip().title(),
            "source": "waqi",
            "waqi_aqi": aqi,
            "concs": concs
        }
    except Exception:
        return None


def fetch_all_waqi(cities: List[str], token: str) -> List[Dict[str, Any]]:
    """Fetches readings for multiple cities."""
    results = []
    for city in cities:
        res = fetch_waqi_city(city, token)
        if res:
            results.append(res)
    return results
