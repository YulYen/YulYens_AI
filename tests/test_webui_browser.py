"""Rauchtest der WebUI im echten Browser (#61-Vorarbeit).

`test_web_ui_wiring.py` prüft die Verkabelung in-process — es fängt einen
verrutschten Ausgabe-Key oder ein `cancels` auf ein `queue=False`-Event. Was es
nicht sehen kann, ist alles, was **das Frontend** entscheidet: ob ein Generator
seine Yields tatsächlich ausliefert, ob ein Klick die Seite neu lädt, ob eine
Datei durchgereicht wird. Genau diese Klasse von Fehlern ist im Projekt teuer
erkauft worden (#35 Button-Tausch, #69 Theme ohne Reload, die
Dataframe-Stolperfalle) und genau sie bricht bei einem Gradio-Versionssprung.

Der Test läuft deshalb gegen eine **laufende** App mit Dummy-Backend. Er ist
bewusst ein Rauchtest: wenige, dafür belegbare Aussagen über Verhalten, das wir
nicht verlieren wollen.

Ausführen: ``pytest -m browser``. Ohne Playwright oder ohne Chromium wird
sauber übersprungen, statt rot zu werden.
"""

from __future__ import annotations

import glob
import re
import sys
import threading
import time
import warnings
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import gradio as gr
import pytest

pytest.importorskip("playwright", reason="playwright not installed")

from playwright.sync_api import expect, sync_playwright  # noqa: E402

pytestmark = pytest.mark.browser

# Der Container bringt Chromium mit, aber nicht zwingend in der Revision, die
# das installierte Playwright erwartet. Erst den mitgelieferten Build suchen,
# sonst Playwright selbst entscheiden lassen.
# `chrome-linux*`: der Ordner heißt je nach Playwright-Version `chrome-linux`
# oder `chrome-linux64` — mit dem festen Namen griff die Suche ins Leere.
_BUNDLED_CHROMIUM = sorted(
    glob.glob("/opt/pw-browsers/chromium-*/chrome-linux*/chrome")
)


def _launch_browser(playwright):
    kwargs = {"args": ["--no-sandbox"]}
    if _BUNDLED_CHROMIUM:
        kwargs["executable_path"] = _BUNDLED_CHROMIUM[-1]
    return playwright.chromium.launch(**kwargs)


def _slow_stream(self, model_name, messages, options=None, keep_alive=600):
    """Wie DummyLLMCore.stream_chat, nur in vielen kleinen Häppchen.

    Das Original liefert die ganze Antwort in *einem* Chunk. Damit ist ein
    Stream im Browser vorbei, bevor man ihn sehen kann — und der Tausch
    „Senden ⇄ Stop" (#35) wäre nicht prüfbar.
    """
    user_input = ""
    for message in reversed(messages or []):
        if message.get("role") == "user":
            user_input = message.get("content", "") or ""
            break
    if "endegelaende" in str(messages):
        # Der AI-Dialog: nie ein Schlusswort, er läuft bis zum Stop.
        user_input = "noch ein Gedanke"
    if "Modell laden" in user_input:
        time.sleep(8)
    for word in f"ECHO: {user_input}".split(" "):
        time.sleep(0.12)
        yield {"message": {"content": word + " "}}


# Kleinstes gültiges WAV: 44-Byte-Header, null Sample-Bytes. Reicht, damit
# Gradio die Datei als Audio ausliefert — geprüft wird der *Weg*, nicht der Ton.
_EMPTY_WAV = (
    b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    b"\x40\x1f\x00\x00\x80>\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"
)


def _fake_piper_module():
    """Ersatz für `tts.piper_tts` — schreibt ein WAV, ohne Piper zu brauchen.

    Der Handler importiert `create_wav` erst beim Klick (lazy, weil piper auf
    Modulebene importiert). Ein Eintrag in `sys.modules` genügt deshalb.
    """
    module = ModuleType("yulyen_ai.tts.piper_tts")

    def create_wav(text, persona, *, voices_dir, out_wav, tts_cfg, language="de"):
        Path(out_wav).write_bytes(_EMPTY_WAV)
        return str(out_wav)

    module.create_wav = create_wav
    return module


