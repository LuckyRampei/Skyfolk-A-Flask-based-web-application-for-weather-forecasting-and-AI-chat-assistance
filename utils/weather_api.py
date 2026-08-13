"""
Weather data layer.

Primary provider : OpenWeatherMap (needs OPENWEATHER_API_KEY)
Fallback provider: Open-Meteo (no key, CORS/keyless) — so the app always works.

`get_weather(city)` returns a normalized dict the templates can render directly,
shaped around the four time-of-day BANDS from the design:
    morning / day / evening / night
"""
from __future__ import annotations
import requests
from collections import Counter

from config import Config
from utils.icons import icon_for, svg

OWM_BASE = "https://api.openweathermap.org/data/2.5"
OM_GEO = "https://geocoding-api.open-meteo.com/v1/search"
OM_FORECAST = "https://api.open-meteo.com/v1/forecast"

# Hours we sample for each band (local time).
BAND_HOURS = {"morning": 9, "day": 15, "evening": 19, "night": 23}
BAND_LABELS = {"morning": "Morning", "day": "Day", "evening": "Evening", "night": "Night"}

_COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


class WeatherError(Exception):
    """Raised with a user-friendly message when weather can't be fetched."""


def _geocode(query: str) -> dict | None:
    """Resolve a place to its first geocoding hit, tolerant of extra qualifiers.

    The Open-Meteo geocoder matches a single place name, so 'Senapati, Manipur'
    won't resolve directly — we progressively try simpler forms.
    """
    seen = set()
    candidates = [query]
    if "," in query:
        candidates.append(query.split(",")[0].strip())   # 'Senapati, Manipur' -> 'Senapati'
    candidates.append(query.split()[0].strip() if query.split() else query)  # first token
    for name in candidates:
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        try:
            res = requests.get(OM_GEO, params={"name": name, "count": 1},
                               timeout=Config.REQUEST_TIMEOUT).json()
        except requests.RequestException:
            continue
        if res.get("results"):
            return res["results"][0]
    return None


# ----------------------------- helpers --------------------------------------
def _compass(deg) -> str:
    try:
        return _COMPASS[round(float(deg) / 45) % 8]
    except (TypeError, ValueError):
        return "—"


def _unit_symbol() -> str:
    return "°C" if Config.UNITS == "metric" else "°F"


def _mood(condition: str, is_night: bool = False) -> str:
    """Map a condition to a 'weather mood' slug used to colour the band."""
    c = (condition or "").lower()
    if "thunder" in c or "storm" in c:
        return "storm"
    if "snow" in c:
        return "snow"
    if "rain" in c or "drizzle" in c or "shower" in c:
        return "rain"
    if "fog" in c or "mist" in c or "haze" in c:
        return "fog"
    if "cloud" in c or "overcast" in c:
        return "cloudy"
    # clear-ish
    if is_night:
        return "clear-night"
    if "mostly" in c or "partly" in c:
        return "mostly-sunny"
    return "sunny"


def _band_for_hour(h: int) -> str:
    """Which time-of-day band an hour (0-23) belongs to."""
    if 6 <= h < 12:
        return "morning"
    if 12 <= h < 18:
        return "day"
    if 18 <= h < 22:
        return "evening"
    return "night"          # 22, 23, 0-5


_SEVERITY = {"Thunderstorm": 5, "Snow": 4, "Rain": 3, "Fog": 2,
             "Cloudy": 1, "Mostly Sunny": 0, "Clear": 0}


def _dominant(conditions: list, fallback: str) -> str:
    """A band's representative condition: surface precipitation when it covers a
    meaningful share of the band's hours, otherwise use the most common one."""
    if not conditions:
        return fallback
    counts = Counter(conditions)
    n = len(conditions)
    wet = [c for c in counts if c in ("Rain", "Snow", "Thunderstorm")]
    if wet:
        worst = max(wet, key=lambda c: (_SEVERITY.get(c, 0), counts[c]))
        if counts[worst] / n >= 0.3:        # >=30% of hours are wet
            return worst
    return counts.most_common(1)[0][0]


def _band(key, temp, condition, is_night=False, active=False, extra=None):
    icon = icon_for(condition, is_night)
    b = {
        "key": key,
        "label": BAND_LABELS[key],
        "temp": None if temp is None else round(temp),
        "condition": condition,
        "icon": icon,
        "icon_svg": svg(icon),
        "mood": _mood(condition, is_night),
        "active": active,
    }
    if extra:
        b.update(extra)
    return b


