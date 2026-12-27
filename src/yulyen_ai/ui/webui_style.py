"""Wie die WebUI aussieht: Farbe und CSS.

Getrennt vom Layout (`webui_layout.py`), das sagt, *was* auf der Seite steht.

**Die Akzentfarbe steht genau hier**, in `ACCENT`. Das CSS nennt keine Farbe,
sondern nur Gradios Variablen (`--color-accent`, `--button-primary-…`) — so
folgen Knöpfe, Häkchen, Regler und Fokusrahmen derselben Einstellung, hell wie
dunkel. Ein hart geschriebener Farbwert im CSS machte daraus wieder zwei
Stellen.
"""

from __future__ import annotations

import gradio as gr

# Petrol, die Farbe von LEAHs Pullover: ruhiger Gegenpol zu den warmen
# Porträts, und mit genug Abstand zum Rot von „Stop" und „Löschen".
ACCENT = gr.themes.colors.teal


def build_theme() -> gr.themes.Base:
    """Gradios Default-Theme mit unserer Akzentfarbe.

    Gefüllte Knöpfe nehmen die Stufe 700 statt Gradios 500: weiße Schrift hat
    auf Petrol 500 nur rund 2,5:1 Kontrast, auf 700 rund 5,5:1 (WCAG AA: 4,5).
    """
    return gr.themes.Default(primary_hue=ACCENT, secondary_hue=ACCENT).set(
        color_accent="*primary_600",
        button_primary_background_fill="*primary_700",
        button_primary_background_fill_hover="*primary_800",
        button_primary_background_fill_dark="*primary_700",
        button_primary_background_fill_hover_dark="*primary_600",
    )


