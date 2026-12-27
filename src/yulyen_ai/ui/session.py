"""Was zu *einer* Browser-Sitzung der WebUI gehört.

Die `WebUI` ist ein Singleton der `AppFactory` — sie wird einmal gebaut und
bedient alle Browser. Persona, Streamer und die Kill-Switches am Objekt zu
halten hieß deshalb: **zwei gleichzeitige Sitzungen teilen sie sich.** Wählt A
LEAH und B danach DORIS, landet A's nächste Frage bei DORIS, samt Eintrag in
deren Gespräch.

Der Zustand gehört also in ein `gr.State` — genau dorthin, wo `history_state`,
`user_state` und `conversation_state` längst liegen. Gradio legt für jede
Browser-Sitzung **eine eigene Kopie** des Default-Werts an
(`SessionState.__getitem__` in `gradio/state_holder.py` macht einmalig ein
`deepcopy` und merkt sie sich), deshalb genügt es, dieses Objekt als `inputs=`
durchzureichen und in-place zu ändern — es muss nicht als Output zurück.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any


@dataclass
class SessionContext:
    """Der Zustand einer Browser-Sitzung. Default-Instanz = frische Sitzung."""

    # Gewählte Persona und ihr Streamer. Beide sind None, solange die Sitzung
    # auf dem Startraster steht.
    bot: str | None = None
    streamer: Any = None

    # Kill switch für Einzelchat/Briefing/Self-Talk (#35) bzw. für den
    # Ask-All-Broadcast. Nötig, weil Gradios `cancels` nur den asyncio-Task
    # abbricht: das `finally` eines laufenden Generator-Handlers läuft dabei
    # nicht zuverlässig, die Arbeit im Backend liefe weiter.
    stream_stop: threading.Event | None = None
    ask_all_stop: threading.Event | None = None

    # Temporäre Dateien, die diese Sitzung ausliefert (WAV, Markdown) —
    # je Art die zuletzt erzeugte. Sie muss den Response überleben, die
    # vorherige darf beim nächsten Mal weg.
    tmp_files: dict[str, str] = field(default_factory=dict)

    def arm_stream_stop(self) -> threading.Event:
        """Frischer Kill-Switch für den Stream, der gleich beginnt (#35)."""
        stop = threading.Event()
        self.stream_stop = stop
        return stop

    def stop_requested(self, stop: threading.Event) -> bool:
        """Soll *dieser* Stream aufhören?

        Über Identität geprüft: ein neuer Stream ersetzt `stream_stop`, und ein
        noch laufender alter darf auf den Schalter des neuen nicht reagieren.
        """
        return self.stream_stop is stop and stop.is_set()

    def disarm_stream_stop(self, stop: threading.Event) -> None:
        """Der Stream ist zu Ende — seinen Schalter abräumen, nicht den des nächsten."""
        if self.stream_stop is stop:
            self.stream_stop = None

    def request_stream_stop(self) -> None:
        """Den laufenden Stream anhalten; ohne einen passiert nichts."""
        if self.stream_stop is not None:
            self.stream_stop.set()

    def clear_persona(self) -> None:
        """Zurück aufs Startraster: keine Persona, kein Streamer."""
        self.bot = None
        self.streamer = None