def _wmo_to_condition(code: int) -> str:
    """Open-Meteo WMO weather code -> human condition label."""
    if code == 0:
        return "Clear"
    if code in (1, 2):
        return "Mostly Sunny"
    if code == 3:
        return "Cloudy"
    if code in (45, 48):
        return "Fog"
    if code >= 95:
        return "Thunderstorm"
    if 71 <= code <= 77 or code in (85, 86):
        return "Snow"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "Rain"
    return "Cloudy"


# --------------------------- OpenWeatherMap ---------------------------------
def _owm(city: str) -> dict:
    key = Config.OPENWEATHER_API_KEY
    params = {"q": city, "appid": key, "units": Config.UNITS}
    cur = requests.get(f"{OWM_BASE}/weather", params=params,
                       timeout=Config.REQUEST_TIMEOUT)
    if cur.status_code == 404:
        raise WeatherError(f"Couldn't find “{city}”. Check the spelling and try again.")
    if cur.status_code == 401:
        raise WeatherError("Weather key was rejected. Verify OPENWEATHER_API_KEY.")
    cur.raise_for_status()
    c = cur.json()

    condition = c["weather"][0]["main"]
    is_night = c["weather"][0]["icon"].endswith("n")
    wind_speed = round(c.get("wind", {}).get("speed", 0) * 2.237)  # m/s -> mph
    current = {
        "temp": round(c["main"]["temp"]),
        "condition": condition,
        "desc": c["weather"][0]["description"].title(),
        "humidity": c["main"]["humidity"],
        "wind": f"{_compass(c.get('wind', {}).get('deg'))} {wind_speed} mph",
        "icon": icon_for(condition, is_night),
    }
    current["icon_svg"] = svg(current["icon"])

    # Build bands + per-band hours + a daily outlook from the 3-hourly forecast.
    bands_temp = {}
    band_cells = {"morning": [], "day": [], "evening": [], "night": []}
    band_conds = {"morning": [], "day": [], "evening": [], "night": []}
    by_date = {}
    daily = []
    try:
        fc = requests.get(f"{OWM_BASE}/forecast", params=params,
                          timeout=Config.REQUEST_TIMEOUT).json()
        for item in fc.get("list", []):
            hour = int(item["dt_txt"][11:13])
            for key, target in BAND_HOURS.items():
                if abs(hour - target) <= 1 and key not in bands_temp:
                    bands_temp[key] = item["main"]["temp"]
            d = item["dt_txt"][:10]
            by_date.setdefault(d, {"temps": [], "conds": []})
            by_date[d]["temps"].append(item["main"]["temp"])
            by_date[d]["conds"].append(item["weather"][0]["main"])
        for item in fc.get("list", [])[:8]:         # next ~24h, 3-hourly steps
            hour = int(item["dt_txt"][11:13])
            cond = item["weather"][0]["main"]
            night = item["weather"][0]["icon"].endswith("n")
            key = _band_for_hour(hour)
            band_cells[key].append({
                "time": item["dt_txt"][11:16],
                "temp": round(item["main"]["temp"]),
                "icon_svg": svg(icon_for(cond, night)),
                "mood": _mood(cond, night),
            })
            band_conds[key].append(cond)

        from datetime import date, datetime
        today = date.today()
        for d in sorted(by_date)[:8]:
            info = by_date[d]
            dt = datetime.strptime(d, "%Y-%m-%d").date()
            dcond = _dominant(info["conds"], info["conds"][0])
            daily.append({
                "day": "Today" if dt == today else dt.strftime("%a"),
                "date": dt.strftime("%b %d"),
                "tmax": round(max(info["temps"])),
                "tmin": round(min(info["temps"])),
                "icon_svg": svg(icon_for(dcond, False)),
            })
    except Exception:
        pass

    bands = []
    for key in ("morning", "day", "evening", "night"):
        t = bands_temp.get(key, c["main"]["temp"])
        bcond = _dominant(band_conds[key], condition)
        active = key == "day"
        extra = {} if not active else {
            "desc": bcond, "wind": current["wind"],
            "humidity": current["humidity"],
        }
        b = _band(key, t, bcond, key == "night", active, extra)
        b["hourly"] = band_cells[key]
        bands.append(b)

    return {
        "city": f"{c['name']}, {c['sys']['country']}",
        "units": _unit_symbol(),
        "current": current,
        "bands": bands,
        "daily": daily,
        "source": "OpenWeatherMap",
    }