@contextmanager
def _running_app(workdir, **storage_overrides):
    """Startet die echte App auf einem freien Port und gibt ihre URL zurück.

    ``storage_overrides`` ergänzt die `storage`-Sektion — damit lässt sich
    dieselbe App einmal ohne Ablage (die ausgelieferte Lage, #72) und einmal
    mit gemeinsamer Ablage fahren, ohne den Aufbau zu doppeln.
    """
    from yulyen_ai.config.config_singleton import Config
    from yulyen_ai.core.dummy_llm_core import DummyLLMCore
    from yulyen_ai.core.factory import AppFactory

    Config.reset_instance()
    cfg = Config("config.yaml")
    cfg.ensemble = "classic"
    cfg.override("core", {"backend": "dummy", "warm_up": False})
    cfg.override("wiki", {"mode": False})  # kein spaCy-Modell im Container
    cfg.override("ui", {"type": "web"})
    # Vorlesen an, aber mit gestubbtem Piper: geprüft wird, dass Gradio die
    # erzeugte Datei überhaupt ausliefert (unter Gradio 5 strenger bei Pfaden),
    # nicht dass sie gut klingt.
    cfg.override("tts", {"enabled": True, "features": {"web_read_aloud": True}})
    cfg.override("rss", {"enabled": False})
    cfg.override("api", {"enabled": False})
    # Logverzeichnis und Ablage bewusst **auseinander**: was in die Ablage
    # gehört, darf nicht zufällig unter `logs/` landen und trotzdem grün sein.
    cfg.override("logging", {"dir": str(workdir / "logs")})
    # Ablage an, aber ohne Anmeldung: genau die Lage aus #72, in der die
    # Verlauf-Karte wegfallen muss.
    cfg.override(
        "storage",
        {
            "enabled": True,
            "path": str(workdir / "data" / "conv.sqlite3"),
            **storage_overrides,
        },
    )

    captured: dict = {}

    # Die Verfügbarkeitsfragen beantwortet seit #56 `ui/webui_features.py` —
    # dort hängt auch die Prüfung auf installierte Pakete.
    with patch(
        "yulyen_ai.ui.webui_features.module_available",
        lambda name: True,
    ):
        ui = AppFactory().get_ui()
    sys.modules["yulyen_ai.tts.piper_tts"] = _fake_piper_module()

    # `_start_server` läuft **echt**. Der erste Anlauf fing es ab und rief
    # `demo.launch()` selbst — damit prüfte der Browser-Test alles außer dem
    # Startpfad, und genau dort saßen zwei Gradio-6-Brüche (`show_api` weg,
    # `js` nur noch an `launch()`). Abgefangen wird deshalb erst eine Ebene
    # tiefer: `Blocks.launch` bekommt die echten Argumente der App und nur
    # Host/Port/Blockieren von uns.
    real_launch = gr.Blocks.launch

    def _launch_nonblocking(self, **kwargs):
        captured["demo"] = self
        captured["kwargs"] = dict(kwargs)
        kwargs.update(
            server_name="127.0.0.1",
            server_port=None,
            prevent_thread_lock=True,
            quiet=True,
        )
        return real_launch(self, **kwargs)

    with (
        patch.object(gr.Blocks, "launch", _launch_nonblocking),
        patch.object(DummyLLMCore, "stream_chat", _slow_stream),
        warnings.catch_warnings(),
    ):
        warnings.simplefilter("ignore")
        ui.launch()

        demo = captured["demo"]
        try:
            yield type(
                "LiveApp",
                (),
                {
                    "url": demo.local_url,
                    "workdir": workdir,
                    "ui": ui,
                    "launch_kwargs": captured["kwargs"],
                },
            )
        finally:
            demo.close()
            sys.modules.pop("yulyen_ai.tts.piper_tts", None)
            Config.reset_instance()


@pytest.fixture(scope="module")
def live_app(tmp_path_factory):
    """Die App, wie sie ausgeliefert wird: ohne Anmeldung, also ohne Ablage."""
    with _running_app(tmp_path_factory.mktemp("webui")) as app:
        yield app


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        instance = _launch_browser(playwright)
        try:
            yield instance
        finally:
            instance.close()


