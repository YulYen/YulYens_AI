"""Ensemble-Modelle (#105): das Ensemble bestimmt, solange der Betreiber es erlaubt.

Die Regel in drei Zeilen (``config/models.py``): ``default_model:`` des
Ensembles ist das gemeinsame Modell, ``model:`` je Persona das Solo-Modell —
beide schlagen ``core.model_name``. Mit ``core.allow_ensemble_models: false``
spielt alles auf ``core.model_name``. Die Profi-Option schlägt beides.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from yulyen_ai.config import models, personas
from yulyen_ai.config.config_singleton import Config
from yulyen_ai.config.schema import validate_config, validate_ensemble
from yulyen_ai.core import system_checks
from yulyen_ai.core.factory import AppFactory
from yulyen_ai.core.orchestrator import broadcast_to_ensemble

CONFIGURED = "gemma4:26b"
ENSEMBLE = "qwen3.8:27b"
SOLO = "devstral-small-2:24b"


@pytest.fixture()
def cfg():
    Config.reset_instance()
    cfg = Config("config.yaml")
    cfg.ensemble = "classic"
    cfg.override("core", {"backend": "dummy", "model_name": CONFIGURED})
    yield cfg
    Config.reset_instance()


@pytest.fixture()
def ensemble_model(monkeypatch):
    """Das Ensemble schlägt ``qwen3.8:27b`` vor, PETER spielt solo Devstral."""
    real = personas.get_model

    def _get_model(name: str) -> str | None:
        real(name)  # unbekannte Namen werfen weiter ValueError
        return SOLO if name.upper() == "PETER" else None

    monkeypatch.setattr(personas, "get_default_model", lambda: ENSEMBLE)
    monkeypatch.setattr(personas, "get_model", _get_model)


def _forbid_ensemble_models(cfg) -> None:
    cfg.override("core", {"allow_ensemble_models": False})


# ---- Die Rangfolge ----------------------------------------------------------


def test_without_ensemble_models_nothing_changes(cfg):
    """classic sagt nichts — es bleibt bei core.model_name, wie vor #105."""
    factory = AppFactory()

    assert factory.default_model() == CONFIGURED
    assert {factory.solo_model(n) for n in personas.get_all_persona_names()} == {
        CONFIGURED
    }


def test_the_ensemble_wins_over_the_configured_model(cfg, ensemble_model):
    factory = AppFactory()

    assert factory.default_model() == ENSEMBLE
    assert factory.get_streamer_for_orchestra("LEAH").model_name == ENSEMBLE
    assert (
        factory.get_streamer_for_guest("Gast", "Du bist Gast.").model_name == ENSEMBLE
    )
    # Wer kein eigenes Modell hat, spielt solo auf dem Ensemble-Modell …
    assert factory.get_streamer_for_persona("LEAH").model_name == ENSEMBLE
    # … wer eins hat, auf seinem.
    assert factory.get_streamer_for_persona("PETER").model_name == SOLO


def test_forbidden_ensemble_models_play_everything_on_the_configured_one(
    cfg, ensemble_model
):
    _forbid_ensemble_models(cfg)
    factory = AppFactory()

    assert factory.default_model() == CONFIGURED
    assert factory.solo_model("PETER") == CONFIGURED
    assert factory.has_soloists() is False
    assert factory.get_streamer_for_persona("PETER").model_name == CONFIGURED


def test_only_an_explicit_false_forbids(cfg, ensemble_model):
    """Fehlt der Schlüssel (alte config.local.yaml), gilt der Default true."""
    core = dict(cfg.core)
    core.pop("allow_ensemble_models", None)
    cfg.core = core

    assert models.ensemble_models_allowed(cfg) is True
    assert AppFactory().default_model() == ENSEMBLE


@pytest.mark.parametrize("allowed", [True, False])
def test_the_pro_option_beats_ensemble_and_config(cfg, ensemble_model, allowed):
    cfg.override("core", {"allow_ensemble_models": allowed})
    factory = AppFactory()

    factory.choose_default_model("ministral-3:14b")

    assert factory.default_model() == "ministral-3:14b"
    assert factory.get_streamer_for_orchestra("LEAH").model_name == "ministral-3:14b"
    # core.model_name bleibt, was der Betreiber eingetragen hat.
    assert cfg.core["model_name"] == CONFIGURED
    # Ein eigenes Solo-Modell bleibt, solange das Ensemble es darf.
    assert factory.solo_model("PETER") == (SOLO if allowed else "ministral-3:14b")


def test_an_empty_pro_choice_falls_back(cfg, ensemble_model):
    factory = AppFactory()
    factory.choose_default_model("x:1")

    factory.choose_default_model("  ")

    assert factory.default_model() == ENSEMBLE


