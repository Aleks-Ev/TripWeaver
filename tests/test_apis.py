"""API tests with mocked HTTP (httpx.MockTransport) — no network access."""

from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from tripweaver.apis.cache import ApiCache
from tripweaver.apis.fx import FxService
from tripweaver.apis.weather import WeatherService, one_year_earlier
from tripweaver.config import load_app_config
from tripweaver.schemas import Money

TODAY = date(2026, 12, 9)


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _fail(request):
    return httpx.Response(503)


def _daily(dates, archive=False):
    n = len(dates)
    d = {"time": [x.isoformat() for x in dates], "temperature_2m_max": [12.0] * n,
         "temperature_2m_min": [4.0] * n, "precipitation_sum": [0.0] * (n - 1) + [8.0],
         "weather_code": [1] * (n - 1) + [63]}
    if not archive:
        d["precipitation_probability_max"] = [10] * (n - 1) + [90]
    return {"daily": d}


@pytest.fixture()
def cfg():
    return load_app_config()


@pytest.fixture()
def cache():
    c = ApiCache(":memory:")
    yield c
    c.close()


def test_forecast_and_rain_flag(cfg, cache):
    days = [TODAY, TODAY + timedelta(days=1)]
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, json=_daily(days))

    ws = WeatherService(cfg, cache, _client(handler))
    out = ws.get_days(cfg.city("Tokyo"), days, today=TODAY)
    assert "api.open-meteo.com" in seen[0]
    assert [w.status for w in out] == ["forecast", "forecast"]
    assert out[0].outdoor_suitable is True and out[1].outdoor_suitable is False
    assert out[1].summary == "Rain"
    # second call is served from cache: no new HTTP request
    ws.get_days(cfg.city("Tokyo"), days, today=TODAY)
    assert len(seen) == 1


def test_beyond_horizon_is_historical_reference(cfg, cache):
    far = TODAY + timedelta(days=60)
    ref = one_year_earlier(far)
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, json=_daily([ref], archive=True))

    out = WeatherService(cfg, cache, _client(handler)).get_days(cfg.city("Kyoto"), [far], today=TODAY)
    assert "archive-api" in seen[0]
    w = out[0]
    assert w.status == "historical_reference" and w.reference_date == ref
    assert "not a forecast" in w.summary


def test_weather_failure_without_cache_is_unavailable(cfg, cache):
    out = WeatherService(cfg, cache, _client(_fail)).get_days(cfg.city("Tokyo"), [TODAY], today=TODAY)
    assert out[0].status == "unavailable" and out[0].t_max_c is None


def test_weather_failure_uses_stale_cache(cfg, cache):
    old = datetime.now(timezone.utc) - timedelta(days=2)
    c = cfg.city("Tokyo")
    cache.put("open-meteo", f"forecast|{c.latitude},{c.longitude}|{TODAY}|{TODAY}", _daily([TODAY]), old)
    out = WeatherService(cfg, cache, _client(_fail)).get_days(c, [TODAY], today=TODAY)
    assert out[0].status == "cached" and out[0].fetched_at == old


def test_one_year_earlier_leap_day():
    assert one_year_earlier(date(2028, 2, 29)) == date(2027, 2, 28)


def _fx_handler(req):
    assert req.url.params["from"] == "JPY"
    return httpx.Response(200, json={"amount": 1.0, "base": "JPY", "date": "2026-12-08",
                                     "rates": {"EUR": 0.0061, "USD": 0.0066}})


def test_fx_convert_live(cfg, cache):
    fx = FxService(cfg, cache, _client(_fx_handler))
    money, rate = fx.convert(Money(amount=10000, currency="JPY"), "EUR")
    assert money == Money(amount=61.0, currency="EUR")
    assert rate.status == "live" and rate.rate_date == date(2026, 12, 8)


def test_fx_identity_and_unknown_currency(cfg, cache):
    fx = FxService(cfg, cache, _client(_fx_handler))
    assert fx.get_rate("jpy", "JPY").status == "identity"
    assert fx.get_rate("JPY", "TRY").status == "unavailable"  # not in mocked rates


def test_fx_failure_paths(cfg, cache):
    money, rate = FxService(cfg, cache, _client(_fail)).convert(Money(amount=1, currency="JPY"), "EUR")
    assert money is None and rate.status == "unavailable"
    old = datetime.now(timezone.utc) - timedelta(days=3)
    cache.put("frankfurter", "latest|JPY", {"date": "2026-12-05", "rates": {"EUR": 0.006}}, old)
    rate = FxService(cfg, cache, _client(_fail)).get_rate("JPY", "EUR")
    assert rate.status == "cached" and rate.fetched_at == old and rate.rate == 0.006