@contextmanager
def _open_page(browser, url):
    # `locale` festnageln: Gradio 6 übersetzt sein *eigenes* Bedienchrom nach
    # der Browsersprache — der Daumen heißt auf einem deutschen System
    # „Gefällt mir", auf einem englischen „Like". Ohne diese Zeile hängt der
    # Selektor unten an der Spracheinstellung des Rechners, auf dem der Test
    # gerade läuft; er war genau deshalb auf einem deutschen Windows rot und
    # auf dem Linux-Runner grün. Unsere eigenen Texte bleiben davon unberührt,
    # sie kommen aus `locales/de.yaml` und folgen `language:` in der Config —
    # deshalb wird hier weiter auf „Senden" und „Verlauf" gewartet.
    context = browser.new_context(locale="en-US")
    page = context.new_page()
    # Nicht `networkidle`: Gradio hält eine Verbindung offen, der Zustand tritt
    # nie ein. Stattdessen auf ein Element warten, das die App gebaut hat.
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_selector(".persona-card", timeout=30_000)
    try:
        yield page
    finally:
        context.close()


@pytest.fixture
def page(browser, live_app):
    with _open_page(browser, live_app.url) as opened:
        yield opened


def _pick_persona(page, name="LEAH"):
    page.get_by_role("button", name=name, exact=False).first.click()
    expect(page.get_by_placeholder("Schreibe…")).to_be_visible(timeout=15_000)


def _ask(page, question):
    page.get_by_placeholder("Schreibe…").fill(question)
    page.get_by_role("button", name="Senden", exact=False).first.click()


# ---- Der Chat lebt --------------------------------------------------------


def test_a_persona_answers_and_the_tokens_arrive_in_the_browser(page):
    """Die Kernaussage: ein Generator-Handler liefert seine Yields ans Frontend."""
    _pick_persona(page)
    _ask(page, "Hallo Welt")
    expect(page.get_by_text("ECHO: Hallo Welt")).to_be_visible(timeout=30_000)


def test_the_portrait_opens_the_chat_and_the_cursor_is_in_the_input(page):
    """Das Bild sieht klickbar aus; danach soll man lostippen können."""
    page.locator(".persona-img img").first.click()
    field = page.get_by_role("textbox", name="Nachricht")
    expect(field).to_be_focused(timeout=15_000)

    page.keyboard.type("Ohne Klick")
    page.keyboard.press("Enter")

    # Bis zum ersten Wort steht ein Zeichen da, danach die Antwort.
    bot = page.locator(".chat [data-testid=bot]")
    expect(bot).to_have_text("…", timeout=5_000)
    expect(bot).to_contain_text("ECHO: Ohne Klick", timeout=30_000)
    # Das Porträt im Kopf tut nichts, also ist es auch kein Knopf.
    expect(page.get_by_role("button", name="LEAH")).to_have_count(0)


def test_on_a_touch_screen_the_keyboard_stays_down(browser, live_app):
    context = browser.new_context(
        locale="en-US",
        viewport={"width": 390, "height": 844},
        has_touch=True,
        is_mobile=True,
    )
    try:
        page = context.new_page()
        page.goto(live_app.url, wait_until="domcontentloaded")
        _pick_persona(page)
        page.wait_for_timeout(1_200)  # so lange versucht es das Skript höchstens
        expect(page.get_by_placeholder("Schreibe…")).not_to_be_focused()
    finally:
        context.close()


def test_the_send_button_turns_into_stop_while_streaming(page):
    """#35: der Tausch reist in denselben Yields mit, nicht als Folge-Event.

    Als eigenes `.then()`-Event kostete er ~3,5 s bis zum ersten Token. Wäre er
    je wieder eines, erschiene Stop erst, wenn der Stream fast durch ist.
    """
    _pick_persona(page)
    _ask(page, "Bitte etwas laenger antworten damit der Stream sichtbar bleibt")
    expect(page.get_by_role("button", name="Stop", exact=False)).to_be_visible(
        timeout=5_000
    )
    # …und danach ist wieder Senden da.
    expect(page.get_by_role("button", name="Senden", exact=False).first).to_be_visible(
        timeout=30_000
    )