# ------------------------------ Open-Meteo ----------------------------------
def _open_meteo(city: str) -> dict:
    g = _geocode(city)
    if not g:
        raise WeatherError(f"Couldn't find “{city}”. Check the spelling and try again.")

    temp_unit = "celsius" if Config.UNITS == "metric" else "fahrenheit"
    resp = requests.get(OM_FORECAST, params={
        "latitude": g["latitude"], "longitude": g["longitude"],
        "current": "temperature_2m,weather_code,wind_speed_10m,wind_direction_10m,relative_humidity_2m,is_day",
        "hourly": "temperature_2m,weather_code,is_day",
        "daily": "temperature_2m_max,temperature_2m_min,weather_code",
        "temperature_unit": temp_unit, "wind_speed_unit": "mph",
        "timezone": "auto", "forecast_days": 8,
    }, timeout=Config.REQUEST_TIMEOUT)

    try:
        fc = resp.json()
    except ValueError:
        raise WeatherError("Weather service returned an unreadable response. Please try again.")

    if resp.status_code != 200 or fc.get("error"):
        reason = fc.get("reason", f"HTTP {resp.status_code}")
        raise WeatherError(f"Couldn't fetch weather for “{city}” right now ({reason}).")

    if "current" not in fc or "hourly" not in fc or "daily" not in fc:
        raise WeatherError(f"Weather data for “{city}” was incomplete. Please try again.")

    cur = fc["current"]
    condition = _wmo_to_condition(cur["weather_code"])
    is_night = cur.get("is_day", 1) == 0
    current = {
        "temp": round(cur["temperature_2m"]),
        "condition": condition,
        "desc": condition,
        "humidity": cur["relative_humidity_2m"],
        "wind": f"{_compass(cur['wind_direction_10m'])} {round(cur['wind_speed_10m'])} mph",
        "icon": icon_for(condition, is_night),
    }
    current["icon_svg"] = svg(current["icon"])

    hours = fc["hourly"]["time"]
    temps = fc["hourly"]["temperature_2m"]
    codes = fc["hourly"]["weather_code"]
    isday = fc["hourly"].get("is_day", [1] * len(hours))

    # Map today's hourly temps to band hours (first 24 entries only).
    by_hour = {int(hours[i][11:13]): temps[i] for i in range(min(24, len(hours)))}

    # Bucket today's hours into their time-of-day band.
    band_cells = {"morning": [], "day": [], "evening": [], "night": []}
    band_conds = {"morning": [], "day": [], "evening": [], "night": []}
    for i in range(min(24, len(hours))):
        cond = _wmo_to_condition(codes[i])
        night = isday[i] == 0
        icon = icon_for(cond, night)
        key = _band_for_hour(int(hours[i][11:13]))
        band_cells[key].append({
            "time": hours[i][11:16],
            "temp": round(temps[i]),
            "icon_svg": svg(icon),
            "mood": _mood(cond, night),
        })
        band_conds[key].append(cond)

    bands = []
    for key in ("morning", "day", "evening", "night"):
        t = by_hour.get(BAND_HOURS[key], cur["temperature_2m"])
        bcond = _dominant(band_conds[key], condition)
        active = key == "day"
        extra = {} if not active else {
            "desc": bcond, "wind": current["wind"],
            "humidity": current["humidity"],
        }
        b = _band(key, t, bcond, key == "night", active, extra)
        b["hourly"] = band_cells[key]
        bands.append(b)

    # Multi-day outlook for the daily strip.
    daily = []
    dy = fc.get("daily", {})
    from datetime import date, datetime
    today = date.today()
    for i, iso in enumerate(dy.get("time", [])):
        dt = datetime.strptime(iso, "%Y-%m-%d").date()
        cond = _wmo_to_condition(dy["weather_code"][i])
        daily.append({
            "day": "Today" if dt == today else dt.strftime("%a"),
            "date": dt.strftime("%b %d"),
            "tmax": round(dy["temperature_2m_max"][i]),
            "tmin": round(dy["temperature_2m_min"][i]),
            "icon_svg": svg(icon_for(cond, False)),
        })

    place = ", ".join(filter(None, [g["name"], g.get("country_code")]))
    return {
        "city": place,
        "units": _unit_symbol(),
        "current": current,
        "bands": bands,
        "daily": daily,
        "source": "Open-Meteo",
    }


