"""Optional, feature-flagged Studio v2 Weather Provider Interface with SQLite caching & manual
fallback.

- Disabled by default (`WARDIQ_STUDIO_V2_LIVE_WEATHER=false`); manual weather override is always
  available.
- Explicit city selection only (never requests geolocation on initial page load).
- Caches responses with city, provider, units, timezone, and timestamps; gracefully handles
  timeouts,
  stale forecasts, and unsupported trip dates.
- Never derives warmth or waterproofing from garment appearance.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Protocol

from app.config import FEATURE_V2_LIVE_WEATHER, VALID_WEATHER_IDS
from app.db import StudioDatabase
from app.security import parse_utc_iso, utc_now, utc_now_iso

SUPPORTED_EGYPT_CITIES: dict[str, dict[str, Any]] = {
    "cairo": {"label": "Cairo, EG", "lat": 30.0444, "lon": 31.2357, "timezone": "Africa/Cairo"},
    "alexandria": {
        "label": "Alexandria, EG",
        "lat": 31.2001,
        "lon": 29.9187,
        "timezone": "Africa/Cairo",
    },
    "giza": {"label": "Giza, EG", "lat": 30.0131, "lon": 31.2089, "timezone": "Africa/Cairo"},
    "sharm_el_sheikh": {
        "label": "Sharm El-Sheikh, EG",
        "lat": 27.9158,
        "lon": 34.3299,
        "timezone": "Africa/Cairo",
    },
    "luxor": {"label": "Luxor, EG", "lat": 25.6872, "lon": 32.6396, "timezone": "Africa/Cairo"},
}

CACHE_TTL_MINUTES = 60


@dataclass(frozen=True)
class WeatherForecastResult:
    mode: str  # "manual" | "live_cached" | "live_fresh" | "fallback_manual"
    live_weather_enabled: bool
    city: str | None
    condition_id: str | None
    temp_c: float | None
    units: str
    timezone: str
    provider: str
    fetched_at: str | None
    expires_at: str | None
    is_stale: bool
    note: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "live_weather_enabled": self.live_weather_enabled,
            "city": self.city,
            "condition_id": self.condition_id,
            "temp_c": self.temp_c,
            "units": self.units,
            "timezone": self.timezone,
            "provider": self.provider,
            "fetched_at": self.fetched_at,
            "expires_at": self.expires_at,
            "is_stale": self.is_stale,
            "note": self.note,
        }


class WeatherProvider(Protocol):
    provider_name: str

    def fetch_city_weather(self, city_key: str, *, days_ahead: int = 0) -> dict[str, Any]: ...


def map_temp_and_precip_to_condition(temp_c: float, precipitation_mm: float = 0.0) -> str:
    if precipitation_mm >= 1.0:
        return "rainy"
    if temp_c >= 26.0:
        return "warm"
    if temp_c <= 16.0:
        return "cool"
    return "mild"


def resolve_weather(
    db: StudioDatabase,
    *,
    manual_condition: str | None = None,
    city: str | None = None,
    days_ahead: int = 0,
    provider: WeatherProvider | None = None,
    live_enabled: bool = FEATURE_V2_LIVE_WEATHER,
) -> WeatherForecastResult:
    """Resolve weather with manual override always taking precedence and graceful fallback."""
    if manual_condition:
        clean_cond = manual_condition.strip().lower()
        if clean_cond not in VALID_WEATHER_IDS:
            clean_cond = "mild"
        return WeatherForecastResult(
            mode="manual",
            live_weather_enabled=live_enabled,
            city=city,
            condition_id=clean_cond,
            temp_c=None,
            units="celsius",
            timezone="Africa/Cairo",
            provider="manual_user_selection",
            fetched_at=None,
            expires_at=None,
            is_stale=False,
            note="Manual weather selection active (always overrides automated forecasts).",
        )

    if not live_enabled or not city:
        return WeatherForecastResult(
            mode="manual",
            live_weather_enabled=live_enabled,
            city=city,
            condition_id=None,
            temp_c=None,
            units="celsius",
            timezone="Africa/Cairo",
            provider="manual_fallback",
            fetched_at=None,
            expires_at=None,
            is_stale=False,
            note=(
                "Live weather provider is disabled by feature flag "
                "(WARDIQ_STUDIO_V2_LIVE_WEATHER=false). "
                "Use the manual weather selector instead."
                if not live_enabled
                else "Select a city or choose a manual weather condition."
            ),
        )

    city_key = city.strip().lower().replace(" ", "_")
    if city_key not in SUPPORTED_EGYPT_CITIES:
        return WeatherForecastResult(
            mode="fallback_manual",
            live_weather_enabled=live_enabled,
            city=city,
            condition_id=None,
            temp_c=None,
            units="celsius",
            timezone="Africa/Cairo",
            provider="manual_fallback",
            fetched_at=None,
            expires_at=None,
            is_stale=False,
            note=(
                f"City '{city}' is not in the configured city list. "
                "Please choose a manual weather condition."
            ),
        )

    if days_ahead < 0 or days_ahead > 7:
        return WeatherForecastResult(
            mode="fallback_manual",
            live_weather_enabled=live_enabled,
            city=city_key,
            condition_id=None,
            temp_c=None,
            units="celsius",
            timezone=SUPPORTED_EGYPT_CITIES[city_key]["timezone"],
            provider="manual_fallback",
            fetched_at=None,
            expires_at=None,
            is_stale=False,
            note=(
                "Trip date is outside the 7-day forecast window; "
                "choose a manual weather condition instead."
            ),
        )

    cache_key = f"{city_key}:d{days_ahead}"
    now = utc_now()
    cached_row: dict[str, Any] | None = None
    with db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM weather_cache WHERE cache_key = ?", (cache_key,)
        ).fetchone()
        if row:
            cached_row = dict(row)

    if cached_row and parse_utc_iso(cached_row["expires_at"]) > now:
        return WeatherForecastResult(
            mode="live_cached",
            live_weather_enabled=True,
            city=city_key,
            condition_id=cached_row["condition_id"],
            temp_c=cached_row["temp_c"],
            units=cached_row["units"],
            timezone=cached_row["timezone"],
            provider=cached_row["provider"],
            fetched_at=cached_row["fetched_at"],
            expires_at=cached_row["expires_at"],
            is_stale=False,
            note=(
                f"Cached forecast for {SUPPORTED_EGYPT_CITIES[city_key]['label']} "
                "(manual override always available)."
            ),
        )

    if provider is None:
        return WeatherForecastResult(
            mode="fallback_manual",
            live_weather_enabled=True,
            city=city_key,
            condition_id=cached_row["condition_id"] if cached_row else None,
            temp_c=cached_row["temp_c"] if cached_row else None,
            units="celsius",
            timezone=SUPPORTED_EGYPT_CITIES[city_key]["timezone"],
            provider="unconfigured_provider",
            fetched_at=cached_row["fetched_at"] if cached_row else None,
            expires_at=cached_row["expires_at"] if cached_row else None,
            is_stale=bool(cached_row),
            note=(
                "No approved live weather provider is configured; "
                "falling back cleanly to manual selection."
            ),
        )

    try:
        raw = provider.fetch_city_weather(city_key, days_ahead=days_ahead)
        temp_c = float(raw["temp_c"])
        precip = float(raw.get("precipitation_mm", 0.0))
        cond = map_temp_and_precip_to_condition(temp_c, precip)
        fetched_at = utc_now_iso()
        expires_at = (now + timedelta(minutes=CACHE_TTL_MINUTES)).isoformat(timespec="microseconds")
        tz = str(raw.get("timezone") or SUPPORTED_EGYPT_CITIES[city_key]["timezone"])
        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO weather_cache (
                    cache_key, city, provider, units, timezone,
                    condition_id, temp_c, payload_json, fetched_at, expires_at
                ) VALUES (?, ?, ?, 'celsius', ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    provider = excluded.provider,
                    condition_id = excluded.condition_id,
                    temp_c = excluded.temp_c,
                    payload_json = excluded.payload_json,
                    fetched_at = excluded.fetched_at,
                    expires_at = excluded.expires_at
                """,
                (
                    cache_key,
                    city_key,
                    provider.provider_name,
                    tz,
                    cond,
                    temp_c,
                    json.dumps(raw),
                    fetched_at,
                    expires_at,
                ),
            )
        return WeatherForecastResult(
            mode="live_fresh",
            live_weather_enabled=True,
            city=city_key,
            condition_id=cond,
            temp_c=temp_c,
            units="celsius",
            timezone=tz,
            provider=provider.provider_name,
            fetched_at=fetched_at,
            expires_at=expires_at,
            is_stale=False,
            note=(
                f"Live forecast fetched for {SUPPORTED_EGYPT_CITIES[city_key]['label']} "
                f"({temp_c:.1f}°C)."
            ),
        )
    except Exception:
        return WeatherForecastResult(
            mode="fallback_manual",
            live_weather_enabled=True,
            city=city_key,
            condition_id=cached_row["condition_id"] if cached_row else None,
            temp_c=cached_row["temp_c"] if cached_row else None,
            units="celsius",
            timezone=SUPPORTED_EGYPT_CITIES[city_key]["timezone"],
            provider=cached_row["provider"] if cached_row else "manual_fallback",
            fetched_at=cached_row["fetched_at"] if cached_row else None,
            expires_at=cached_row["expires_at"] if cached_row else None,
            is_stale=bool(cached_row),
            note=(
                "Weather provider timed out or failed; stale cache preserved transparently. "
                "Use manual weather selector."
            ),
        )
