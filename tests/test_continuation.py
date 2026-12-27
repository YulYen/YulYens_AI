"""Darf ein gespeichertes Gespräch als Ensemble-Persona fortgesetzt werden?

Die Regel ist zweimal daran gescheitert, dass jemand einen Einstiegspunkt
übersah (#55). Seit der JSON-Austausch weg ist, gibt es noch einen: den Verlauf.
Ein neuer Weg ins Gespräch bekommt hier seinen eigenen Test.
"""

import pytest

from tests.test_web_ui import _history_web_ui
from yulyen_ai.ui.continuation import GUEST_APP, continuable_persona
from yulyen_ai.ui.session import SessionContext

PERSONA_INFO = {"leah": {"name": "LEAH", "description": "warm"}}


# ---- Die Regel selbst -------------------------------------------------------


@pytest.mark.parametrize(
    "persona, app, continuable",
    [
        ("LEAH", "web", True),  # echte Persona, eigenes Gespräch
        ("LEAH", "terminal", True),  # dieselbe, aus dem Terminal
        ("LEAH", "web-import", True),  # Altbestand aus dem JSON-Upload (bis 3.x)
        ("LEAH", GUEST_APP, False),  # Gast, der sich LEAH nennt
        ("Leah", GUEST_APP, False),  # Gast mit abweichender Schreibweise
        ("Leah", "web", False),  # Altzeile ohne Marker — Name fängt sie
        ("Unbekannt", "web", False),  # Persona gibt es nicht (mehr)
    ],
)
def test_continuable_persona_decides_on_app_and_exact_name(persona, app, continuable):
    result = continuable_persona(persona, app, PERSONA_INFO)

    assert (result is not None) is continuable


# ---- Der Verlauf in der WebUI -----------------------------------------------


def test_the_history_refuses_a_guest_conversation(tmp_path):
    web_ui, store = _history_web_ui(tmp_path)
    session = SessionContext()
    cid = store.start(user="local", persona="LEAH", model="m", app=GUEST_APP)
    store.append(cid, "user", "Hallo Gast")

    web_ui._on_history_open(session, cid, "local", PERSONA_INFO, "Tippe")

    assert session.bot is None
