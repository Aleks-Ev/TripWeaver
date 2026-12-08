"""Load YAML configs from ``configs/`` and resolve project paths.

All tunables live in ``configs/*.yaml``. Code reads them through :func:`load_config`
(raw dict) or the typed :func:`load_app_config` (validated pydantic model).

Path resolution: paths in ``app.yaml`` are relative to the project root. If the env var
``TRIPWEAVER_DATA_DIR`` is set, paths starting with ``data/`` or ``models`` are resolved under
that directory instead (workaround for libraries that break on non-ASCII / OneDrive paths).
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "configs"
DATA_DIR_ENV = "TRIPWEAVER_DATA_DIR"
_RELOCATABLE_PREFIXES = ("data", "models")


def load_config(name: str) -> dict[str, Any]:
    """Return the raw contents of ``configs/<name>.yaml`` as a dict."""
    path = CONFIG_DIR / f"{name}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"Config not found: {path}")
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config {path} must be a YAML mapping, got {type(data).__name__}")
    return data


def resolve_path(relative: str | Path) -> Path:
    """Resolve a config path against the project root (or ``TRIPWEAVER_DATA_DIR``)."""
    rel = Path(relative)
    if rel.is_absolute():
        return rel
    data_dir = os.environ.get(DATA_DIR_ENV)
    if data_dir and rel.parts and rel.parts[0] in _RELOCATABLE_PREFIXES:
        return Path(data_dir) / rel
    return PROJECT_ROOT / rel


# --- Typed view of app.yaml ------------------------------------------------------------------


class CityConfig(BaseModel):
    name: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    enabled: bool = True


class DestinationConfig(BaseModel):
    country: str
    local_currency: str = Field(min_length=3, max_length=3)
    timezone: str
    cities: list[CityConfig]

    @property
    def enabled_cities(self) -> list[CityConfig]:
        return [c for c in self.cities if c.enabled]


class CurrencyConfig(BaseModel):
    base: str = Field(min_length=3, max_length=3)
    display_options: list[str]
    default_display: str


class GeneratorConfig(BaseModel):
    mode: str = "base"
    base_model: str
    fallback_model: str
    adapter_path: str
    load_in_4bit: bool = True
    max_new_tokens: int = Field(gt=0)
    temperature: float = Field(ge=0)
    top_p: float = Field(gt=0, le=1)


class AppConfig(BaseModel):
    seed: int
    destination: DestinationConfig
    currencies: CurrencyConfig
    paths: dict[str, str]
    apis: dict[str, Any]
    planner: dict[str, Any]
    generator: GeneratorConfig

    def path(self, key: str) -> Path:
        """Absolute path for ``paths.<key>``."""
        if key not in self.paths:
            raise KeyError(f"Unknown path key '{key}'. Known: {sorted(self.paths)}")
        return resolve_path(self.paths[key])

    def city(self, name: str) -> CityConfig:
        for c in self.destination.cities:
            if c.name.lower() == name.lower():
                return c
        raise KeyError(f"City '{name}' is not configured in app.yaml")


@lru_cache(maxsize=1)
def load_app_config() -> AppConfig:
    """Validated ``configs/app.yaml`` (cached)."""
    cfg = AppConfig.model_validate(load_config("app"))
    logger.debug("Loaded app config for %s", cfg.destination.country)
    return cfg
