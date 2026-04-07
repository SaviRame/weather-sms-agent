from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Final, Optional

import requests


FORECAST_URL: Final[str] = "https://api.open-meteo.com/v1/forecast"
REQUEST_TIMEOUT_SECONDS: Final[int] = 20
OPEN_METEO_TIMEZONE: Final[str] = "Etc/GMT+8"

# Fixed PST year-round (UTC-8), ignoring DST by requirement.
PST: Final[timezone] = timezone(timedelta(hours=-8), name="PST")


@dataclass(frozen=True)
class WeatherSummary:
    high_temp: float
    low_temp: float
    rain_probability_percent: int
    uv_min_3pm_to_7pm: Optional[float]
    uv_max_3pm_to_7pm: Optional[float]


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        raise ValueError(f"Missing required environment variable: {name}")
    return value.strip()


def _parse_float(name: str, raw: str) -> float:
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {name}: expected a number, got {raw!r}") from exc


def _normalize_units(raw: str) -> str:
    units = raw.strip().lower()
    if units not in {"imperial", "metric"}:
        raise ValueError("UNITS must be 'imperial' or 'metric'")
    return units


def _format_temp(temp: float, units: str) -> str:
    symbol = "°F" if units == "imperial" else "°C"
    return f"{round(temp)}{symbol}"