def test_stop_works_while_the_model_is_still_loading(page):
    """#113: vorher tat der Klick nichts, bis das erste Wort kam."""
    _pick_persona(page)
    _ask(page, "Erst das Modell laden")
    page.get_by_role("button", name="Stop").click(timeout=5_000)

    bot = page.locator(".chat [data-testid=bot]")
    expect(bot).to_have_text("…[abgebrochen]", timeout=3_000)
    expect(page.get_by_role("button", name="Nochmal")).to_be_visible()

    # Der alte Lauf hängt noch — die nächste Frage kommt trotzdem durch.
    _ask(page, "Und jetzt")
    expect(bot.nth(1)).to_contain_text("ECHO: Und jetzt", timeout=5_000)
    expect(bot).to_have_count(2)


def test_the_status_line_reports_context_and_speed_after_an_answer(page):
    """#36: die Statuszeile kommt erst im Schluss-Yield."""
    _pick_persona(page)
    _ask(page, "Kurz")
    # `.chat-status` sitzt sowohl am Gradio-Block als auch am Markdown darin —
    # ohne `.prose` wäre das ein strict-mode-Treffer auf zwei Elemente.
    status = page.locator(".prose.chat-status")
    expect(status).to_contain_text("Kontext", timeout=30_000)
    expect(status).to_contain_text("Tok/s")
    # Die genauen Zahlen stehen im Tooltip — Gradio säubert Markdown-HTML, das
    # `title` muss das überleben.
    expect(status.locator("[title*='Token']")).to_have_count(1)


@pytest.mark.parametrize("size", [(1280, 860), (390, 844)], ids=["desktop", "handy"])
def test_the_input_is_on_screen_without_scrolling(browser, live_app, size):
    """Porträt, Begrüßung und fester Chat schoben sie früher unter den Rand."""
    width, height = size
    context = browser.new_context(
        locale="en-US", viewport={"width": width, "height": height}
    )
    try:
        page = context.new_page()
        page.goto(live_app.url, wait_until="domcontentloaded")
        _pick_persona(page)
        expect(page.get_by_placeholder("Schreibe…")).to_be_in_viewport(ratio=1)
        _ask(page, "Passt das")
        expect(page.get_by_role("button", name="Nochmal")).to_be_visible(timeout=30_000)

        # Die klebende Eingabezeile allein bewiese nichts: ohne passende
        # Chat-Höhe läge sie über den Knöpfen darüber. Also: nichts zu scrollen.
        assert page.evaluate("document.documentElement.scrollHeight") <= height
        expect(page.get_by_placeholder("Schreibe…")).to_be_in_viewport(ratio=1)
        expect(page.get_by_role("button", name="Senden")).to_be_in_viewport(ratio=1)
        assert page.evaluate("document.documentElement.scrollWidth") <= width

        # Auch eine lange Eingabe wächst nicht aus dem Bild: das Feld wird
        # innen gescrollt, und die Zeile klebt am unteren Rand.
        page.get_by_placeholder("Schreibe…").fill("Eine sehr lange Frage. " * 40)
        expect(page.get_by_placeholder("Schreibe…")).to_be_in_viewport(ratio=1)
    finally:
        context.close()


def test_there_is_no_trash_can_over_the_chat(page):
    """Gradios „Chat leeren" leert nur die Anzeige, das Modell weiß noch alles.

    Abschalten lässt sich der Knopf nicht, das CSS blendet ihn aus — und ein
    Gradio-Sprung kann die Klasse umbenennen. Deshalb wird im Browser geprüft.
    """
    _pick_persona(page)
    _ask(page, "Merk dir das")
    expect(page.get_by_text("ECHO: Merk dir das")).to_be_visible(timeout=30_000)

    expect(page.get_by_role("button", name=re.compile("clear", re.I))).to_have_count(0)
    # Das Kopieren an der Antwort bleibt.
    expect(
        page.get_by_role("button", name=re.compile("copy", re.I)).first
    ).to_be_visible()


# ---- AI-Dialog -------------------------------------------------------------


def _choose(page, label, option):
    page.get_by_label(label, exact=True).click()
    page.get_by_role("option", name=option).first.click()