PAGE_CSS = """
/* ---- Startseite (#68) ---- */
/* Gradios Group legt eine graue Fläche unter alles; hier tragen die Karten. */
.start-page, .start-page > .styler {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    overflow: visible !important;
}
.start-page > .styler { gap: 16px !important; }
.card-row { gap: 16px !important; }

/* Gradio setzt `elem_classes` einer Group auf zwei verschachtelte Elemente —
   gerahmt wird nur das äußere, sonst steht der Rahmen doppelt. */
.persona-card {
    background: var(--background-fill-primary) !important;
    border: 1px solid var(--border-color-primary) !important;
    border-radius: 14px !important;
    padding: 14px !important;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.07) !important;
    text-align: center;
    height: 100%;
}
.persona-card .persona-card {
    border: none !important;
    border-radius: 0 !important;
    padding: 0 !important;
    box-shadow: none !important;
}
/* Gradio-Group wickelt Inhalte in .styler; dort das Flex-Layout setzen,
   damit die Buttons aller Karten unten bündig abschließen. */
.persona-card > .styler {
    display: flex;
    flex-direction: column;
    height: 100%;
    background: transparent !important;
}
/* Nur der Knopf der Karte: auch das Porträt steckt in einem <button>. */
.persona-card > .styler > button {
    margin-top: auto;
    padding: 8px 12px;
    border: 1px solid var(--color-accent) !important;
    border-radius: 8px !important;
    background: transparent;
    font-size: 0.95rem;
}
.persona-card > .styler > button:hover,
.persona-card > .styler > button:focus-visible {
    background: var(--button-primary-background-fill) !important;
    color: var(--button-primary-text-color) !important;
}
.persona-img, .persona-img button { width: 100%; border: none !important; }
/* !important: Gradios komponenten-eigene img-Styles sind spezifischer */
.persona-card img {
    width: 100%;
    height: 170px !important;
    object-fit: cover;
    border-radius: 10px;
}
/* `!important`: Gradios `.prose *` setzt Abstände sonst auf null. Unter dem
   Text `padding`, weil Gradio den Außenabstand des letzten Elements abschneidet. */
.persona-card .name { font-weight: 600; font-size: 1.1rem; margin: 10px 0 4px !important; }
.persona-card .desc { font-size: 0.9rem; padding-bottom: 12px !important; }
/* Solo-Modell (#85): nur sichtbar, wenn es vom Default abweicht */
.persona-card .solo-model {
    font-size: 0.8rem;
    font-family: var(--font-mono, monospace);
    opacity: 0.8;
    margin-bottom: 4px;
}

/* Flache Karte: Icon, Text, Knopf in einer Zeile. */
.compact-card > .styler {
    flex-direction: row;
    align-items: center;
    gap: 14px !important;
    text-align: left;
}
.compact-card > .styler > * { flex: 0 0 auto; width: auto; min-width: 0; }
.compact-card > .styler > :nth-child(2) { flex: 1 1 0; }
.compact-card > .styler > button { margin: 0; }
.compact-card .name, .compact-card .desc {
    margin: 0 !important;
    padding: 0 !important;
}

/* Icons der Funktionskarten (#70). `currentColor` nimmt das Theme mit. */
.card-icon { display: flex; align-items: center; justify-content: center; }
.card-icon svg {
    height: 36px;
    width: 36px;
    color: var(--body-text-color, currentColor);
    opacity: 0.75;
}

/* „Mehr": zugeklappt, aber sichtbar klickbar — gerahmt wie die Karten, die
   ganze Zeile reagiert, und der Pfeil sieht aus wie ihre Knöpfe. Der lange
   Selektor muss sein: eine Group nimmt ihren Kindern sonst den Rahmen. */
.start-page > .styler > .block.advanced-accordion.advanced-accordion {
    border: 1px solid var(--border-color-primary) !important;
    border-radius: 14px !important;
    background: var(--background-fill-primary) !important;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.07) !important;
    padding: 0 !important;
}
.advanced-accordion > .label-wrap {
    align-items: center;
    margin: 0;
    padding: 12px 14px 12px 24px;
    border-radius: 13px;
    text-align: left;
}
.advanced-accordion > .label-wrap > span:first-child {
    font-size: 1.1rem;
    font-weight: 600;
}
/* Gradio dreht den Pfeil per Inline-Style zur Seite; hier zeigt er nach unten
   (aufklappen) oder oben (zuklappen). */
.advanced-accordion > .label-wrap > .icon {
    display: flex;
    align-items: center;
    justify-content: center;
    flex: 0 0 auto;
    width: 38px;
    height: 38px;
    border: 1px solid var(--color-accent);
    border-radius: 8px;
    font-size: 0.95rem;
    transform: none !important;
}
.advanced-accordion > .label-wrap.open > .icon { transform: rotate(180deg) !important; }
.advanced-accordion > .label-wrap:hover { background: var(--background-fill-secondary); }
.advanced-accordion > .label-wrap:hover > .icon,
.advanced-accordion > .label-wrap:focus-visible > .icon {
    background: var(--button-primary-background-fill);
    color: var(--button-primary-text-color);
}
.advanced-accordion > .label-wrap ~ * { padding: 4px 14px 14px; }
.advanced-accordion .persona-card { height: auto; }
.advanced-accordion .column { gap: 12px !important; }
/* Gradio legt um Formularfelder eine eigene Fläche — im Dunkeln ein Klotz. */
.advanced-accordion .form, .advanced-accordion .form > .block {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    padding: 0 !important;
}
.advanced-hint { font-size: 0.85rem; opacity: 0.7; }

/* Handy: Personas zu zweit nebeneinander, flache Karten ohne Icon. */
@media (max-width: 640px) {
    .solo-row { display: grid !important; grid-template-columns: 1fr 1fr; }
    .solo-row > * { min-width: 0 !important; }
    .card-row { gap: 10px !important; }
    .solo-row .persona-card { padding: 8px !important; }
    .solo-row .persona-card .persona-card { padding: 0 !important; }
    .solo-row .persona-card img { height: 100px !important; }
    .solo-row .desc { font-size: 0.8rem; line-height: 1.3; }
    .solo-row .persona-card > .styler > button {
        padding: 8px 2px;
        font-size: 0.8rem;
        white-space: nowrap;
    }
    .compact-card > .styler > :first-child { display: none; }
    .advanced-accordion > .label-wrap { padding-left: 14px; }
}

/* ---- Chat ---- */
.chat-input-row { align-items: stretch; gap: 12px; }
.new-chat-btn button { margin-top: 12px; }
/* Chat-Header: Abstand zwischen Bild und Text, Text vertikal mittig.
   !important nötig, weil Gradios Row-Styles (gap:1px) sonst gewinnen. */
.focus-row { gap: 16px !important; }
.focus-row > div { justify-content: center; }
/* Vorlesen-Player (TTS): schmal, ohne Beschriftung */
.tts-audio { max-height: 80px; }
/* Quellen (#32): der injizierte Text kann lang sein — scrollen lassen, statt
   den Chat nach unten zu schieben. */
.wiki-sources .wiki-sources-body { max-height: 420px; overflow-y: auto; }
.wiki-sources blockquote {
    font-size: 0.9rem;
    white-space: pre-wrap;
    opacity: 0.85;
}
/* Statuszeile (#36): Kennzahlen, keine Ansage — klein und leise */
.chat-status {
    font-size: 0.8rem;
    opacity: 0.7;
    font-family: var(--font-mono, monospace);
}

/* ---- Frage an alle ---- */
.ask-all-strip { justify-content: center; align-items: center; gap: 12px; }
.ask-all-strip img { max-width: 250px; max-height: 160px; object-fit: contain; }
.ask-all-strip .card-icon svg { height: 72px; width: 72px; }
/* Ergebnisse: Abschnitt pro Persona, dezent gerahmt */
.ask-all-results {
    border: 1px solid var(--border-color-primary, #e3e7ed);
    border-radius: 10px;
    padding: 4px 16px 12px;
    background: var(--background-fill-primary, #fff);
}
.ask-all-results h3 { margin: 14px 0 6px; }

/* ---- Theme-Umschalter (#36/#69) ---- */
/* Dezent oben rechts, stört den Kopf nicht. Ein Knopf statt zweier Links — er
   zeigt an, wohin es geht, statt beide Zustände gleichzeitig anzubieten. */
.theme-switch { justify-content: flex-end; }
.theme-switch button {
    flex: 0 0 auto;
    width: auto;
    min-width: 0;
    font-size: 0.85rem;
    padding: 4px 12px;
    opacity: 0.75;
}
.theme-switch button:hover { opacity: 1; }
"""
