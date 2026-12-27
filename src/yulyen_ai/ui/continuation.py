"""Darf dieses gespeicherte Gespräch als Ensemble-Persona fortgesetzt werden?

Gebraucht wird die Regel dort, wo ein gespeichertes Gespräch wieder zum Chat
wird: Verlauf → Öffnen. Wer einen zweiten solchen Weg baut, fragt hier und
prüft nicht selbst — als es drei gab (Verlauf, JSON-Upload, Laden im Terminal;
die letzten beiden sind mit 4.0 gestrichen), wurde die Regel zweimal gebaut und
der dritte Weg übersehen (#55). Deshalb auf Primitiven (`str`, `dict`) statt
auf `ConversationRef`.
"""

from __future__ import annotations

from typing import Any

# Marker im `app`-Feld eines Gesprächs, das eine Gast-Persona geführt hat.
# Gast-Personas leben nur in ihrer Sitzung (#28) — ihr System-Prompt existiert
# danach nirgends mehr.
GUEST_APP = "web-guest"


def continuable_persona(
    persona_name: str | None,
    app: str | None,
    persona_info: dict[str, dict[str, Any]] | None,
) -> dict[str, Any] | None:
    """Die Ensemble-Persona zu einem Gespräch — oder ``None``.

    Zwei Hürden, weil eine allein nicht reicht: Gast-Gespräche tragen ein
    eigenes ``app``, und der Name muss **exakt** stimmen. Sonst öffnete ein Gast
    namens „Leah" das Gespräch still als die echte LEAH weiter, weil die
    Auflösung über ``persona.lower()`` läuft — ohne jeden Hinweis, dass ab da
    ein anderer System-Prompt antwortet. Die Namensprüfung deckt zusätzlich
    Gast-Gespräche ab, die vor der Einführung des eigenen ``app`` entstanden
    sind.
    """
    if app == GUEST_APP:
        return None
    persona = (persona_info or {}).get((persona_name or "").lower())
    if not persona or persona.get("name") != persona_name:
        return None
    return persona