def test_a_dialog_can_be_stopped_and_stays_readable(page):
    """Er läuft ohne Obergrenze — also muss Anhalten gehen, ohne ihn zu verlieren."""
    page.get_by_role("button", name="Paar auswählen").click()
    _choose(page, "Persona A", "LEAH")
    _choose(page, "Persona B", "PETER")
    page.get_by_label("Start-Prompt").fill("Plant ein Picknick")
    page.get_by_label("Start-Prompt").press("Enter")

    bubbles = page.locator(".chat [data-testid='bot']")
    expect(bubbles.nth(2)).to_contain_text("LEAH", timeout=30_000)
    expect(bubbles.nth(1)).to_contain_text("PETER")
    expect(page.get_by_role("button", name="Dialog starten")).not_to_be_visible()

    page.get_by_role("button", name="Stop").click()

    expect(page.get_by_text("Dialog angehalten.")).to_be_visible(timeout=10_000)
    expect(page.get_by_role("button", name="Stop")).not_to_be_visible()
    expect(bubbles.first).to_contain_text("noch ein Gedanke")
    # Es kommt wirklich nichts mehr nach.
    before = bubbles.count()
    page.wait_for_timeout(1_500)
    assert bubbles.count() == before

    page.get_by_role("button", name="Neuer Dialog").click()
    expect(page.get_by_label("Start-Prompt")).to_have_value("Plant ein Picknick")


# ---- Theme (#69) ----------------------------------------------------------


def test_the_theme_toggle_does_not_reload_the_page(page):
    """#69: der Umschalter waren zwei `<a href>` — ein Klick kostete die Sitzung.

    Nachgestellt wird genau der Verlust: getippter, noch nicht abgeschickter
    Text muss den Klick überleben. Zusätzlich eine Marke am `window`, die ein
    Reload zuverlässig abräumt.
    """
    _pick_persona(page)
    page.evaluate("window.__yulyen_marker = 'ueberlebt'")
    page.get_by_placeholder("Schreibe…").fill("noch nicht abgeschickt")

    before = page.evaluate("document.body.classList.contains('dark')")
    page.locator("#theme-toggle").click()

    page.wait_for_function(
        f"document.body.classList.contains('dark') !== {str(before).lower()}",
        timeout=5_000,
    )
    assert page.evaluate("window.__yulyen_marker") == "ueberlebt"
    expect(page.get_by_placeholder("Schreibe…")).to_have_value("noch nicht abgeschickt")


def test_the_theme_choice_survives_a_real_reload(page, live_app):
    """Die Wahl liegt im localStorage und wird nach Gradios Init zurückgeholt."""
    page.locator("#theme-toggle").click()
    chosen = page.evaluate("document.body.classList.contains('dark')")

    page.reload(wait_until="domcontentloaded")
    page.wait_for_function(
        f"document.body.classList.contains('dark') === {str(chosen).lower()}",
        timeout=5_000,
    )


# ---- Ablage ohne Anmeldung (#72) -----------------------------------------


def test_without_a_login_there_is_no_history_card(page):
    """#72: `DisabledAuth` gibt allen dieselbe Identität — also kein Verlauf.

    Eine Karte über einem NullStore verspricht etwas, das sich nie füllt.
    """
    expect(page.get_by_text("Frühere Gespräche", exact=False)).to_have_count(0)


# ---- Keine Bewertungsdaumen (seit 4.0) -----------------------------------


def test_an_answer_carries_no_thumbs(page):
    """Die 👍/👎-Votes sind mit 4.0 gegangen; `.like()` schaltete die Daumen ein.

    Gradio zeigt sie nur, solange ein `.like()`-Handler gebunden ist. Bleibt
    einer stehen, erscheinen sie wieder — und ein Klick ginge ins Leere.
    """
    _pick_persona(page)
    _ask(page, "Ohne Daumen")
    expect(page.get_by_text("ECHO: Ohne Daumen")).to_be_visible(timeout=30_000)

    expect(page.get_by_role("button", name=re.compile(r"^like$", re.I))).to_have_count(
        0
    )


# ---- Dateien, die die App ausliefert -------------------------------------
#
# Der Weg ist an mehreren Stellen zerbrechlich: die Dateien entstehen in einem
# Temp-Verzeichnis (`_delivery_dir`), haengen an der Sitzung
# (`SessionContext.tmp_files`) und muessen von Gradio nach draussen gereicht
# werden. Gradio kopiert sie dafuer in seinen eigenen Cache — was auf einer
# neuen Hauptversion sowohl an Pfadregeln als auch am Ausliefern haengen kann.
# In-process sieht man davon nichts: dort steht am Ende nur ein `gr.update`
# mit einem Pfad, und ob der Browser die Datei je bekommt, sagt es nicht.