# ------------------------------- public -------------------------------------
def get_weather(city: str) -> dict:
    """Fetch + normalize weather for a city. Raises WeatherError on failure."""
    city = (city or "").strip()
    if not city:
        raise WeatherError("Please enter a city name.")
    try:
        if Config.OPENWEATHER_API_KEY:
            return _owm(city)
        return _open_meteo(city)
    except WeatherError:
        raise
    except requests.Timeout:
        raise WeatherError("The weather service is slow right now. Please try again.")
    except requests.RequestException:
        # Network/provider hiccup — try the keyless provider before giving up.
        try:
            return _open_meteo(city)
        except WeatherError:
            raise
        except Exception:
            raise WeatherError("Couldn't reach the weather service. Please try again.")


def daily_forecast(city: str, days: int = 4) -> dict:
    """Current conditions + a multi-day daily outlook for `city` (keyless Open-Meteo).

    Used by the chatbot so it can answer weather questions — including
    'tomorrow' — for any city, without the user searching the form first.
    """
    from datetime import date, datetime

    city = (city or "").strip()
    if not city:
        raise WeatherError("Please name a city.")

    g = _geocode(city)
    if not g:
        raise WeatherError(f"Couldn't find “{city}”.")

    temp_unit = "celsius" if Config.UNITS == "metric" else "fahrenheit"
    days = max(1, min(int(days), 7))
    resp = requests.get(OM_FORECAST, params={
        "latitude": g["latitude"], "longitude": g["longitude"],
        "current": "temperature_2m,weather_code,wind_speed_10m,wind_direction_10m,relative_humidity_2m,is_day",
        "daily": "temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max",
        "temperature_unit": temp_unit, "wind_speed_unit": "mph",
        "timezone": "auto", "forecast_days": days,
    }, timeout=Config.REQUEST_TIMEOUT)

    try:
        fc = resp.json()
    except ValueError:
        raise WeatherError("Weather service returned an unreadable response. Please try again.")

    if resp.status_code != 200 or fc.get("error"):
        reason = fc.get("reason", f"HTTP {resp.status_code}")
        raise WeatherError(f"Couldn't fetch weather for “{city}” right now ({reason}).")

    if "current" not in fc or "daily" not in fc:
        raise WeatherError(f"Weather data for “{city}” was incomplete. Please try again.")

    cur = fc["current"]
    current = {
        "temp": round(cur["temperature_2m"]),
        "condition": _wmo_to_condition(cur["weather_code"]),
        "humidity": cur["relative_humidity_2m"],
        "wind": f"{_compass(cur['wind_direction_10m'])} {round(cur['wind_speed_10m'])} mph",
    }

    d = fc["daily"]
    today = date.today()
    out_days = []
    for i, iso in enumerate(d["time"]):
        dt = datetime.strptime(iso, "%Y-%m-%d").date()
        delta = (dt - today).days
        label = "Today" if delta == 0 else "Tomorrow" if delta == 1 else dt.strftime("%A")
        precip = d.get("precipitation_probability_max", [None] * len(d["time"]))[i]
        out_days.append({
            "date": iso,
            "label": label,
            "tmax": round(d["temperature_2m_max"][i]),
            "tmin": round(d["temperature_2m_min"][i]),
            "condition": _wmo_to_condition(d["weather_code"][i]),
            "precip_prob": precip,
        })

    place = ", ".join(filter(None, [g["name"], g.get("country_code")]))
    return {"city": place, "units": _unit_symbol(),
            "current": current, "days": out_days}


def forecast_summary(city: str, days: int = 4) -> str:
    """Compact text outlook for `city`, suitable to hand an LLM as grounding."""
    f = daily_forecast(city, days)
    u = f["units"]
    c = f["current"]
    lines = [f"{f['city']} — now: {c['temp']}{u}, {c['condition']}, "
             f"wind {c['wind']}, humidity {c['humidity']}%."]
    for day in f["days"]:
        pp = "" if day["precip_prob"] is None else f", {day['precip_prob']}% chance of precip"
        lines.append(f"{day['label']} ({day['date']}): {day['condition']}, "
                     f"high {day['tmax']}{u} / low {day['tmin']}{u}{pp}.")
    return "\n".join(lines)


def short_context(weather: dict) -> str:
    """One-line summary handed to the chatbot for grounding."""
    c = weather["current"]
    return (f"{weather['city']}: {c['temp']}{weather['units']}, {c['condition']}, "
            f"wind {c['wind']}, humidity {c['humidity']}%.")
