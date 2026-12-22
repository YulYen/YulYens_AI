"""``think`` pro Persona (#106): Default aus, an nur dort, wo die Persona spricht.

Die Regel in einem Satz: **Eine Persona mit ``think: true`` lässt ihr Modell
denken — im Solo wie im Orchester —, alle anderen Aufrufer (Warm-up, Karl,
Fazit, Gast) bleiben bei ``think=False``, und das Denken wird verworfen.**
Ohne das Feld ändert sich nichts; das deckt auch der Test aus #78 in
``test_ollama_llm_core.py`` weiter ab.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from yulyen_ai.config import personas
from yulyen_ai.config.config_singleton import Config
from yulyen_ai.config.schema import validate_ensemble
from yulyen_ai.core import system_checks
from yulyen_ai.core.ask_all_moderator import iter_verdict
from yulyen_ai.core.context_summarizer import KarlSummarizer
from yulyen_ai.core.dummy_llm_core import DummyLLMCore
from yulyen_ai.core.factory import AppFactory
from yulyen_ai.core.orchestrator import broadcast_to_ensemble
from yulyen_ai.core.streaming_provider import (
    LLM_ERROR_MESSAGE,
    YulYenStreamingProvider,
    think_unsupported_message,
)
from yulyen_ai.paths import ENSEMBLES_DIR

DEFAULT = "gemma4:26b"


class ThinkRecordingCore(DummyLLMCore):
    """Echo-Backend, das sich merkt, mit welchem ``think`` es gefragt wurde."""

    def __init__(self) -> None:
        self.thinks: list[tuple[str, bool]] = []

    def stream_chat(
        self,
        model_name: str,
        messages: list[dict[str, Any]],
        options: dict[str, Any] | None = None,
        keep_alive: int = 600,
        think: bool = False,
    ):
        system = next((m["content"] for m in messages if m["role"] == "system"), "")
        self.thinks.append((system[:40], think))
        return super().stream_chat(model_name, messages, options, keep_alive)


@pytest.fixture()
def cfg():
    Config.reset_instance()
    cfg = Config("config.yaml")
    cfg.ensemble = "classic"
    cfg.override("core", {"backend": "dummy", "model_name": DEFAULT})
    yield cfg
    Config.reset_instance()


@pytest.fixture()
def leah_thinks(monkeypatch):
    """LEAH darf denken, der Rest nicht — wie ein Ensemble mit einem Eintrag."""
    real = personas.get_think

    def _get_think(name: str) -> bool:
        real(name)  # unbekannte Namen werfen weiter ValueError
        return name.upper() == "LEAH"

    monkeypatch.setattr(personas, "get_think", _get_think)


@pytest.fixture()
def factory_with_core(cfg, monkeypatch):
    core = ThinkRecordingCore()
    factory = AppFactory()
    monkeypatch.setattr(factory, "_create_llm_core", lambda backend, base_url: core)
    return factory, core


# ---- Ohne Feld: nichts ändert sich ------------------------------------------


def test_the_shipped_ensembles_let_nobody_think(cfg):
    """Kein ausgeliefertes Ensemble setzt ``think`` — auch das Coding-Team nicht.

    Ob sich das Denken beim Coden lohnt, misst erst das Lab (#106).
    """
    for base in sorted(ENSEMBLES_DIR.glob("**/personas_base.yaml")):
        cfg.ensemble = str(base.parent.relative_to(ENSEMBLES_DIR))
        for name in personas.get_all_persona_names():
            assert personas.get_think(name) is False, (cfg.ensemble, name)


def test_without_the_field_every_streamer_stays_silent(factory_with_core):
    factory, core = factory_with_core

    for name in personas.get_all_persona_names():
        assert factory.get_streamer_for_persona(name).think is False
        assert factory.get_streamer_for_orchestra(name).think is False
        list(factory.get_streamer_for_persona(name).stream([_ask("Hallo")]))

    assert {think for _, think in core.thinks} == {False}


def test_without_think_the_streamer_keeps_the_old_signature():
    """Ein Kern mit der Signatur von vor #106 läuft ohne Änderung weiter.

    Gemeint sind Kerne außerhalb dieses Pakets (Messkerne im Lab): der
    Streamer schickt ``think`` nur mit, wenn es gesetzt ist.
    """

    class OldCore(DummyLLMCore):
        def stream_chat(self, model_name, messages, options=None, keep_alive=600):
            return super().stream_chat(model_name, messages, options, keep_alive)

    streamer = _streamer(OldCore())

    assert "".join(streamer.stream([_ask("Hallo")])) == "ECHO: Hallo"


# ---- Mit think: true --------------------------------------------------------


def test_solo_and_orchestra_think_where_the_persona_speaks(
    factory_with_core, leah_thinks
):
    factory, core = factory_with_core

    assert factory.get_streamer_for_persona("LEAH").think is True
    assert factory.get_streamer_for_orchestra("LEAH").think is True
    assert factory.get_streamer_for_persona("PETER").think is False

    list(factory.get_streamer_for_persona("LEAH").stream([_ask("Hallo")]))
    assert core.thinks[-1][1] is True

    core.thinks.clear()
    broadcast_to_ensemble(factory, "Hallo", persona_names=["LEAH", "PETER"])
    by_prompt = dict(core.thinks)
    assert sorted(by_prompt.values()) == [False, True]


def test_the_guest_and_the_verdict_never_think(factory_with_core, leah_thinks):
    """Das Fazit läuft als Gast — auch dann nicht, wenn es LEAHs Namen trüge."""
    factory, core = factory_with_core

    assert factory.get_streamer_for_guest("LEAH", "Du bist ein Gast.").think is False

    events = list(iter_verdict(factory, "Frage?", {"LEAH": "A", "PETER": "B"}))

    assert events and events[-1]["type"] == "done"
    assert [think for _, think in core.thinks] == [False]


def test_karl_never_thinks(leah_thinks, tmp_path):
    """Karl ruft den Kern ohne ``think`` — beim Ollama-Kern heißt das False."""
    core = ThinkRecordingCore()
    karl = KarlSummarizer(
        core,
        {
            "model": "same_as_chat",
            "summary_max_tokens": 64,
            "keep_last_messages": 1,
            "log_dir": str(tmp_path),
        },
        chat_model_name=DEFAULT,
    )

    karl.summarize([_ask("alt"), {"role": "assistant", "content": "x"}, _ask("neu")])

    assert [think for _, think in core.thinks] == [False]


# ---- Das Denken wird verworfen ----------------------------------------------


class ThinkingCore(DummyLLMCore):
    """Wie Ollama mit ``think=True``: erst Denk-Chunks, dann die Antwort."""

    def stream_chat(
        self, model_name, messages, options=None, keep_alive=600, think=False
    ):
        yield {"message": {"role": "assistant", "content": "", "thinking": "Hm, "}}
        yield {"message": {"role": "assistant", "content": None, "thinking": "also"}}
        yield {"message": {"role": "assistant", "thinking": " gut."}}
        yield {"message": {"role": "assistant", "content": "Hallo "}}
        yield {"message": {"role": "assistant", "content": "zurück."}}


def test_thinking_chunks_are_dropped_and_the_answer_streams(monkeypatch):
    streamer = _streamer(ThinkingCore(), think=True)
    clock = iter([100.0, 103.0, 103.5, 104.0, 104.0, 104.0])
    monkeypatch.setattr(
        "yulyen_ai.core.streaming_provider.time.time", lambda: next(clock, 104.0)
    )

    reply = "".join(streamer.stream([_ask("Hallo")]))

    assert reply == "Hallo zurück."
    assert "Hm" not in reply and "gut" not in reply
    stats = streamer.last_stream_stats
    assert stats is not None
    assert stats.tokens == 2  # nur Antwort-Chunks zählen
    # Das erste Zeichen ist das erste Antwortzeichen, nicht der erste Chunk.
    assert stats.t_first_ms == 3000


# ---- Modell ohne Denkfähigkeit ----------------------------------------------


class RejectingCore(DummyLLMCore):
    """Wie Ollama bei einem Modell ohne ``thinking``: HTTP 400 beim Lesen."""

    def stream_chat(
        self, model_name, messages, options=None, keep_alive=600, think=False
    ):
        raise RuntimeError(
            f'"{model_name}" does not support thinking (status code: 400)'
        )
        yield  # pragma: no cover - macht die Methode zum Generator


def test_a_rejection_names_persona_model_and_fix(caplog):
    streamer = _streamer(RejectingCore(), think=True, model="ministral-3:14b")

    reply = "".join(streamer.stream([_ask("Hallo")]))

    assert reply == think_unsupported_message("LEAH", "ministral-3:14b")
    assert reply.startswith(LLM_ERROR_MESSAGE)  # bleibt als Fehler erkennbar
    assert "think: false" in reply and "LEAH" in reply
    assert any(
        "LEAH" in r.getMessage() and "ministral-3:14b" in r.getMessage()
        for r in caplog.records
        if r.levelname == "ERROR"
    )


def test_without_think_the_same_error_stays_generic():
    streamer = _streamer(RejectingCore(), think=False)

    assert "".join(streamer.stream([_ask("Hallo")])) == LLM_ERROR_MESSAGE


# ---- --doctor, /healthz und der Start ---------------------------------------


def test_doctor_checks_solo_and_shared_model_of_a_thinking_persona(
    cfg, leah_thinks, monkeypatch
):
    monkeypatch.setattr(
        personas, "get_model", lambda name: "qwen3.8:27b" if name == "LEAH" else None
    )

    assert system_checks._thinking_personas(DEFAULT) == {
        "LEAH": ["qwen3.8:27b", DEFAULT]
    }


@pytest.mark.parametrize(
    ("caps", "ok", "severity"),
    [
        (["completion", "thinking"], True, system_checks.INFO),
        (["completion", "tools"], False, system_checks.WARNING),
        (None, True, system_checks.INFO),  # Ollama sagt nichts — kein Alarm
    ],
)
def test_think_check_warns_only_without_the_capability(monkeypatch, caps, ok, severity):
    monkeypatch.setattr(system_checks, "_model_capabilities", lambda *a, **k: caps)

    result = system_checks.check_think_support("http://x", "LEAH", "ministral-3:14b")

    assert result.name == "think[LEAH]"
    assert (result.ok, result.severity) == (ok, severity)
    if not ok:
        assert "ministral-3:14b" in result.detail


def test_without_think_the_checks_ask_ollama_nothing(cfg, monkeypatch):
    cfg.override("core", {"backend": "ollama", "ollama_url": "http://x"})
    monkeypatch.setattr(
        system_checks.requests,
        "post",
        lambda *a, **k: pytest.fail("think-Check hat Ollama gefragt"),
    )

    assert system_checks.think_checks(cfg) == []


def test_the_start_logs_a_foreseeable_rejection(cfg, leah_thinks, monkeypatch, caplog):
    cfg.override("core", {"backend": "ollama", "ollama_url": "http://x"})
    monkeypatch.setattr(
        system_checks, "_model_capabilities", lambda *a, **k: ["completion"]
    )

    with caplog.at_level("INFO"):
        system_checks.log_think_checks(cfg)

    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert warnings and "think[LEAH]" in warnings[0] and DEFAULT in warnings[0]


# ---- Schema und Lader -------------------------------------------------------


def _write_ensemble(tmp_path: Path, **fields: object) -> Path:
    base = {"personas": [{"name": "PETER", **fields}]}
    (tmp_path / "personas_base.yaml").write_text(yaml.safe_dump(base), "utf-8")
    locale_dir = tmp_path / "locales" / "de"
    locale_dir.mkdir(parents=True)
    (locale_dir / "personas.yaml").write_text(
        yaml.safe_dump({"personas": {"PETER": {"prompt": "Du bist Peter."}}}),
        "utf-8",
    )
    return tmp_path


def _parse(ensemble: Path) -> dict[str, Any]:
    base = ensemble / "personas_base.yaml"
    locale = ensemble / "locales" / "de" / "personas.yaml"
    return personas._parse_persona_files(str(base), str(locale), 1, 1)[0]


def test_schema_and_loader_know_the_field(tmp_path):
    ensemble = _write_ensemble(tmp_path, think=True)

    assert validate_ensemble(ensemble, "de") == []
    assert _parse(ensemble)["think"] is True


def test_a_typo_is_reported_as_an_unknown_key(tmp_path):
    ensemble = _write_ensemble(tmp_path, thinking=True)

    problems = validate_ensemble(ensemble, "de")

    assert len(problems) == 1
    assert "'thinking'" in problems[0] and "PETER" in problems[0]
    assert _parse(ensemble)["think"] is False


def test_a_quoted_value_is_an_error_not_a_silent_true(tmp_path):
    """``think: "false"`` hieße für ``bool()`` True — Schema und Lader sagen Nein."""
    ensemble = _write_ensemble(tmp_path, think="false")

    problems = validate_ensemble(ensemble, "de")

    assert problems and "think" in problems[0]
    assert _parse(ensemble)["think"] is False


def test_the_shipped_ensembles_have_no_unknown_persona_keys():
    for base in sorted(ENSEMBLES_DIR.glob("**/personas_base.yaml")):
        assert validate_ensemble(base.parent, "de") == [], base


# ---- Helfer -----------------------------------------------------------------


def _ask(text: str) -> dict[str, str]:
    return {"role": "user", "content": text}


def _streamer(core, *, think: bool = False, model: str = DEFAULT):
    return YulYenStreamingProvider(
        base_url="",
        persona="LEAH",
        persona_prompt="Du bist LEAH.",
        persona_options={},
        model_name=model,
        llm_core=core,
        think=think,
    )