def test_read_aloud_delivers_a_playable_file(page):
    """Der WAV-Weg (#25): erzeugt in einem tmp-Verzeichnis, geliefert von Gradio.

    Piper ist gestubbt — es geht um die Auslieferung, nicht um die Stimme.

    Geprüft wird der **Netzverkehr**, nicht das `src`-Attribut des Players.
    Wie eine Audio-Komponente ihre Quelle intern anhängt, ist Gradios Sache und
    hat sich zwischen Hauptversionen schon geändert; ob die Datei über die
    Leitung geht, ist die Aussage, die wir wirklich meinen — und genau die, die
    ein strengerer Pfad-Check (`allowed_paths`) brechen würde.
    """
    delivered: list[tuple[str, int]] = []
    page.on(
        "response",
        lambda r: delivered.append((r.url, r.status)) if ".wav" in r.url else None,
    )

    _pick_persona(page)
    _ask(page, "Lies mich vor")
    expect(page.get_by_text("ECHO: Lies mich vor")).to_be_visible(timeout=30_000)

    page.get_by_role("button", name=re.compile("vorlesen", re.I)).first.click()

    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and not delivered:
        page.wait_for_timeout(250)
    assert delivered, "der Browser hat nie eine .wav-Datei angefordert"

    url, status = delivered[-1]
    # 206 ist kein Fehler: der Player fordert Audio als Range-Request an, und
    # Gradio 6 beantwortet das mit Teilinhalt. Nur 200 zu erlauben wäre eine
    # Aussage über den Transportweg, nicht über die Auslieferung.
    assert status in (200, 206), f"WAV nicht ausgeliefert: HTTP {status} für {url}"
    body = page.request.get(url).body()
    assert body.startswith(b"RIFF"), "keine WAV-Daten am Ende der Leitung"


# ---- Der Server steht überhaupt ------------------------------------------


def test_the_app_serves_without_a_backend_thread_dying(live_app):
    """Ein Sanity-Check, der ohne Browser auskommt."""
    assert live_app.url.startswith("http://127.0.0.1")
    assert any(t.is_alive() for t in threading.enumerate())


def test_the_real_start_path_hands_over_the_load_script(live_app):
    """Diese Fixture faehrt `_start_server` echt — hier steht, warum das zaehlt.

    Der erste Anlauf fing `_start_server` ab und rief `demo.launch()` selbst.
    Damit lief der Browser-Test an genau dem Pfad vorbei, auf dem zwei
    Gradio-6-Brueche sassen: `show_api` gibt es nicht mehr (TypeError beim
    Start), und `js` wirkt nur noch an `launch()`.
    """
    kwargs = live_app.launch_kwargs
    assert kwargs.get("js"), "das Lade-Skript erreicht launch() nicht"
    assert "show_api" not in kwargs, "show_api gibt es in Gradio 6 nicht mehr"
    assert "api" not in (kwargs.get("footer_links") or [])


# ---- Frage an alle (#20/#23) ----------------------------------------------


def test_ask_all_streams_an_answer_from_every_persona(page):
    """Der Weg, der im Browser bisher ungeprüft war (#97 zog ihn in ein eigenes Modul).

    Vier Worker schreiben parallel in **eine** Markdown-Komponente; ob deren
    Yields ankommen und die Eingabe danach wieder frei ist, entscheidet das
    Frontend — in-process steht am Ende nur ein Tupel aus `gr.update`.
    """
    page.get_by_role("button", name="Frage stellen", exact=False).first.click()
    question = page.get_by_placeholder("Deine Frage an alle …")
    expect(question).to_be_visible(timeout=15_000)

    question.fill("Was meint ihr")
    question.press("Enter")

    # `.prose` aus demselben Grund wie bei `.chat-status`: die Klasse sitzt am
    # Block *und* am Markdown darin.
    results = page.locator(".prose.ask-all-results")
    for persona in ("LEAH", "DORIS", "PETER", "POPCORN"):
        expect(results).to_contain_text(persona, timeout=30_000)
    expect(results.get_by_text("ECHO: Was meint ihr")).to_have_count(4, timeout=30_000)
    # Die Runde ist erst vorbei, wenn die Eingabe wieder bedienbar ist.
    expect(question).to_be_editable(timeout=30_000)