# """
# Weather data layer.

# Primary provider : OpenWeatherMap (needs OPENWEATHER_API_KEY)
# Fallback provider: Open-Meteo (no key, CORS/keyless) — so the app always works.

# `get_weather(city)` returns a normalized dict the templates can render directly,
# shaped around the four time-of-day BANDS from the design:
#     morning / day / evening / night
# """
# from __future__ import annotations
# import requests
# from collections import Counter

# from config import Config
# from utils.icons import icon_for, svg

# OWM_BASE = "https://api.openweathermap.org/data/2.5"
# OM_GEO = "https://geocoding-api.open-meteo.com/v1/search"
# OM_FORECAST = "https://api.open-meteo.com/v1/forecast"

# # Hours we sample for each band (local time).
# BAND_HOURS = {"morning": 9, "day": 15, "evening": 19, "night": 23}
# BAND_LABELS = {"morning": "Morning", "day": "Day", "evening": "Evening", "night": "Night"}

# _COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


# class WeatherError(Exception):
#     """Raised with a user-friendly message when weather can't be fetched."""


# def _geocode(query: str) -> dict | None:
#     """Resolve a place to its first geocoding hit, tolerant of extra qualifiers.

#     The Open-Meteo geocoder matches a single place name, so 'Senapati, Manipur'
#     won't resolve directly — we progressively try simpler forms.
#     """
#     seen = set()
#     candidates = [query]
#     if "," in query:
#         candidates.append(query.split(",")[0].strip())   # 'Senapati, Manipur' -> 'Senapati'
#     candidates.append(query.split()[0].strip() if query.split() else query)  # first token
#     for name in candidates:
#         if not name or name.lower() in seen:
#             continue
#         seen.add(name.lower())
#         try:
#             res = requests.get(OM_GEO, params={"name": name, "count": 1},
#                                timeout=Config.REQUEST_TIMEOUT).json()
#         except requests.RequestException:
#             continue
#         if res.get("results"):
#             return res["results"][0]
#     return None


# # ----------------------------- helpers --------------------------------------
# def _compass(deg) -> str:
#     try:
#         return _COMPASS[round(float(deg) / 45) % 8]
#     except (TypeError, ValueError):
#         return "—"


# def _unit_symbol() -> str:
#     return "°C" if Config.UNITS == "metric" else "°F"


# def _mood(condition: str, is_night: bool = False) -> str:
#     """Map a condition to a 'weather mood' slug used to colour the band."""
#     c = (condition or "").lower()
#     if "thunder" in c or "storm" in c:
#         return "storm"
#     if "snow" in c:
#         return "snow"
#     if "rain" in c or "drizzle" in c or "shower" in c:
#         return "rain"
#     if "fog" in c or "mist" in c or "haze" in c:
#         return "fog"
#     if "cloud" in c or "overcast" in c:
#         return "cloudy"
#     # clear-ish
#     if is_night:
#         return "clear-night"
#     if "mostly" in c or "partly" in c:
#         return "mostly-sunny"
#     return "sunny"


# def _band_for_hour(h: int) -> str:
#     """Which time-of-day band an hour (0-23) belongs to."""
#     if 6 <= h < 12:
#         return "morning"
#     if 12 <= h < 18:
#         return "day"
#     if 18 <= h < 22:
#         return "evening"
#     return "night"          # 22, 23, 0-5


# _SEVERITY = {"Thunderstorm": 5, "Snow": 4, "Rain": 3, "Fog": 2,
#              "Cloudy": 1, "Mostly Sunny": 0, "Clear": 0}


# def _dominant(conditions: list, fallback: str) -> str:
#     """A band's representative condition: surface precipitation when it covers a
#     meaningful share of the band's hours, otherwise use the most common one."""
#     if not conditions:
#         return fallback
#     counts = Counter(conditions)
#     n = len(conditions)
#     wet = [c for c in counts if c in ("Rain", "Snow", "Thunderstorm")]
#     if wet:
#         worst = max(wet, key=lambda c: (_SEVERITY.get(c, 0), counts[c]))
#         if counts[worst] / n >= 0.3:        # >=30% of hours are wet
#             return worst
#     return counts.most_common(1)[0][0]


# def _band(key, temp, condition, is_night=False, active=False, extra=None):
#     icon = icon_for(condition, is_night)
#     b = {
#         "key": key,
#         "label": BAND_LABELS[key],
#         "temp": None if temp is None else round(temp),
#         "condition": condition,
#         "icon": icon,
#         "icon_svg": svg(icon),
#         "mood": _mood(condition, is_night),
#         "active": active,
#     }
#     if extra:
#         b.update(extra)
#     return b


