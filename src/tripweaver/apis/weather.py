"""Open-Meteo weather per city and day, with honest status labels.

* Date within the forecast horizon (``forecast_horizon_days``) → forecast API, status ``forecast``.
* Date beyond the horizon → archive API for the same date one year earlier,
  status ``historical_reference`` (+ ``reference_date``). It is NOT a forecast.
* Date in the past → archive API for that date, status ``historical_reference``.
* API failure → most recent cached response, status ``cached`` (with its ``fetched_at``);
  no cache → status ``unavailable`` with no values. Nothing is ever invented.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

import httpx

from tripweaver.apis.cache import ApiCache
from tripweaver.apis.http import ApiError, get_json
from tripweaver.config import AppConfig, CityConfig, load_app_config
from tripweaver.schemas import WeatherDay

logger = logging.getLogger(__name__)

API = "open-meteo"
_FORECAST_VARS = "temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,weather_code"
_ARCHIVE_VARS = "temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code"

# WMO weather interpretation codes (subset, grouped) → short text.
_WMO = [
    ((0,), "Clear"), ((1, 2), "Partly cloudy"), ((3,), "Overcast"), ((45, 48), "Fog"),
    ((51, 53, 55, 56, 57), "Drizzle"), ((61, 63, 65, 66, 67, 80, 81, 82), "Rain"),
    ((71, 73, 75, 77, 85, 86), "Snow"), ((95, 96, 99), "Thunderstorm"),
]


def describe_code(code: int | None) -> str | None:
    if code is None:
        return None
    return next((text for codes, text in _WMO if code in codes), f"WMO code {code}")


def one_year_earlier(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 February
        return d.replace(year=d.year - 1, day=28)


class WeatherService:
    def __init__(self, cfg: AppConfig | None = None, cache: ApiCache | None = None,
                 client: httpx.Client | None = None):
        self.cfg = cfg or load_app_config()
        self.om = self.cfg.apis["open_meteo"]
        self.cache = cache or ApiCache(self.cfg.path("api_cache"))
        self.client = client

    # -- public ------------------------------------------------------------------------------
    def get_days(self, city: CityConfig, days: list[date], today: date | None = None) -> list[WeatherDay]:
        today = today or date.today()
        horizon = today + timedelta(days=int(self.om["forecast_horizon_days"]) - 1)
        forecast_days = [d for d in days if today <= d <= horizon]
        archive_days = [d for d in days if d not in forecast_days]
        out: dict[date, WeatherDay] = {}
        if forecast_days:
            out.update(self._fetch(city, forecast_days, kind="forecast"))
        if archive_days:
            ref = {d: (one_year_earlier(d) if d > today else d) for d in archive_days}
            out.update(self._fetch(city, archive_days, kind="archive", ref_dates=ref))
        return [out[d] for d in days]

    # -- internals ---------------------------------------------------------------------------
    def _fetch(self, city: CityConfig, days: list[date], kind: str,
               ref_dates: dict[date, date] | None = None) -> dict[date, WeatherDay]:
        ref_dates = ref_dates or {d: d for d in days}
        start, end = min(ref_dates.values()), max(ref_dates.values())
        url = self.om["forecast_url"] if kind == "forecast" else self.om["archive_url"]
        params = {
            "latitude": city.latitude, "longitude": city.longitude,
            "daily": _FORECAST_VARS if kind == "forecast" else _ARCHIVE_VARS,
            "timezone": self.cfg.destination.timezone,
            "start_date": start.isoformat(), "end_date": end.isoformat(),
        }
        key = f"{kind}|{city.latitude},{city.longitude}|{start}|{end}"
        ttl = timedelta(hours=float(self.om["cache_ttl_hours"])) if kind == "forecast" else None
        status = "forecast" if kind == "forecast" else "historical_reference"

        hit = self.cache.get(API, key, max_age=ttl)
        if hit:
            data, fetched_at = hit
        else:
            try:
                data = get_json(url, params, self.cfg.apis["timeout_s"], self.cfg.apis["retries"], self.client)
                fetched_at = self.cache.put(API, key, data)
            except ApiError as exc:
                stale = self.cache.get(API, key)
                if stale is None:
                    logger.warning("Weather unavailable for %s: %s", city.name, exc)
                    return {d: WeatherDay(date=d, city=city.name, status="unavailable",
                                          summary="Weather data unavailable") for d in days}
                data, fetched_at = stale
                status = "cached"

        daily = data.get("daily", {})
        by_date = {date.fromisoformat(t): i for i, t in enumerate(daily.get("time", []))}
        result: dict[date, WeatherDay] = {}
        for d in days:
            i = by_date.get(ref_dates[d])
            if i is None:
                result[d] = WeatherDay(date=d, city=city.name, status="unavailable",
                                       summary="No data returned for this date")
                continue
            result[d] = self._to_day(city.name, d, ref_dates[d], daily, i, status, fetched_at)
        return result

    def _to_day(self, city, d, ref, daily, i, status, fetched_at) -> WeatherDay:
        def val(name):
            arr = daily.get(name)
            return arr[i] if arr and i < len(arr) else None

        prob, mm, code = val("precipitation_probability_max"), val("precipitation_sum"), val("weather_code")
        rainy = ((prob is not None and prob > self.om["rain_probability_threshold_pct"])
                 or (mm is not None and mm > self.om["rain_mm_threshold"]))
        known = prob is not None or mm is not None
        summary = describe_code(code)
        if status == "historical_reference":
            summary = f"{summary or 'n/a'} (observed on {ref.isoformat()}, not a forecast)"
        return WeatherDay(
            date=d, city=city, status=status, t_min_c=val("temperature_2m_min"),
            t_max_c=val("temperature_2m_max"), precip_probability_pct=prob, precip_mm=mm,
            weather_code=code, summary=summary, outdoor_suitable=(not rainy) if known else None,
            fetched_at=fetched_at, reference_date=ref if ref != d else None,
        )