def test_ask_all_plays_on_the_ensemble_model(cfg, ensemble_model):
    """Der Anlass von #105: Ask-All des Coding-Teams auf Qwen, ohne Config-Eingriff."""
    factory = AppFactory()
    built: list[str] = []
    real = factory.get_streamer_for_orchestra

    def _spy(name: str):
        streamer = real(name)
        built.append(streamer.model_name)
        return streamer

    factory.get_streamer_for_orchestra = _spy  # type: ignore[method-assign]

    broadcast_to_ensemble(factory, "Hallo", persona_names=["LEAH", "PETER"])

    assert built == [ENSEMBLE, ENSEMBLE]


def test_the_prompt_states_the_cutoff_of_the_ensemble_model(cfg, ensemble_model):
    cfg.override(
        "core",
        {
            "include_date": True,
            "knowledge_cutoffs": {CONFIGURED: "2099-01", ENSEMBLE: "2098-07"},
        },
    )

    prompt = AppFactory().get_streamer_for_orchestra("LEAH").persona_prompt

    assert "2098-07" in prompt and "2099-01" not in prompt


def test_the_warm_up_loads_the_model_that_plays(cfg, ensemble_model, monkeypatch):
    class _Core:
        def __init__(self) -> None:
            self.models: list[str] = []

        def warm_up(self, model_name, options=None, keep_alive=600) -> None:
            self.models.append(model_name)

        def stream_chat(self, **_kwargs: Any):  # pragma: no cover - interface only
            return iter(())

    cfg.override("core", {"backend": "ollama"})
    core = _Core()
    factory = AppFactory()
    monkeypatch.setattr(factory, "_create_llm_core", lambda backend, url: core)

    factory.warm_up_model()

    assert core.models == [ENSEMBLE]


def test_the_shipped_coding_team_plays_on_qwen(cfg):
    cfg.ensemble = "examples/coding_team"
    factory = AppFactory()

    assert factory.default_model() == ENSEMBLE
    assert factory.has_soloists() is False  # alle auf demselben Modell

    _forbid_ensemble_models(cfg)
    assert factory.default_model() == CONFIGURED


# ---- --doctor und /healthz --------------------------------------------------


def _ollama_up(monkeypatch, installed: list[str]) -> None:
    monkeypatch.setattr(
        system_checks,
        "check_ollama_reachable",
        lambda url: system_checks.CheckResult("ollama", True, system_checks.CRITICAL),
    )
    monkeypatch.setattr(system_checks, "fetch_model_names", lambda *a, **k: installed)
    monkeypatch.setattr(
        system_checks,
        "check_model_fits_vram",
        lambda *a, **k: system_checks.CheckResult("model_vram", True),
    )


def test_doctor_checks_the_model_that_plays(cfg, ensemble_model, monkeypatch):
    cfg.override("core", {"backend": "ollama", "ollama_url": "http://x"})
    _ollama_up(monkeypatch, installed=[CONFIGURED])

    results = {r.name: r for r in system_checks.run_checks(cfg, include_vram=False)}

    # core.model_name ist installiert, spielt aber nicht — das Ensemble-Modell fehlt.
    assert results["ollama_model"].ok is False
    assert ENSEMBLE in results["ollama_model"].detail
    assert "solo_model[PETER]" in results


def test_doctor_skips_ensemble_models_when_forbidden(cfg, ensemble_model, monkeypatch):
    cfg.override("core", {"backend": "ollama", "ollama_url": "http://x"})
    _forbid_ensemble_models(cfg)
    _ollama_up(monkeypatch, installed=[CONFIGURED])

    results = {r.name: r for r in system_checks.run_checks(cfg, include_vram=False)}

    assert results["ollama_model"].ok is True
    assert not any(name.startswith("solo_model[") for name in results)


# ---- Schema und Lader -------------------------------------------------------


def _write_ensemble(tmp_path: Path, **top: object) -> Path:
    base = {**top, "personas": [{"name": "PETER"}]}
    (tmp_path / "personas_base.yaml").write_text(yaml.safe_dump(base), "utf-8")
    locale_dir = tmp_path / "locales" / "de"
    locale_dir.mkdir(parents=True)
    (locale_dir / "personas.yaml").write_text(
        yaml.safe_dump({"personas": {"PETER": {"prompt": "Du bist Peter."}}}),
        "utf-8",
    )
    return tmp_path


def test_schema_and_loader_know_default_model(tmp_path):
    ensemble = _write_ensemble(tmp_path, default_model=f"  {ENSEMBLE} ")
    base = str(ensemble / "personas_base.yaml")

    assert validate_ensemble(ensemble, "de") == []
    assert personas._parse_default_model(base, 1) == ENSEMBLE


def test_a_typo_at_the_top_is_reported(tmp_path):
    ensemble = _write_ensemble(tmp_path, default_modell=ENSEMBLE)

    problems = validate_ensemble(ensemble, "de")

    assert len(problems) == 1 and "'default_modell'" in problems[0]


def test_the_config_schema_knows_the_switch():
    data = yaml.safe_load(Path("config.yaml").read_text("utf-8"))
    assert data["core"]["allow_ensemble_models"] is True

    data["core"]["allow_ensemble_model"] = False  # Tippfehler
    problems = validate_config(data)

    assert len(problems) == 1 and "allow_ensemble_model" in problems[0]
