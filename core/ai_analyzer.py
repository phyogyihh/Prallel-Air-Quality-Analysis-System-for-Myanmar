"""
AI Air Quality Dataset Analyzer & Daily Recommendation Engine.
Analyzes pollutant distributions, detects pollution spikes, and generates
bilingual (English & Myanmar) insights and daily recommendations.
"""

from typing import List, Dict, Any
from core import i18n
from core.aqi_engine import POLLUTANTS, UNITS, calculate_sub_index


def get_risk_tier(aqi: int) -> str:
    if aqi <= 50:
        return "good"
    if aqi <= 100:
        return "moderate"
    if aqi <= 150:
        return "usg"
    if aqi <= 200:
        return "unhealthy"
    return "severe"


def build_daily_recommendation(aqi: int, dominant: str = "PM2.5", locale: str = "en") -> Dict[str, str]:
    """Returns localized headline and daily recommendation message for any AQI & dominant pollutant."""
    lang = i18n.normalize_locale(locale)
    risk_tier = get_risk_tier(aqi)

    if lang == "my":
        headlines = {
            "good": "လေထုအရည်အသွေး ကောင်းမွန်နေပါသည်",
            "moderate": "လေထုအရည်အသွေး အသင့်အတင့် ရှိပါသည်",
            "usg": "ထိခိုက်လွယ်သူများအတွက် သတိပြုရန် အဆင့်",
            "unhealthy": "လေထုညစ်ညမ်းမှု မြင့်မားနေပါသည်",
            "severe": "အရေးပေါ် လေထုညစ်ညမ်းမှု သတိပေးချက်"
        }
        recommendations = {
            "good": f"ယနေ့ အကြံပြုချက်- လေထုသန့်ရှင်းကောင်းမွန်ပါသည် (AQI {aqi})။ ပြင်ပလေ့ကျင့်ခန်းနှင့် လှုပ်ရှားမှုများကို စိတ်ချလက်ချ ပြုလုပ်နိုင်ပါသည်။",
            "moderate": f"ယနေ့ အကြံပြုချက်- လေထုအသင့်အတင့်ရှိပါသည် (AQI {aqi})။ {dominant} ဓာတ်ငွေ့/အမှုန်ကြောင့် ပန်းနာရင်ကျပ်ရှိသူများ ပြင်ပတွင် အချိန်ကြာမြင့်စွာ နေခြင်းကို လျှော့ချပါ။",
            "usg": f"ယနေ့ အကြံပြုချက်- ထိခိုက်လွယ်သူများအတွက် မသင့်တော်ပါ (AQI {aqi})။ ကလေးများနှင့် သက်ကြီးရွယ်အိုများ Mask တပ်ဆင်ပြီး ပြင်ပလှုပ်ရှားမှု လျှော့ချသင့်ပါသည်။",
            "unhealthy": f"ယနေ့ အကြံပြုချက်- လေထုညစ်ညမ်းနေပါသည် (AQI {aqi}, အဓိက: {dominant})။ အပြင်ထွက်လျှင် N95 Mask တပ်ဆင်ပါ၊ ပြတင်းပေါက်များ ပိတ်ထားပါ။",
            "severe": f"ယနေ့ အကြံပြုချက်- အန္တရာယ်ရှိသော လေထုအဆင့် ဖြစ်ပါသည် (AQI {aqi})။ အိမ်တွင်း၌သာ နေထိုင်ပြီး Air Purifier ဖွင့်ထားရန် အကြံပြုပါသည်။"
        }
    else:
        headlines = {
            "good": "Clean & Healthy Air Profile",
            "moderate": "Moderate Air Quality Detected",
            "usg": "Elevated Risk for Sensitive Groups",
            "unhealthy": "High Pollution Concentration Alert",
            "severe": "Critical Air Quality Warning"
        }
        recommendations = {
            "good": f"Daily Recommendation: Air quality is clean (AQI {aqi}). Ideal conditions for outdoor exercise and open-window ventilation.",
            "moderate": f"Daily Recommendation: Air quality is moderate (AQI {aqi}). Sensitive individuals should limit prolonged outdoor exertion due to {dominant}.",
            "usg": f"Daily Recommendation: Unhealthy for sensitive groups (AQI {aqi}). Children, elderly, and asthma patients should wear a mask outdoors.",
            "unhealthy": f"Daily Recommendation: High {dominant} levels detected (AQI {aqi}). Wear an N95 mask outdoors and keep indoor windows closed.",
            "severe": f"Daily Recommendation: Hazardous air conditions (AQI {aqi}). Stay indoors, avoid outdoor activity, and use air filtration."
        }

    return {
        "risk_tier": risk_tier,
        "headline": headlines[risk_tier],
        "daily_recommendation": recommendations[risk_tier]
    }


