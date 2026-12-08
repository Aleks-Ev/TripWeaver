"""Pydantic v2 data contracts shared by all modules.

Groups:
    * Request        — :class:`TripRequest`
    * Documents/RAG  — :class:`PageRecord`, :class:`Chunk`, :class:`RetrievedChunk`
    * Live data      — :class:`WeatherDay`, :class:`FxRate`
    * Database rows  — :class:`Hotel`, :class:`Attraction`
    * Output         — :class:`Itinerary` and its parts (format: GUIDE_RU.md, part 6)

Monetary amounts are always paired with an ISO-4217 currency (:class:`Money`). Amounts are
computed in Python (planner + FX), never by the LLM.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "1.0"
MAX_TRIP_DAYS = 14

Setting = Literal["indoor", "outdoor", "mixed"]
Slot = Literal["morning", "afternoon", "evening"]
WeatherStatus = Literal["forecast", "historical_reference", "cached", "unavailable"]
FxStatus = Literal["live", "cached", "identity", "unavailable"]
SourceType = Literal["document", "database", "api"]


def _currency_code(value: str) -> str:
    code = value.strip().upper()
    if len(code) != 3 or not code.isalpha():
        raise ValueError(f"Invalid ISO-4217 currency code: {value!r}")
    return code


CurrencyCode = Annotated[str, AfterValidator(_currency_code)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Money(_Model):
    amount: float = Field(ge=0)
    currency: CurrencyCode



# --- Request ---------------------------------------------------------------------------------


class TripRequest(_Model):
    cities: list[str] = Field(min_length=1)
    start_date: date
    end_date: date
    travelers: int = Field(default=1, ge=1, le=10)
    budget: Money
    budget_scope: Literal["total", "per_day"] = "total"
    display_currency: CurrencyCode = "EUR"
    preferences: list[str] = Field(default_factory=list)
    nationality: str | None = None
    free_text: str | None = None


    @model_validator(mode="after")
    def _check_dates(self) -> TripRequest:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        if self.num_days > MAX_TRIP_DAYS:
            raise ValueError(f"Trips longer than {MAX_TRIP_DAYS} days are not supported")
        return self

    @property
    def num_days(self) -> int:
        return (self.end_date - self.start_date).days + 1


# --- Documents / RAG -------------------------------------------------------------------------


class PageRecord(_Model):
    """One cleaned page (PDF) or page-equivalent block (DOCX) with provenance."""

    source_file: str
    page: int = Field(ge=1)
    section: str | None = None
    text: str
    char_count: int = Field(ge=0)


class Chunk(_Model):
    chunk_id: str  # e.g. "section_aware:japan_entry_guide:p4:c2"
    strategy: str
    source_file: str
    page: int = Field(ge=1)
    section: str | None = None
    text: str
    parent_id: str | None = None  # set for parent-document child chunks


class RetrievedChunk(_Model):
    chunk: Chunk
    score: float
    rank: int = Field(ge=1)
    retriever: str  # dense | bm25 | hybrid | rerank | parent
    rank_before_rerank: int | None = None


# --- Live data -------------------------------------------------------------------------------


class WeatherDay(_Model):
    date: date
    city: str
    status: WeatherStatus
    t_min_c: float | None = None
    t_max_c: float | None = None
    precip_probability_pct: float | None = Field(default=None, ge=0, le=100)
    precip_mm: float | None = Field(default=None, ge=0)
    weather_code: int | None = None
    summary: str | None = None
    outdoor_suitable: bool | None = None
    source: str = "API:open-meteo"
    fetched_at: datetime | None = None
    reference_date: date | None = None  # for historical_reference: the past date actually used

    @model_validator(mode="after")
    def _unavailable_has_no_values(self) -> WeatherDay:
        if self.status == "unavailable" and any(
            v is not None for v in (self.t_min_c, self.t_max_c, self.precip_mm)
        ):
            raise ValueError("Weather marked 'unavailable' must not carry values")
        return self


class FxRate(_Model):
    from_currency: CurrencyCode = Field(alias="from")
    to_currency: CurrencyCode = Field(alias="to")
    rate: float | None = Field(default=None, gt=0)
    rate_date: date | None = None
    source: str = "frankfurter"
    status: FxStatus
    fetched_at: datetime | None = None


    @model_validator(mode="after")
    def _rate_matches_status(self) -> FxRate:
        if self.status == "unavailable" and self.rate is not None:
            raise ValueError("FX marked 'unavailable' must not carry a rate")
        if self.status != "unavailable" and self.rate is None:
            raise ValueError(f"FX with status '{self.status}' needs a rate")
        return self


# --- Database rows ---------------------------------------------------------------------------


class _PricedRow(_Model):
    id: int
    city: str
    name: str
    currency: CurrencyCode
    rating: float | None = Field(default=None, ge=0, le=10)
    latitude: float | None = None
    longitude: float | None = None
    source_url: str
    price_as_of: date
    price_is_estimate: bool = False



class Hotel(_PricedRow):
    district: str | None = None
    stars: int | None = Field(default=None, ge=1, le=5)
    price_per_night: float = Field(ge=0)
    room_type: str = "double"
    breakfast_included: bool = False


class Attraction(_PricedRow):
    category: str
    setting: Setting
    price: float = Field(ge=0)
    duration_h: float = Field(gt=0)
    tags: list[str] = Field(default_factory=list)
    description: str | None = None


# --- Output: itinerary -----------------------------------------------------------------------


class TripInfo(_Model):
    destination: str
    cities: list[str]
    start_date: date
    end_date: date
    num_days: int = Field(ge=1)
    travelers: int = Field(ge=1)
    budget: Money
    budget_scope: Literal["total", "per_day"] = "total"
    display_currency: CurrencyCode
    preferences: list[str] = Field(default_factory=list)


class EntryRequirements(_Model):
    summary: str
    citations: list[str] = Field(default_factory=list)


class HotelChoice(_Model):
    db_id: str  # "DB:hotel:<id>"
    name: str
    price_per_night: Money
    converted: Money | None = None


class Activity(_Model):
    slot: Slot
    db_id: str  # "DB:attraction:<id>"
    name: str
    setting: Setting
    duration_h: float = Field(gt=0)
    price: Money
    converted: Money | None = None
    why: str = ""
    citations: list[str] = Field(default_factory=list)


class DailyCost(_Model):
    breakdown_base: dict[str, float]
    total_base: Money
    total_converted: Money | None = None


class Tip(_Model):
    text: str
    citations: list[str] = Field(default_factory=list)


class DayPlan(_Model):
    day: int = Field(ge=1)
    date: date
    city: str
    weather: WeatherDay
    hotel: HotelChoice | None = None
    activities: list[Activity] = Field(default_factory=list)
    daily_cost: DailyCost
    tips: list[Tip] = Field(default_factory=list)


class Totals(_Model):
    total_base: Money
    total_converted: Money | None = None
    within_budget: bool


class SourceRef(_Model):
    id: str  # "S1", "DB:attraction:12", "API:open-meteo"
    type: SourceType
    file: str | None = None
    page: int | None = None
    section: str | None = None
    chunk_id: str | None = None
    table: str | None = None
    source_url: str | None = None
    price_as_of: date | None = None
    fetched_at: datetime | None = None


class GenerationInfo(_Model):
    model: str
    prompt_config: str
    retrieval: str
    latency_ms: int = Field(ge=0)


class Itinerary(_Model):
    schema_version: str = SCHEMA_VERSION
    trip: TripInfo
    entry_requirements: EntryRequirements | None = None
    fx: list[FxRate] = Field(default_factory=list)
    days: list[DayPlan] = Field(min_length=1)
    totals: Totals
    sources: list[SourceRef] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    generation: GenerationInfo | None = None

    @model_validator(mode="after")
    def _citations_resolve(self) -> Itinerary:
        """Every citation used in the plan must point to an entry in ``sources``."""
        known = {s.id for s in self.sources}
        used: set[str] = set()
        if self.entry_requirements:
            used.update(self.entry_requirements.citations)
        for d in self.days:
            for a in d.activities:
                used.update(a.citations)
            for t in d.tips:
                used.update(t.citations)
        missing = sorted(used - known)
        if missing:
            raise ValueError(f"Citations not found in sources: {missing}")
        return self