# def _wmo_to_condition(code: int) -> str:
#     """Open-Meteo WMO weather code -> human condition label."""
#     if code == 0:
#         return "Clear"
#     if code in (1, 2):
#         return "Mostly Sunny"
#     if code == 3:
#         return "Cloudy"
#     if code in (45, 48):
#         return "Fog"
#     if code >= 95:
#         return "Thunderstorm"
#     if 71 <= code <= 77 or code in (85, 86):
#         return "Snow"
#     if 51 <= code <= 67 or 80 <= code <= 82:
#         return "Rain"
#     return "Cloudy"


# # --------------------------- OpenWeatherMap ---------------------------------
# def _owm(city: str) -> dict:
#     key = Config.OPENWEATHER_API_KEY
#     params = {"q": city, "appid": key, "units": Config.UNITS}
#     cur = requests.get(f"{OWM_BASE}/weather", params=params,
#                        timeout=Config.REQUEST_TIMEOUT)
#     if cur.status_code == 404:
#         raise WeatherError(f"Couldn't find “{city}”. Check the spelling and try again.")
#     if cur.status_code == 401:
#         raise WeatherError("Weather key was rejected. Verify OPENWEATHER_API_KEY.")
#     cur.raise_for_status()
#     c = cur.json()

#     condition = c["weather"][0]["main"]
#     is_night = c["weather"][0]["icon"].endswith("n")
#     wind_speed = round(c.get("wind", {}).get("speed", 0) * 2.237)  # m/s -> mph
#     current = {
#         "temp": round(c["main"]["temp"]),
#         "condition": condition,
#         "desc": c["weather"][0]["description"].title(),
#         "humidity": c["main"]["humidity"],
#         "wind": f"{_compass(c.get('wind', {}).get('deg'))} {wind_speed} mph",
#         "icon": icon_for(condition, is_night),
#     }
#     current["icon_svg"] = svg(current["icon"])

#     # Build bands + per-band hours + a daily outlook from the 3-hourly forecast.
#     bands_temp = {}
#     band_cells = {"morning": [], "day": [], "evening": [], "night": []}
#     band_conds = {"morning": [], "day": [], "evening": [], "night": []}
#     by_date = {}
#     daily = []
#     try:
#         fc = requests.get(f"{OWM_BASE}/forecast", params=params,
#                           timeout=Config.REQUEST_TIMEOUT).json()
#         for item in fc.get("list", []):
#             hour = int(item["dt_txt"][11:13])
#             for key, target in BAND_HOURS.items():
#                 if abs(hour - target) <= 1 and key not in bands_temp:
#                     bands_temp[key] = item["main"]["temp"]
#             d = item["dt_txt"][:10]
#             by_date.setdefault(d, {"temps": [], "conds": []})
#             by_date[d]["temps"].append(item["main"]["temp"])
#             by_date[d]["conds"].append(item["weather"][0]["main"])
#         for item in fc.get("list", [])[:8]:         # next ~24h, 3-hourly steps
#             hour = int(item["dt_txt"][11:13])
#             cond = item["weather"][0]["main"]
#             night = item["weather"][0]["icon"].endswith("n")
#             key = _band_for_hour(hour)
#             band_cells[key].append({
#                 "time": item["dt_txt"][11:16],
#                 "temp": round(item["main"]["temp"]),
#                 "icon_svg": svg(icon_for(cond, night)),
#                 "mood": _mood(cond, night),
#             })
#             band_conds[key].append(cond)

#         from datetime import date, datetime
#         today = date.today()
#         for d in sorted(by_date)[:8]:
#             info = by_date[d]
#             dt = datetime.strptime(d, "%Y-%m-%d").date()
#             dcond = _dominant(info["conds"], info["conds"][0])
#             daily.append({
#                 "day": "Today" if dt == today else dt.strftime("%a"),
#                 "date": dt.strftime("%b %d"),
#                 "tmax": round(max(info["temps"])),
#                 "tmin": round(min(info["temps"])),
#                 "icon_svg": svg(icon_for(dcond, False)),
#             })
#     except Exception:
#         pass