def test_ask_all_can_be_stopped_and_asked_again(page):
    page.get_by_role("button", name="Frage stellen", exact=False).first.click()
    question = page.get_by_role("textbox", name="Frage an alle")
    expect(question).to_be_focused(timeout=15_000)
    page.keyboard.type("Eine Frage " + "mit vielen Worten " * 20)
    page.keyboard.press("Enter")

    results = page.locator(".prose.ask-all-results")
    expect(results).to_contain_text("ECHO:", timeout=15_000)
    page.get_by_role("button", name="Stop").click()

    # Ganz käme die Antwort erst nach rund acht Sekunden.
    expect(results.get_by_text("[abgebrochen]")).to_have_count(4, timeout=4_000)
    expect(page.get_by_role("button", name="Stop")).to_have_count(0)
    expect(page.get_by_role("button", name="Senden")).to_be_visible()

    question.fill("Noch eine")
    question.press("Enter")
    expect(results.get_by_text("ECHO: Noch eine")).to_have_count(4, timeout=30_000)


# ---- Verlauf mit Ablage (#25/#54) -----------------------------------------


@pytest.fixture(scope="module")
def recording_app(tmp_path_factory):
    """Dieselbe App mit gemeinsamer Ablage — die Lage, in der es einen Verlauf gibt.

    Bewusst als **letzte** App des Moduls: beide laufen bis zum Modulende, und
    die Config ist ein Singleton. Tests gegen `live_app` stehen deshalb alle
    weiter oben.
    """
    with _running_app(
        tmp_path_factory.mktemp("webui-store"), shared_without_login=True
    ) as app:
        yield app


def _open_history(page):
    page.locator(".compact-card").filter(has_text="Verlauf").get_by_role(
        "button", name="Öffnen", exact=True
    ).first.click()


def test_a_conversation_can_be_reopened_and_continued_from_the_history(
    browser, recording_app
):
    """Aufzeichnen, wiederfinden, fortsetzen — durch die echte Oberfläche.

    Die Kette hat drei Nähte, die sich in dieser Woche alle geändert haben:
    die Ablage spiegelt den Verlauf (#59/#87), der Verlauf-Handler lädt mit
    dem Nutzer der Sitzung, und das Fortsetzen schreibt in **dasselbe**
    Gespräch statt in ein neues. Geprüft wird am Ende gegen die Datei.
    """
    from yulyen_ai.storage.store import SqliteStore

    with _open_page(browser, recording_app.url) as page:
        _pick_persona(page)
        _ask(page, "Merke dir das")
        expect(page.get_by_text("ECHO: Merke dir das")).to_be_visible(timeout=30_000)

        page.get_by_role("button", name="Zur Auswahl").click()
        _open_history(page)
        page.get_by_label("Gespräch", exact=True).click()
        page.get_by_role("option", name=re.compile("Merke dir das")).first.click()
        page.get_by_role("button", name="Öffnen ▶").click()

        expect(page.get_by_text("ECHO: Merke dir das")).to_be_visible(timeout=15_000)
        expect(page.get_by_role("button", name="Nochmal", exact=False)).to_be_visible()
        _ask(page, "Und weiter")
        expect(page.get_by_text("ECHO: Und weiter")).to_be_visible(timeout=30_000)

    store = SqliteStore(recording_app.workdir / "data" / "conv.sqlite3")
    conversations = store.list_conversations()
    with_messages = [ref for ref in conversations if ref.message_count]
    assert len(with_messages) == 1, "Fortsetzen darf kein zweites Gespräch anlegen"
    _ref, messages = store.load(with_messages[0].id)
    # `strip()`: der Test-Stream liefert Wörter mit angehängtem Leerzeichen.
    assert [m["content"].strip() for m in messages] == [
        "Merke dir das",
        "ECHO: Merke dir das",
        "Und weiter",
        "ECHO: Und weiter",
    ]


