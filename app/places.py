"""Weather (Open-Meteo, no key needed), local time, and spoken date formatting."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from calls import set_status
from speech import spoken_clock, spoken_number

LOCAL_TZ = os.environ.get("TZ", "UTC") or "UTC"
DEFAULT_LOCATION = os.environ.get("DEFAULT_LOCATION", "")
UNITS = os.environ.get("WEATHER_UNITS", "fahrenheit").lower()

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HTTP_TIMEOUT = httpx.Timeout(10.0)
USER_AGENT = "aipi-claude-mcp"

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip

WMO_CODES = {
    0: "clear skies", 1: "mostly clear skies", 2: "partly cloudy skies", 3: "overcast skies",
    45: "fog", 48: "freezing fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "light freezing drizzle", 57: "freezing drizzle", 61: "light rain", 63: "rain",
    65: "heavy rain", 66: "light freezing rain", 67: "freezing rain", 71: "light snow",
    73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light rain showers",
    81: "rain showers", 82: "heavy rain showers", 85: "light snow showers",
    86: "heavy snow showers", 95: "a thunderstorm", 96: "a thunderstorm with hail",
    99: "a severe thunderstorm with hail",
}  # fmt: skip


def local_zone() -> ZoneInfo:
    try:
        return ZoneInfo(LOCAL_TZ)
    except ZoneInfoNotFoundError, ValueError:
        return ZoneInfo("UTC")


def _clock(dt: datetime) -> str:
    return spoken_clock(dt.hour, dt.minute)


def spoken_date(dt: datetime) -> str:
    """'Thursday, December 4'."""
    return f"{dt:%A}, {dt:%B} {dt.day}"


def spoken_time(epoch: float | None, zone: ZoneInfo | None = None) -> str | None:
    """'at 3 p m today', 'tomorrow at 9:30 a m', 'on Friday at 9 a m' in the local zone."""
    if epoch is None:
        return None
    zone = zone or local_zone()
    when = datetime.fromtimestamp(epoch, zone)
    days = (when.date() - datetime.now(zone).date()).days
    if days == 0:
        return f"at {_clock(when)} today"
    if days == 1:
        return f"tomorrow at {_clock(when)}"
    if 1 < days < 7:
        return f"on {when:%A} at {_clock(when)}"
    return f"on {spoken_date(when)} at {_clock(when)}"


async def geocode(client: httpx.AsyncClient, place: str) -> dict[str, Any] | None:
    """Best match for 'Chicago', 'Chicago, IL' or 'Paris, France'."""
    parts = [p.strip() for p in place.split(",") if p.strip()]
    if not parts:
        return None
    r = await client.get(GEOCODE_URL, params={"name": parts[0], "count": 10, "language": "en", "format": "json"})
    r.raise_for_status()
    results = r.json().get("results") or []
    if not results:
        return None
    # Each extra part ("IL", "Illinois", "France", "FR") must name the state, region or country.
    qualifiers = [{q.lower(), US_STATES.get(q.upper(), q).lower()} for q in parts[1:]]

    def matches(result: dict[str, Any]) -> bool:
        fields = [str(result.get(k) or "").lower() for k in ("admin1", "admin2", "country", "country_code")]
        return all(
            any(name == f or (len(name) > 2 and name in f) for name in q for f in fields if f) for q in qualifiers
        )

    for result in results:
        if matches(result):
            return result
    if qualifiers:
        return None
    return results[0]


def _place_name(geo: dict[str, Any]) -> str:
    name = geo.get("name", "")
    region = geo.get("admin1") if geo.get("country_code") == "US" else geo.get("country")
    return f"{name}, {region}" if region and region != name else name


async def get_weather(location: str) -> str:
    location = location.strip() or DEFAULT_LOCATION
    if not location:
        set_status("no_location")
        return "Which city should I check the weather for?"
    fahrenheit = UNITS.startswith("f")
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
            geo = await geocode(client, location)
            if not geo:
                set_status("not_found")
                return f"I couldn't find a place called {location}."
            r = await client.get(
                FORECAST_URL,
                params={
                    "latitude": geo["latitude"],
                    "longitude": geo["longitude"],
                    "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "forecast_days": 1,
                    "timezone": "auto",
                    "temperature_unit": "fahrenheit" if fahrenheit else "celsius",
                    "wind_speed_unit": "mph" if fahrenheit else "kmh",
                },
            )
            r.raise_for_status()
            data = r.json()
    except httpx.HTTPError, ValueError, KeyError:
        set_status("upstream_error")
        return "I couldn't get the weather just now."

    try:
        cur, day = data["current"], data["daily"]
        unit = "degrees" if fahrenheit else "degrees Celsius"
        wind_unit = "miles per hour" if fahrenheit else "kilometers per hour"
        sky = WMO_CODES.get(cur.get("weather_code"), "mixed conditions")
        temp, feels = round(cur["temperature_2m"]), round(cur["apparent_temperature"])
        # Short sentences, and "minus 5" rather than "-5", which TTS can drop.
        text = f"In {_place_name(geo)}, it's {spoken_number(temp)} {unit} with {sky}."
        if abs(feels - temp) >= 3:
            text += f" It feels like {spoken_number(feels)}."
        high, low = day["temperature_2m_max"][0], day["temperature_2m_min"][0]
        text += f" Today's high is {spoken_number(high)}, and the low is {spoken_number(low)}."
        rain = day.get("precipitation_probability_max", [None])[0]
        if isinstance(rain, int | float) and rain >= 20:
            text += f" There's a {round(rain)} percent chance of rain or snow."
        wind = cur.get("wind_speed_10m")
        if isinstance(wind, int | float) and wind >= 15:
            text += f" The wind is {round(wind)} {wind_unit}."
        return text
    except KeyError, IndexError, TypeError:
        set_status("bad_data")
        return "I couldn't get the weather just now."


async def get_time(timezone: str) -> str:
    timezone = timezone.strip()
    zone: ZoneInfo | None = None
    label = ""
    if not timezone:
        zone = local_zone()
    else:
        try:
            zone = ZoneInfo(timezone)
            label = timezone.split("/")[-1].replace("_", " ")
        except ZoneInfoNotFoundError, ValueError:
            try:
                async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
                    geo = await geocode(client, timezone)
            except httpx.HTTPError, ValueError:
                set_status("upstream_error")
                return "I couldn't look up that place just now."
            if not geo or not geo.get("timezone"):
                set_status("not_found")
                return f"I don't know the time zone for {timezone}."
            try:
                zone = ZoneInfo(geo["timezone"])
            except ZoneInfoNotFoundError, ValueError:
                set_status("not_found")
                return f"I don't know the time zone for {timezone}."
            label = _place_name(geo)
    now = datetime.now(zone)
    where = f" in {label}" if label else ""
    return f"It's {_clock(now)}{where}. It's {spoken_date(now)}."