#     bands = []
#     for key in ("morning", "day", "evening", "night"):
#         t = bands_temp.get(key, c["main"]["temp"])
#         bcond = _dominant(band_conds[key], condition)
#         active = key == "day"
#         extra = {} if not active else {
#             "desc": bcond, "wind": current["wind"],
#             "humidity": current["humidity"],
#         }
#         b = _band(key, t, bcond, key == "night", active, extra)
#         b["hourly"] = band_cells[key]
#         bands.append(b)

#     return {
#         "city": f"{c['name']}, {c['sys']['country']}",
#         "units": _unit_symbol(),
#         "current": current,
#         "bands": bands,
#         "daily": daily,
#         "source": "OpenWeatherMap",
#     }


# # ------------------------------ Open-Meteo ----------------------------------
# def _open_meteo(city: str) -> dict:
#     g = _geocode(city)
#     if not g:
#         raise WeatherError(f"Couldn't find “{city}”. Check the spelling and try again.")

#     temp_unit = "celsius" if Config.UNITS == "metric" else "fahrenheit"
#     fc = requests.get(OM_FORECAST, params={
#         "latitude": g["latitude"], "longitude": g["longitude"],
#         "current": "temperature_2m,weather_code,wind_speed_10m,wind_direction_10m,relative_humidity_2m,is_day",
#         "hourly": "temperature_2m,weather_code,is_day",
#         "daily": "temperature_2m_max,temperature_2m_min,weather_code",
#         "temperature_unit": temp_unit, "wind_speed_unit": "mph",
#         "timezone": "auto", "forecast_days": 8,
#     }, timeout=Config.REQUEST_TIMEOUT).json()

#     cur = fc["current"]
#     condition = _wmo_to_condition(cur["weather_code"])
#     is_night = cur.get("is_day", 1) == 0
#     current = {
#         "temp": round(cur["temperature_2m"]),
#         "condition": condition,
#         "desc": condition,
#         "humidity": cur["relative_humidity_2m"],
#         "wind": f"{_compass(cur['wind_direction_10m'])} {round(cur['wind_speed_10m'])} mph",
#         "icon": icon_for(condition, is_night),
#     }
#     current["icon_svg"] = svg(current["icon"])

#     hours = fc["hourly"]["time"]
#     temps = fc["hourly"]["temperature_2m"]
#     codes = fc["hourly"]["weather_code"]
#     isday = fc["hourly"].get("is_day", [1] * len(hours))

#     # Map today's hourly temps to band hours (first 24 entries only).
#     by_hour = {int(hours[i][11:13]): temps[i] for i in range(min(24, len(hours)))}

#     # Bucket today's hours into their time-of-day band.
#     band_cells = {"morning": [], "day": [], "evening": [], "night": []}
#     band_conds = {"morning": [], "day": [], "evening": [], "night": []}
#     for i in range(min(24, len(hours))):
#         cond = _wmo_to_condition(codes[i])
#         night = isday[i] == 0
#         icon = icon_for(cond, night)
#         key = _band_for_hour(int(hours[i][11:13]))
#         band_cells[key].append({
#             "time": hours[i][11:16],
#             "temp": round(temps[i]),
#             "icon_svg": svg(icon),
#             "mood": _mood(cond, night),
#         })
#         band_conds[key].append(cond)

#     bands = []
#     for key in ("morning", "day", "evening", "night"):
#         t = by_hour.get(BAND_HOURS[key], cur["temperature_2m"])
#         bcond = _dominant(band_conds[key], condition)
#         active = key == "day"
#         extra = {} if not active else {
#             "desc": bcond, "wind": current["wind"],
#             "humidity": current["humidity"],
#         }
#         b = _band(key, t, bcond, key == "night", active, extra)
#         b["hourly"] = band_cells[key]
#         bands.append(b)

#     # Multi-day outlook for the daily strip.
#     daily = []
#     dy = fc.get("daily", {})
#     from datetime import date, datetime
#     today = date.today()
#     for i, iso in enumerate(dy.get("time", [])):
#         dt = datetime.strptime(iso, "%Y-%m-%d").date()
#         cond = _wmo_to_condition(dy["weather_code"][i])
#         daily.append({
#             "day": "Today" if dt == today else dt.strftime("%a"),
#             "date": dt.strftime("%b %d"),
#             "tmax": round(dy["temperature_2m_max"][i]),
#             "tmin": round(dy["temperature_2m_min"][i]),
#             "icon_svg": svg(icon_for(cond, False)),
#         })