def test_the_history_export_delivers_a_markdown_file(browser, recording_app):
    """Der einzige Weg, ein Gespräch als Datei mitzunehmen (JSON ging mit 4.0).

    In-process steht am Ende nur ein `gr.update` mit einem Pfad — ob Gradio die
    Datei aus dem Temp-Verzeichnis wirklich ausliefert, sieht man nur hier.
    """
    with _open_page(browser, recording_app.url) as page:
        _pick_persona(page)
        _ask(page, "Sichere mich")
        expect(page.get_by_text("ECHO: Sichere mich")).to_be_visible(timeout=30_000)

        page.get_by_role("button", name="Zur Auswahl").click()
        _open_history(page)
        page.get_by_label("Gespräch", exact=True).click()
        page.get_by_role("option", name=re.compile("Sichere mich")).first.click()
        expect(page.get_by_text("ECHO: Sichere mich")).to_be_visible(timeout=15_000)
        page.get_by_role("button", name="Als Markdown", exact=False).click()

        link = page.locator("a[download], .download-link a, a[href*='/file=']").first
        expect(link).to_be_visible(timeout=30_000)
        with page.expect_download(timeout=30_000) as info:
            link.click()
        assert info.value.suggested_filename.endswith(".md")
        assert "ECHO: Sichere mich" in Path(info.value.path()).read_text("utf-8")


def test_deleting_asks_first_and_only_for_the_chosen_conversation(
    browser, recording_app
):
    with _open_page(browser, recording_app.url) as page:
        _pick_persona(page)
        _ask(page, "Lösch mich")
        expect(page.get_by_text("ECHO: Lösch mich")).to_be_visible(timeout=30_000)
        page.get_by_role("button", name="Zur Auswahl").click()
        _open_history(page)

        delete = page.get_by_role("button", name="Löschen 🗑")
        question = page.get_by_text("Dieses Gespräch endgültig löschen?")
        expect(delete).to_be_disabled()
        page.get_by_label("Gespräch", exact=True).click()
        page.get_by_role("option", name=re.compile("Lösch mich")).first.click()

        delete.click()
        expect(question).to_be_visible()
        page.get_by_role("button", name="Abbrechen").click()
        expect(question).not_to_be_visible()
        expect(page.get_by_text("ECHO: Lösch mich")).to_be_visible()

        delete.click()
        page.get_by_role("button", name="Ja, löschen").click()
        expect(page.get_by_text("Gespräch gelöscht.")).to_be_visible(timeout=15_000)
        expect(delete).to_be_disabled()
        page.get_by_label("Gespräch", exact=True).click()
        expect(page.get_by_role("option", name=re.compile("Lösch mich"))).to_have_count(
            0
        )


# ---- Startseite (#68) ------------------------------------------------------


@pytest.mark.parametrize("width", [390, 820], ids=["handy", "tablet"])
def test_on_small_screens_the_personas_stand_in_pairs(browser, live_app, width):
    """Zu zweit nebeneinander, ohne dass die Seite seitlich scrollt."""
    context = browser.new_context(
        locale="en-US", viewport={"width": width, "height": 1100}
    )
    try:
        page = context.new_page()
        page.goto(live_app.url, wait_until="domcontentloaded")
        boxes = []
        for name in ("LEAH", "DORIS", "PETER", "POPCORN"):
            button = page.get_by_role("button", name=f"{name} wählen")
            expect(button).to_be_visible(timeout=30_000)
            boxes.append(button.bounding_box())
        leah, doris, peter, popcorn = boxes
        assert leah["y"] == pytest.approx(doris["y"], abs=2)
        assert peter["y"] == pytest.approx(popcorn["y"], abs=2)
        assert peter["y"] > leah["y"] + 50
        assert page.evaluate("document.documentElement.scrollWidth") <= width
    finally:
        context.close()


def test_more_unfolds_the_guest_and_the_model_choice(browser, live_app):
    """Zugeklappt heißt nicht versteckt: ein Klick auf „Mehr" holt beides."""
    with _open_page(browser, live_app.url) as page:
        guest = page.get_by_role("button", name="Gast anlegen")
        more = page.get_by_role("button", name=re.compile("^Mehr"))
        expect(more).to_be_visible(timeout=30_000)
        expect(guest).not_to_be_visible()

        more.click()

        expect(guest).to_be_visible()
        expect(page.get_by_label("Modell", exact=True)).to_be_visible()
