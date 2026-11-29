"""Welches Modell spielt — die eine Stelle, die das entscheidet (#85, #105).

Die Regel in drei Zeilen:

1. **Das Ensemble bestimmt**, solange der Betreiber es erlaubt
   (``core.allow_ensemble_models``, Default ``true``): ``default_model:`` in
   ``personas_base.yaml`` ist das gemeinsame Modell des Orchesters, ``model:``
   je Persona ihr Solo-Modell.
2. **``core.model_name`` gilt, wo das Ensemble nichts sagt** — und überall,
   sobald ``allow_ensemble_models: false`` steht. Dann werden Ensemble- und
   Persona-Modelle ignoriert, auch fürs Solo.
3. **Die Profi-Option der WebUI schlägt beides** bis zum Neustart. Die Wahl
   hält ``AppFactory`` (``choose_default_model``), nicht dieses Modul: sie ist
   Laufzeitzustand, keine Konfiguration.

Hier statt in der Factory, weil ``--doctor`` und ``/healthz``
(``core/system_checks.py``) dieselbe Antwort brauchen und die Factory nicht
importieren sollen — sie zieht Gradio.

Warum ein Schalter und keine Rangfolge der Dateien: In ``config.yaml`` steht
*immer* ein ``core.model_name``. Ob er bewusst gesetzt ist oder nur der
ausgelieferte Default, lässt sich nicht unterscheiden — „``config.local.yaml``
schlägt das Ensemble" wäre also eine Regel über Dateinamen, die beim nächsten
Deep-Merge umfällt. Der Schalter sagt dagegen, was der Betreiber will.
"""

from __future__ import annotations

from . import personas


def ensemble_models_allowed(cfg) -> bool:
    """Darf das Ensemble Modelle bestimmen? Nur ein ausdrückliches ``false`` sagt Nein."""
    core = getattr(cfg, "core", {}) or {}
    return core.get("allow_ensemble_models", True) is not False


def configured_model(cfg) -> str:
    """``core.model_name`` — was der Betreiber eingetragen hat."""
    core = getattr(cfg, "core", {}) or {}
    return str(core.get("model_name", "") or "")


def shared_model(cfg) -> str:
    """Das gemeinsame Modell: Orchester, Fazit, Gast und Persona ohne eigenes.

    Ohne Profi-Wahl — die kennt nur ``AppFactory.default_model``.
    """
    if ensemble_models_allowed(cfg):
        try:
            own = personas.get_default_model()
        except (RuntimeError, OSError, KeyError, ValueError, TypeError):
            own = None  # kein lesbares Ensemble: das meldet die Schema-Prüfung
        if own:
            return own
    return configured_model(cfg)


def persona_model(cfg, persona_name: str) -> str | None:
    """Das eigene Solo-Modell einer Persona — oder ``None``, wenn keins gilt.

    ``None`` auch für Namen außerhalb des Ensembles (Gast, Self-Talk-Meta) und
    bei ``allow_ensemble_models: false``.
    """
    if not ensemble_models_allowed(cfg):
        return None
    try:
        return personas.get_model(persona_name)
    except ValueError:
        return None
