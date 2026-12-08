from datetime import date

import pytest
from pydantic import ValidationError

from tripweaver.schemas import (
    DailyCost,
    DayPlan,
    FxRate,
    Itinerary,
    Money,
    SourceRef,
    Tip,
    Totals,
    TripInfo,
    TripRequest,
    WeatherDay,
)


def _request(**kw):
    base = dict(
        cities=["Tokyo", "Kyoto"],
        start_date=date(2027, 3, 15),
        end_date=date(2027, 3, 19),
        travelers=2,
        budget={"amount": 1500, "currency": "eur"},
        display_currency="usd",
    )
    base.update(kw)
    return TripRequest(**base)


def test_trip_request_ok_and_normalises_currency():
    r = _request()
    assert r.num_days == 5
    assert r.budget.currency == "EUR"
    assert r.display_currency == "USD"


@pytest.mark.parametrize(
    "kw",
    [
        {"end_date": date(2027, 3, 10)},  # end before start
        {"end_date": date(2027, 4, 30)},  # too long
        {"cities": []},
        {"display_currency": "EURO"},
        {"budget": {"amount": -1, "currency": "EUR"}},
        {"unexpected": 1},  # extra fields forbidden
    ],
)
def test_trip_request_rejects_bad_input(kw):
    with pytest.raises(ValidationError):
        _request(**kw)


def test_weather_unavailable_must_be_empty():
    WeatherDay(date=date(2027, 3, 15), city="Tokyo", status="unavailable")
    with pytest.raises(ValidationError):
        WeatherDay(date=date(2027, 3, 15), city="Tokyo", status="unavailable", t_max_c=12.0)


def test_fx_alias_and_status_rules():
    fx = FxRate.model_validate({"from": "JPY", "to": "EUR", "rate": 0.0061, "status": "live"})
    assert fx.from_currency == "JPY"
    assert fx.model_dump(by_alias=True)["from"] == "JPY"
    with pytest.raises(ValidationError):
        FxRate.model_validate({"from": "JPY", "to": "EUR", "status": "live"})
    with pytest.raises(ValidationError):
        FxRate.model_validate({"from": "JPY", "to": "EUR", "rate": 1.0, "status": "unavailable"})


def _itinerary(tip_citations):
    day = DayPlan(
        day=1,
        date=date(2027, 3, 15),
        city="Tokyo",
        weather=WeatherDay(date=date(2027, 3, 15), city="Tokyo", status="unavailable"),
        daily_cost=DailyCost(breakdown_base={"food_est": 8000}, total_base=Money(amount=8000, currency="JPY")),
        tips=[Tip(text="Carry some cash.", citations=tip_citations)],
    )
    return Itinerary(
        trip=TripInfo(
            destination="Japan",
            cities=["Tokyo"],
            start_date=date(2027, 3, 15),
            end_date=date(2027, 3, 15),
            num_days=1,
            travelers=2,
            budget=Money(amount=1500, currency="EUR"),
            display_currency="EUR",
        ),
        days=[day],
        totals=Totals(total_base=Money(amount=8000, currency="JPY"), within_budget=True),
        sources=[SourceRef(id="S1", type="document", file="guide.pdf", page=3)],
    )


def test_itinerary_citations_must_resolve():
    assert _itinerary(["S1"]).days[0].tips[0].citations == ["S1"]
    with pytest.raises(ValidationError, match="S9"):
        _itinerary(["S9"])