def analyze_dataset(
    rows: List[List[float]],
    combined_aqi: int,
    locale: str = "en"
) -> Dict[str, Any]:
    """
    Performs statistical & pattern analysis on uploaded/ingested sensor rows
    and returns AI insights plus a daily recommendation notification message.
    """
    lang = i18n.normalize_locale(locale)
    total = len(rows)
    if total == 0:
        return {
            "dominant_pollutant": "PM2.5",
            "peak_aqi": 0,
            "unhealthy_pct": 0.0,
            "headline": "No Data" if lang == "en" else "ဒေတာမရှိပါ",
            "analysis": "",
            "daily_recommendation": ""
        }

    sums = [0.0] * 6
    maxs = [0.0] * 6
    unhealthy_count = 0
    peak_aqi = 0
    sub_totals = [0] * 6

    for row in rows:
        row_aqi = 0
        for idx in range(min(len(row), 6)):
            val = float(row[idx] or 0.0)
            sums[idx] += val
            if val > maxs[idx]:
                maxs[idx] = val
            sub = calculate_sub_index(POLLUTANTS[idx], val)
            sub_totals[idx] += sub
            if sub > row_aqi:
                row_aqi = sub
        if row_aqi > peak_aqi:
            peak_aqi = row_aqi
        if row_aqi > 100:
            unhealthy_count += 1

    means = {POLLUTANTS[i]: round(sums[i] / total, 2) for i in range(6)}
    dom_idx = max(range(6), key=lambda i: sub_totals[i])
    dominant = POLLUTANTS[dom_idx]
    dom_mean = means[dominant]
    dom_unit = UNITS[dominant]
    unhealthy_pct = round((unhealthy_count / total) * 100, 1)

    rec = build_daily_recommendation(combined_aqi, dominant, lang)

    if lang == "my":
        analysis = (
            f"စုစုပေါင်း ဒေတာ {total:,} ခုကို AI ဖြင့် စစ်ဆေးရာတွင် "
            f"{dominant} (ပျမ်းမျှ {dom_mean} {dom_unit}) သည် အဓိက ညစ်ညမ်းစေသောအရာ ဖြစ်နေပါသည်။ "
            f"အမြင့်ဆုံး AQI မှာ {peak_aqi} ဖြစ်ပြီး မှတ်တမ်းများ၏ {unhealthy_pct}% သည် AQI 100 ထက် ကျော်လွန်နေပါသည်။"
        )
    else:
        analysis = (
            f"AI analysis across {total:,} sensor records identifies {dominant} "
            f"(mean {dom_mean} {dom_unit}) as the primary pollution driver. "
            f"Peak AQI reached {peak_aqi}, with {unhealthy_pct}% of records exceeding AQI 100."
        )

    return {
        "dominant_pollutant": dominant,
        "dominant_mean": dom_mean,
        "dominant_unit": dom_unit,
        "peak_aqi": peak_aqi,
        "unhealthy_pct": unhealthy_pct,
        "risk_tier": rec["risk_tier"],
        "headline": rec["headline"],
        "analysis": analysis,
        "daily_recommendation": rec["daily_recommendation"]
    }
