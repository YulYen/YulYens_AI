"""Auf das nächste Token warten, ohne taub für „Stop" zu sein (#113).

Ein Token-Stream ist ein blockierender Iterator: wer in ihm steht, kann keinen
Kill-Switch prüfen. Lädt das Modell noch, vergehen so Sekunden, in denen ein
Klick auf „Stop" nichts bewirkt. Hier zieht deshalb ein eigener Thread die
Token, und der Aufrufer sieht zwischendurch nach dem Schalter.

**Der Thread läuft nie voraus.** Er holt das nächste Token erst, wenn der
Aufrufer es haben will. Die Quelle trägt Zustand, den der Aufrufer danach liest
(`SelfTalkRunner.finished`, `last_stream_stats`): mit einem Puffer dazwischen
stünde dort schon der fertige Beitrag, während der Nutzer beim dritten Wort
anhält.

**Aufgeben heißt nicht abbrechen.** Einen Iterator, der gerade auf das Backend
wartet, kann von außen niemand schließen. Der Thread schließt ihn selbst,
sobald das Warten endet, und sein Token sieht niemand mehr. Bis dahin rechnet
das Modell am alten Prompt; eine neue Frage reiht sich bei Ollama dahinter ein.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable, Generator, Iterable

# Wie oft nach dem Kill-Switch gesehen wird, solange kein Token kommt.
STOP_POLL_S = 0.1


def iter_until_stopped(
    source: Iterable[str], stopped: Callable[[], bool]
) -> Generator[str, None, None]:
    """`source` durchreichen, bis sie endet oder `stopped()` wahr ist.

    Am Ende ist `source` geschlossen — nur nicht, wenn sie beim Anhalten gerade
    auf ein Token wartet; dann folgt das, sobald eines kommt. Ausnahmen der
    Quelle kommen beim Aufrufer an. Ob angehalten wurde, sagt weiter dessen
    eigener Schalter.
    """
    # Ein Eintrag je Anforderung: ein Token, das Ende (None) oder eine Ausnahme.
    results: queue.Queue[str | BaseException | None] = queue.Queue()
    wanted = threading.Semaphore(0)
    abandoned = threading.Event()

    def _pull() -> None:
        try:
            tokens = iter(source)
            while True:
                wanted.acquire()
                if abandoned.is_set():
                    return
                results.put(next(tokens, None))
        except BaseException as exc:  # gehört dem Aufrufer, nicht dem Thread
            results.put(exc)
        finally:
            close = getattr(source, "close", None)
            if close is not None:
                close()

    puller = threading.Thread(target=_pull, daemon=True, name="token-puller")
    puller.start()
    waiting = False
    try:
        while not stopped():
            waiting = True
            wanted.release()
            while True:
                try:
                    result = results.get(timeout=STOP_POLL_S)
                    break
                except queue.Empty:
                    if stopped():
                        return
            waiting = False
            if result is None:
                return
            if isinstance(result, BaseException):
                raise result
            yield result
    finally:
        abandoned.set()
        wanted.release()
        # Wartet der Thread nur auf uns, ist er sofort durch; steckt er im
        # Backend, wäre das Warten auf ihn genau das, was wir vermeiden.
        if not waiting:
            puller.join()