#     place = ", ".join(filter(None, [g["name"], g.get("country_code")]))
#     return {
#         "city": place,
#         "units": _unit_symbol(),
#         "current": current,
#         "bands": bands,
#         "daily": daily,
#         "source": "Open-Meteo",
#     }


# # ------------------------------- public -------------------------------------
# def get_weather(city: str) -> dict:
#     """Fetch + normalize weather for a city. Raises WeatherError on failure."""
#     city = (city or "").strip()
#     if not city:
#         raise WeatherError("Please enter a city name.")
#     try:
#         if Config.OPENWEATHER_API_KEY:
#             return _owm(city)
#         return _open_meteo(city)
#     except WeatherError:
#         raise
#     except requests.Timeout:
#         raise WeatherError("The weather service is slow right now. Please try again.")
#     except requests.RequestException:
#         # Network/provider hiccup — try the keyless provider before giving up.
#         try:
#             return _open_meteo(city)
#         except WeatherError:
#             raise
#         except Exception:
#             raise WeatherError("Couldn't reach the weather service. Please try again.")


# def daily_forecast(city: str, days: int = 4) -> dict:
#     """Current conditions + a multi-day daily outlook for `city` (keyless Open-Meteo).

#     Used by the chatbot so it can answer weather questions — including
#     'tomorrow' — for any city, without the user searching the form first.
#     """
#     from datetime import date, datetime

#     city = (city or "").strip()
#     if not city:
#         raise WeatherError("Please name a city.")

#     g = _geocode(city)
#     if not g:
#         raise WeatherError(f"Couldn't find “{city}”.")

#     temp_unit = "celsius" if Config.UNITS == "metric" else "fahrenheit"
#     days = max(1, min(int(days), 7))
#     fc = requests.get(OM_FORECAST, params={
#         "latitude": g["latitude"], "longitude": g["longitude"],
#         "current": "temperature_2m,weather_code,wind_speed_10m,wind_direction_10m,relative_humidity_2m,is_day",
#         "daily": "temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max",
#         "temperature_unit": temp_unit, "wind_speed_unit": "mph",
#         "timezone": "auto", "forecast_days": days,
#     }, timeout=Config.REQUEST_TIMEOUT).json()

#     cur = fc["current"]
#     current = {
#         "temp": round(cur["temperature_2m"]),
#         "condition": _wmo_to_condition(cur["weather_code"]),
#         "humidity": cur["relative_humidity_2m"],
#         "wind": f"{_compass(cur['wind_direction_10m'])} {round(cur['wind_speed_10m'])} mph",
#     }

#     d = fc["daily"]
#     today = date.today()
#     out_days = []
#     for i, iso in enumerate(d["time"]):
#         dt = datetime.strptime(iso, "%Y-%m-%d").date()
#         delta = (dt - today).days
#         label = "Today" if delta == 0 else "Tomorrow" if delta == 1 else dt.strftime("%A")
#         precip = d.get("precipitation_probability_max", [None] * len(d["time"]))[i]
#         out_days.append({
#             "date": iso,
#             "label": label,
#             "tmax": round(d["temperature_2m_max"][i]),
#             "tmin": round(d["temperature_2m_min"][i]),
#             "condition": _wmo_to_condition(d["weather_code"][i]),
#             "precip_prob": precip,
#         })

#     place = ", ".join(filter(None, [g["name"], g.get("country_code")]))
#     return {"city": place, "units": _unit_symbol(),
#             "current": current, "days": out_days}


# def forecast_summary(city: str, days: int = 4) -> str:
#     """Compact text outlook for `city`, suitable to hand an LLM as grounding."""
#     f = daily_forecast(city, days)
#     u = f["units"]
#     c = f["current"]
#     lines = [f"{f['city']} — now: {c['temp']}{u}, {c['condition']}, "
#              f"wind {c['wind']}, humidity {c['humidity']}%."]
#     for day in f["days"]:
#         pp = "" if day["precip_prob"] is None else f", {day['precip_prob']}% chance of precip"
#         lines.append(f"{day['label']} ({day['date']}): {day['condition']}, "
#                      f"high {day['tmax']}{u} / low {day['tmin']}{u}{pp}.")
#     return "\n".join(lines)


# def short_context(weather: dict) -> str:
#     """One-line summary handed to the chatbot for grounding."""
#     c = weather["current"]
#     return (f"{weather['city']}: {c['temp']}{weather['units']}, {c['condition']}, "
#             f"wind {c['wind']}, humidity {c['humidity']}%.")
