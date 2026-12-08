"""🌐 Live check of Open-Meteo and Frankfurter. Saves results to results/apis/<timestamp>/.

Usage: python scripts/smoke_apis.py
"""

import json
import logging
import shutil
from datetime import date, datetime, timedelta

from tripweaver.apis.fx import FxService
from tripweaver.apis.weather import WeatherService
from tripweaver.config import load_app_config
from tripweaver.schemas import Money


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    cfg = load_app_config()
    ws, fx = WeatherService(cfg), FxService(cfg)
    today = date.today()
    days = [today, today + timedelta(days=3), today + timedelta(days=60)]  # last one: beyond horizon
    out = {"run_at": datetime.now().isoformat(timespec="seconds"), "weather": [], "fx": []}

    print("Weather (Open-Meteo):")
    for city in cfg.destination.enabled_cities:
        for w in ws.get_days(city, days, today=today):
            out["weather"].append(w.model_dump(mode="json"))
            print(f"  {w.city:<6} {w.date}  {w.status:<20} "
                  f"{w.t_min_c}..{w.t_max_c} C  rain {w.precip_probability_pct}% / {w.precip_mm} mm  "
                  f"outdoor_ok={w.outdoor_suitable}  {w.summary}")

    print("FX (Frankfurter):")
    base = cfg.currencies.base
    for cur in cfg.currencies.display_options:
        money, rate = fx.convert(Money(amount=10000, currency=base), cur)
        out["fx"].append(rate.model_dump(mode="json", by_alias=True))
        shown = f"{money.amount} {money.currency}" if money else "n/a"
        print(f"  10000 {base} -> {shown:<14} rate={rate.rate} date={rate.rate_date} status={rate.status}")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = cfg.path("results") / "apis" / ts
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "smoke.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    latest = cfg.path("results") / "latest" / "apis"
    shutil.rmtree(latest, ignore_errors=True)
    shutil.copytree(run_dir, latest)
    print(f"Saved: results/apis/{ts}/smoke.json")


if __name__ == "__main__":
    main()
