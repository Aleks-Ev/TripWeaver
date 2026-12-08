from pathlib import Path

import pytest

from tripweaver.config import PROJECT_ROOT, load_app_config, load_config, resolve_path


@pytest.mark.parametrize("name", ["app", "rag", "prompts", "finetune"])
def test_all_configs_load(name):
    assert isinstance(load_config(name), dict)


def test_app_config_destination():
    cfg = load_app_config()
    assert cfg.destination.country == "Japan"
    assert cfg.destination.local_currency == "JPY"
    names = [c.name for c in cfg.destination.enabled_cities]
    assert names == ["Tokyo", "Kyoto"]
    assert cfg.city("kyoto").latitude == pytest.approx(35.0116)


def test_unknown_city_raises():
    with pytest.raises(KeyError):
        load_app_config().city("Atlantis")


def test_resolve_path_default_and_env(monkeypatch, tmp_path):
    monkeypatch.delenv("TRIPWEAVER_DATA_DIR", raising=False)
    assert resolve_path("data/db/x.sqlite") == PROJECT_ROOT / "data/db/x.sqlite"
    monkeypatch.setenv("TRIPWEAVER_DATA_DIR", str(tmp_path))
    assert resolve_path("data/db/x.sqlite") == tmp_path / "data/db/x.sqlite"
    # non-data paths are not relocated
    assert resolve_path("results/a") == PROJECT_ROOT / "results/a"
    assert resolve_path(Path("C:/abs")) == Path("C:/abs")


def test_missing_config():
    with pytest.raises(FileNotFoundError):
        load_config("does_not_exist")
