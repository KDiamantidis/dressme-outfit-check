"""Tool 3: get_weather_window — Open-Meteo hourly forecast for the hours you are out."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, Field

from app import http

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = "temperature_2m,apparent_temperature,precipitation_probability,precipitation,wind_speed_10m"
FORECAST_DAYS = 16


class HourRow(BaseModel):
    time: str
    temp_c: float | None = None
    feels_like_c: float | None = None
    rain_probability: int | None = None
    precipitation_mm: float | None = None
    wind_kmh: float | None = None


class WeatherWindow(BaseModel):
    available: bool
    message: str = ""
    timezone: str | None = None
    start: str
    end: str
    hours: list[HourRow] = Field(default_factory=list)
    min_temp_c: float | None = None
    min_feels_like_c: float | None = None
    coldest_time: str | None = None
    max_rain_probability: int | None = None
    wettest_time: str | None = None
    total_precipitation_mm: float | None = None
    max_wind_kmh: float | None = None
    bring: str = ""

    def for_agent(self) -> dict:
        """Compact view for the LLM: summary + at most 12 hourly rows."""
        d = self.model_dump()
        d["hours"] = d["hours"][:12]
        return d


def parse_local(value: str) -> datetime:
    """Parse 'YYYY-MM-DDTHH:MM' (venue local time, no timezone)."""
    return datetime.fromisoformat(value.strip()).replace(tzinfo=None, second=0, microsecond=0)


def make_window(day: str, start_time: str, end_time: str) -> tuple[str, str]:
    """Date + start/end times -> ISO start/end. If end <= start, the night goes past midnight."""
    start = datetime.fromisoformat(f"{day}T{start_time}")
    end = datetime.fromisoformat(f"{day}T{end_time}")
    if end <= start:
        end += timedelta(days=1)
    return start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")


def bring_hint(
    min_feels_like: float | None,
    max_rain_prob: int | None,
    total_precip: float | None,
    max_wind: float | None,
    coldest_time: str | None = None,
) -> str:
    """Short, plain advice from the weather numbers."""
    if min_feels_like is None:
        return ""
    tips: list[str] = []
    when = f" at {coldest_time[11:16]}" if coldest_time and len(coldest_time) >= 16 else ""
    rainy = (max_rain_prob or 0) >= 50 or (total_precip or 0) >= 1.0
    if min_feels_like < -5:
        tips.append(f"Feels like {min_feels_like:.0f}°C{when}: bring a warm winter coat, and think about a hat and gloves")
    elif min_feels_like < 5:
        tips.append(f"Feels like {min_feels_like:.0f}°C{when}: bring a warm coat or jacket")
    elif min_feels_like < 12:
        tips.append(f"Feels like {min_feels_like:.0f}°C{when}: bring a jacket or a warm layer")
    elif min_feels_like < 17:
        tips.append(f"Feels like {min_feels_like:.0f}°C{when}: a light layer is enough")
    else:
        tips.append(f"Mild, about {min_feels_like:.0f}°C{when}: no extra layer needed")
    if rainy:
        tips.append("rain is likely: choose a water-resistant jacket and shoes that can get wet")
    elif (max_rain_prob or 0) >= 25:
        tips.append("small chance of rain")
    if (max_wind or 0) >= 30:
        tips.append("it will be windy: a windproof outer layer helps")
    return "; ".join(tips) + "."


def get_weather_window(lat: float, lng: float, start: str, end: str, *, today: date | None = None) -> WeatherWindow:
    """Hourly weather between start and end (venue local time, ISO 'YYYY-MM-DDTHH:MM')."""
    start_dt, end_dt = parse_local(start), parse_local(end)
    if end_dt <= start_dt:
        end_dt += timedelta(days=1)
    base = WeatherWindow(available=False, start=start_dt.isoformat(timespec="minutes"), end=end_dt.isoformat(timespec="minutes"))

    today = today or datetime.now(timezone.utc).date()
    last_day = today + timedelta(days=FORECAST_DAYS - 1)
    if end_dt.date() < today - timedelta(days=1):
        base.message = "This date is in the past, so there is no forecast."
        return base
    if start_dt.date() > last_day:
        base.message = (
            f"The forecast only goes {FORECAST_DAYS} days ahead (until {last_day.isoformat()}). "
            "Check again closer to the day."
        )
        return base

    resp = http.request(
        "GET",
        FORECAST_URL,
        params={
            "latitude": round(lat, 4),
            "longitude": round(lng, 4),
            "hourly": HOURLY,
            "timezone": "auto",
            "start_date": max(start_dt.date(), today - timedelta(days=1)).isoformat(),
            "end_date": min(end_dt.date(), last_day).isoformat(),
            "wind_speed_unit": "kmh",
        },
    )
    data = resp.json()
    h = data.get("hourly") or {}
    times: list[str] = h.get("time") or []

    window_start = start_dt.replace(minute=0)
    rows: list[HourRow] = []
    for i, t in enumerate(times):
        ts = datetime.fromisoformat(t)
        if window_start <= ts <= end_dt:
            rows.append(
                HourRow(
                    time=t,
                    temp_c=_at(h, "temperature_2m", i),
                    feels_like_c=_at(h, "apparent_temperature", i),
                    rain_probability=_int(_at(h, "precipitation_probability", i)),
                    precipitation_mm=_at(h, "precipitation", i),
                    wind_kmh=_at(h, "wind_speed_10m", i),
                )
            )

    base.timezone = data.get("timezone")
    if not rows:
        base.message = "The forecast has no hours for this time window."
        return base

    temps = [r for r in rows if r.temp_c is not None]
    feels = [r for r in rows if r.feels_like_c is not None]
    probs = [r for r in rows if r.rain_probability is not None]
    coldest = min(feels, key=lambda r: r.feels_like_c) if feels else None
    wettest = max(probs, key=lambda r: r.rain_probability) if probs else None

    base.available = True
    if end_dt.date() > last_day:
        base.message = "The forecast does not cover the whole night yet; this is the part we have."
    base.hours = rows
    base.min_temp_c = min(r.temp_c for r in temps) if temps else None
    base.min_feels_like_c = coldest.feels_like_c if coldest else None
    base.coldest_time = coldest.time if coldest else None
    base.max_rain_probability = wettest.rain_probability if wettest else None
    base.wettest_time = wettest.time if wettest and wettest.rain_probability else None
    base.total_precipitation_mm = round(sum(r.precipitation_mm or 0 for r in rows), 1)
    base.max_wind_kmh = max((r.wind_kmh for r in rows if r.wind_kmh is not None), default=None)
    base.bring = bring_hint(
        base.min_feels_like_c, base.max_rain_probability, base.total_precipitation_mm, base.max_wind_kmh, base.coldest_time
    )
    return base


def _at(h: dict, key: str, i: int):
    values = h.get(key) or []
    return values[i] if i < len(values) else None


def _int(v) -> int | None:
    return int(v) if v is not None else None


GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"


def geocode_city(city: str) -> tuple[float, float, str] | None:
    """City name -> (lat, lng, label) with Open-Meteo's free geocoder. Used when the venue is not found."""
    resp = http.request("GET", GEOCODE_URL, params={"name": city.strip()[:80], "count": 1, "format": "json"})
    results = resp.json().get("results") or []
    if not results:
        return None
    r = results[0]
    label = ", ".join(x for x in (r.get("name"), r.get("country")) if x)
    return float(r["latitude"]), float(r["longitude"]), label
