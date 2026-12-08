"""Frankfurter (ECB reference rates) with cache and honest status labels.

Status: ``live`` (fresh API/cache within TTL), ``cached`` (API failed → stale cache, with its
``fetched_at``), ``identity`` (same currency), ``unavailable`` (no data → no conversion).
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

import httpx

from tripweaver.apis.cache import ApiCache
from tripweaver.apis.http import ApiError, get_json
from tripweaver.config import AppConfig, load_app_config
from tripweaver.schemas import FxRate, Money

logger = logging.getLogger(__name__)

API = "frankfurter"


class FxService:
    def __init__(self, cfg: AppConfig | None = None, cache: ApiCache | None = None,
                 client: httpx.Client | None = None):
        self.cfg = cfg or load_app_config()
        self.fr = self.cfg.apis["frankfurter"]
        self.cache = cache or ApiCache(self.cfg.path("api_cache"))
        self.client = client

    def get_rate(self, from_currency: str, to_currency: str) -> FxRate:
        src, dst = from_currency.upper(), to_currency.upper()
        if src == dst:
            return FxRate.model_validate({"from": src, "to": dst, "rate": 1.0, "status": "identity",
                                          "source": "identity"})
        key = f"latest|{src}"
        ttl = timedelta(hours=float(self.fr["cache_ttl_hours"]))
        status = "live"
        hit = self.cache.get(API, key, max_age=ttl)
        if hit:
            data, fetched_at = hit
        else:
            try:
                data = get_json(f"{self.fr['url']}/latest", {"from": src},
                                self.cfg.apis["timeout_s"], self.cfg.apis["retries"], self.client)
                fetched_at = self.cache.put(API, key, data)
            except ApiError as exc:
                stale = self.cache.get(API, key)
                if stale is None:
                    logger.warning("FX %s->%s unavailable: %s", src, dst, exc)
                    return FxRate.model_validate({"from": src, "to": dst, "status": "unavailable"})
                data, fetched_at = stale
                status = "cached"
        rate = data.get("rates", {}).get(dst)
        if rate is None:
            logger.warning("FX %s->%s not offered by Frankfurter", src, dst)
            return FxRate.model_validate({"from": src, "to": dst, "status": "unavailable"})
        return FxRate.model_validate({
            "from": src, "to": dst, "rate": rate, "rate_date": date.fromisoformat(data["date"]),
            "status": status, "fetched_at": fetched_at,
        })

    def convert(self, money: Money, to_currency: str) -> tuple[Money | None, FxRate]:
        """Convert in Python (never by the LLM). Returns (None, rate) if no rate is available."""
        fx = self.get_rate(money.currency, to_currency)
        if fx.rate is None:
            return None, fx
        return Money(amount=round(money.amount * fx.rate, 2), currency=fx.to_currency), fx