def _parse_bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def get_weather(*, lat: float, lon: float, units: str) -> WeatherSummary:
    print("Fetching weather from Open-Meteo...")
    temperature_unit = "fahrenheit" if units == "imperial" else "celsius"
    params = {
        "latitude": lat,
        "longitude": lon,
        "temperature_unit": temperature_unit,
        "timezone": OPEN_METEO_TIMEZONE,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,uv_index_max",
        "hourly": "uv_index",
    }

    try:
        response = requests.get(FORECAST_URL, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise RuntimeError(f"Open-Meteo request failed: {exc}") from exc

    if response.status_code != 200:
        body_snippet = response.text[:500].replace("\n", " ").strip()
        raise RuntimeError(f"Open-Meteo error {response.status_code}: {body_snippet}")

    try:
        data: dict = response.json()
    except ValueError as exc:
        raise RuntimeError("Open-Meteo returned non-JSON response") from exc

    daily = data.get("daily", {})
    daily_times = daily.get("time", []) if isinstance(daily, dict) else []
    daily_highs = daily.get("temperature_2m_max", []) if isinstance(daily, dict) else []
    daily_lows = daily.get("temperature_2m_min", []) if isinstance(daily, dict) else []
    daily_pop = daily.get("precipitation_probability_max", []) if isinstance(daily, dict) else []

    if not isinstance(daily_times, list) or not daily_times:
        raise RuntimeError("Open-Meteo response missing daily forecast data")

    target_date = datetime.now(PST).strftime("%Y-%m-%d")
    day_index = _find_day_index(daily_times, target_date)
    if day_index is None:
        raise RuntimeError(f"Open-Meteo response missing target day {target_date}")

    high = _number_at_index(daily_highs, day_index)
    low = _number_at_index(daily_lows, day_index)
    if high is None or low is None:
        raise RuntimeError("Open-Meteo response missing today's high/low temperatures")

    pop = _number_at_index(daily_pop, day_index)
    rain_probability_percent = int(round(pop)) if pop is not None else 0

    uv_min, uv_max = _uv_range_3pm_to_7pm_pst(data)
    return WeatherSummary(
        high_temp=high,
        low_temp=low,
        rain_probability_percent=rain_probability_percent,
        uv_min_3pm_to_7pm=uv_min,
        uv_max_3pm_to_7pm=uv_max,
    )


def _find_day_index(day_list: list, target_day: str) -> Optional[int]:
    for index, value in enumerate(day_list):
        if value == target_day:
            return index
    return None


def _number_at_index(values: list, index: int) -> Optional[float]:
    if not isinstance(values, list):
        return None
    if index < 0 or index >= len(values):
        return None
    value = values[index]
    if not isinstance(value, (int, float)):
        return None
    return float(value)


def _uv_range_3pm_to_7pm_pst(data: dict) -> tuple[Optional[float], Optional[float]]:
    hourly = data.get("hourly", {})
    times = hourly.get("time", []) if isinstance(hourly, dict) else []
    uv_values = hourly.get("uv_index", []) if isinstance(hourly, dict) else []
    if not isinstance(times, list) or not isinstance(uv_values, list):
        return _daily_uv_fallback(data)

    now_pst = datetime.now(PST)
    target_date = now_pst.date()  # "current calendar day" in PST by requirement

    selected_uv_values: list[float] = []
    for index, time_text in enumerate(times):
        if not isinstance(time_text, str):
            continue
        try:
            dt_pst = datetime.strptime(time_text, "%Y-%m-%dT%H:%M").replace(tzinfo=PST)
        except ValueError:
            continue
        if dt_pst.date() != target_date:
            continue
        if not (15 <= dt_pst.hour <= 19):
            continue

        if index >= len(uv_values):
            continue
        uvi = uv_values[index]
        if not isinstance(uvi, (int, float)):
            continue
        selected_uv_values.append(float(uvi))

    if selected_uv_values:
        return min(selected_uv_values), max(selected_uv_values)

    return _daily_uv_fallback(data)


def _daily_uv_fallback(data: dict) -> tuple[Optional[float], Optional[float]]:
    daily = data.get("daily", {})
    daily_times = daily.get("time", []) if isinstance(daily, dict) else []
    daily_uv = daily.get("uv_index_max", []) if isinstance(daily, dict) else []
    target_day = datetime.now(PST).strftime("%Y-%m-%d")
    day_index = _find_day_index(daily_times, target_day) if isinstance(daily_times, list) else None
    if day_index is None:
        return None, None
    uv_value = _number_at_index(daily_uv, day_index) if isinstance(daily_uv, list) else None
    if uv_value is None:
        return None, None
    return uv_value, uv_value


def build_message(weather: WeatherSummary, *, units: str) -> str:
    high = _format_temp(weather.high_temp, units)
    low = _format_temp(weather.low_temp, units)
    rain = f"{max(0, min(100, weather.rain_probability_percent))}%"

    uv_min = weather.uv_min_3pm_to_7pm
    uv_max = weather.uv_max_3pm_to_7pm
    if uv_min is None or uv_max is None:
        uv_part = "UV N/A (3–7pm PST)"
        uv_max_for_rules = None
    else:
        uv_min_r = round(uv_min, 1)
        uv_max_r = round(uv_max, 1)
        uv_max_for_rules = uv_max_r
        if uv_min_r == uv_max_r:
            uv_part = f"UV {uv_max_r:g} (3–7pm PST)"
        else:
            uv_part = f"UV {uv_min_r:g}–{uv_max_r:g} (3–7pm PST)"

    suggestions: list[str] = []

    if uv_max_for_rules is not None and 3 <= uv_max_for_rules <= 7:
        suggestions.append("Wear sunscreen.")

    if weather.rain_probability_percent >= 50:
        suggestions.append("Bring an umbrella.")

    if units == "imperial" and weather.high_temp > 90:
        suggestions.append("Stay hydrated.")
    if units == "metric" and weather.high_temp > 32:
        suggestions.append("Stay hydrated.")

    base = f"Good morning! High {high}, low {low}, rain {rain}, {uv_part}."
    if suggestions:
        return f"{base} {' '.join(suggestions)}"
    return base


def send_sms(
    message: str,
    *,
    account_sid: str,
    auth_token: str,
    from_number: str,
    to_number: str,
) -> str:
    print("Sending SMS via Twilio...")
    try:
        from twilio.rest import Client
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Twilio SDK is not installed. Install dependencies with: pip install -r requirements.txt"
        ) from exc

    client = Client(account_sid, auth_token)
    msg = client.messages.create(body=message, from_=from_number, to=to_number)
    print(f"SMS sent. Twilio SID: {msg.sid}")
    return str(msg.sid)


def main() -> int:
    dry_run = _parse_bool_env("DRY_RUN", default=False)

    try:
        lat = _parse_float("LAT", _require_env("LAT"))
        lon = _parse_float("LON", _require_env("LON"))
        units = _normalize_units(_require_env("UNITS"))
        account_sid = ""
        auth_token = ""
        from_number = ""
        to_number = ""
        if not dry_run:
            account_sid = _require_env("TWILIO_ACCOUNT_SID")
            auth_token = _require_env("TWILIO_AUTH_TOKEN")
            from_number = _require_env("TWILIO_FROM_NUMBER")
            to_number = _require_env("TO_NUMBER")
    except ValueError as exc:
        print(f"Config error: {exc}")
        return 2

    try:
        weather = get_weather(lat=lat, lon=lon, units=units)
        message = build_message(weather, units=units)
        print(f"Message: {message}")
        if dry_run:
            print("DRY_RUN enabled: skipping Twilio send.")
        else:
            send_sms(
                message,
                account_sid=account_sid,
                auth_token=auth_token,
                from_number=from_number,
                to_number=to_number,
            )
    except Exception as exc:
        print(f"Run failed: {exc}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
