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
        link_text_color="*primary_700",
        link_text_color_dark="*primary_400",
        button_primary_background_fill="*primary_700",
        button_primary_background_fill_hover="*primary_800",
        button_primary_background_fill_dark="*primary_700",
        button_primary_background_fill_hover_dark="*primary_600",
    )


PAGE_CSS = """
/* Der Block, der dieses CSS trägt, ist sonst eine leere Zeile über der Seite. */
.page-css { display: none !important; }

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
    cursor: pointer !important; /* sonst ein Fadenkreuz, wie zum Zeichnen */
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

/* Tablet und Handy: Personas zu zweit nebeneinander, sonst steht die vierte
   allein; die flachen Karten untereinander. */
@media (max-width: 900px) {
    .solo-row { display: grid !important; grid-template-columns: 1fr 1fr; }
    .solo-row > * { min-width: 0 !important; }
    .card-row:not(.solo-row) { flex-direction: column; }
}
/* Handy: alles enger, flache Karten ohne Icon. */
@media (max-width: 640px) {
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

/* ---- Kopfzeile: Rückweg links, Theme-Umschalter rechts (#36/#69) ---- */
.top-bar { align-items: center; justify-content: flex-end; }
.top-bar button { flex: 0 0 auto; width: auto; min-width: 0; padding: 4px 12px; }
/* Ein Knopf statt zweier Links — er zeigt an, wohin es geht, statt beide
   Zustände gleichzeitig anzubieten. */
#theme-toggle { font-size: 0.85rem; opacity: 0.75; }
#theme-toggle:hover { opacity: 1; }
.top-bar .back-btn {
    margin-right: auto;
    padding-left: 0;
    background: transparent;
    border: none;
    box-shadow: none;
    font-size: 0.95rem;
    font-weight: 600;
    color: var(--link-text-color);
}
.top-bar .back-btn:hover { text-decoration: underline; }

/* ---- Unterseiten ---- */
/* Meldungen (Formularfehler, Rückfrage, Hinweis) heben sich vom Text ab. */
.notice.block, .confirm-row {
    padding: 10px 14px !important;
    border-left: 3px solid var(--color-accent) !important;
    border-radius: 6px;
    background: var(--background-fill-secondary) !important;
}
.confirm-row { align-items: center !important; }
.confirm-row > button.sm { flex: 0 0 auto; width: auto; min-width: 0; padding: 6px 14px; }
/* Umrandet statt gefüllt: Löschen ist möglich, aber nicht der Vorschlag. */
button.danger-btn {
    background: transparent !important;
    border: 1px solid var(--error-icon-color) !important;
    color: var(--error-icon-color) !important;
}
button.danger-btn:hover:not(:disabled) {
    background: var(--background-fill-secondary) !important;
}
/* Langer Eintrag, schmales Feld: Platz für den Pfeil lassen. */
.secondary-wrap input[role="combobox"] {
    margin-right: 28px;
    text-overflow: ellipsis;
}

/* ---- Chat ---- */
/* Alles außer dem Chat braucht rund --chat-around; der Rest des Fensters gehört
   dem Gespräch. So steht die Eingabe ohne Scrollen da. */
.gradio-container {
    --chat-around: 350px;
    --chat-height: max(240px, calc(100dvh - var(--chat-around)));
    /* Statt Gradios `hidden`: das nähme der Eingabezeile unten ihr `sticky`. */
    overflow: clip !important;
}
.chat { border-radius: 14px !important; }
/* Gradios Papierkorb leert nur die *Anzeige*; das Modell behielte das alte
   Gespräch. Abschalten lässt er sich nicht, also weg damit — neu anfangen geht
   über „Zur Auswahl". In dieser Leiste sitzt sonst nichts. */
.chat .icon-button-wrapper.top-panel { display: none !important; }
.focus-row { align-items: center; gap: 14px !important; flex-wrap: nowrap !important; }
/* Rundes Porträt, im Gesprächskopf wie bei „Frage an alle". Gradio gibt dem
   Bild innen eine Mindestbreite, die es sonst aus der Mitte schiebt. */
.focus-row > .portrait, .ask-all-strip > .portrait {
    flex: 0 0 56px !important;
    width: 56px !important;
    min-width: 0 !important;
    height: 56px;
    border-radius: 50%;
    overflow: hidden;
}
.portrait * { min-width: 0 !important; }
/* Gradio steckt jedes Bild in einen Knopf. Diese hier tun nichts, also nimmt sie
   `visibility` aus Tab-Folge und Vorlesereihenfolge; zu sehen bleibt das Bild. */
.portrait button { visibility: hidden; }
.portrait img { visibility: visible; cursor: default !important; }
.portrait img {
    width: 56px !important;
    height: 56px !important;
    object-fit: cover !important;
}
.focus-row > .focus-text { flex: 1 1 0 !important; min-width: 0 !important; }
.focus-text .name { font-weight: 600; font-size: 1.1rem; }
.focus-text .model {
    margin-left: 6px;
    font-weight: 400;
    font-size: 0.8rem;
    font-family: var(--font-mono, monospace);
    opacity: 0.7;
}
.focus-text .desc { font-size: 0.9rem; opacity: 0.75; }
/* Knöpfe zur letzten Antwort: klein, links, dahinter die Kennzahlen (#36). */
.chat-tools { align-items: center !important; gap: 8px !important; }
.chat-tools > button.sm {
    flex: 0 0 auto;
    width: auto;
    min-width: 0;
    padding: 5px 12px;
    font-size: 0.85rem;
}
.chat-tools > .chat-status { flex: 1 1 0; min-width: 0; }
.chat-status p { font-size: 0.85rem; opacity: 0.75; }
/* Die Eingabe bleibt am unteren Rand, auch wenn Quellen oder der Player den
   Chat nach unten schieben. */
.chat-input-row { align-items: stretch; gap: 12px !important; }
.chat ~ .chat-input-row {
    position: sticky;
    bottom: 0;
    z-index: 5;
    padding-bottom: 8px;
    background: var(--body-background-fill) !important;
}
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

/* ---- Verlauf ---- */
.history-preview.block {
    /* So hoch, dass Knöpfe und Rückfrage auch auf dem Handy im Bild bleiben. */
    max-height: max(180px, calc(100dvh - 560px));
    overflow-y: auto !important;
    padding: 12px 18px !important;
    border: 1px solid var(--border-color-primary) !important;
    border-radius: 14px;
}
/* Der Titel ist die erste Frage, kein Seitentitel. */
.history-preview h1 { font-size: 1.1rem !important; }

/* ---- Frage an alle ---- */
.ask-all-strip { justify-content: flex-start; gap: 12px !important; }
.ask-all-verdict.block { border: none !important; padding: 0 !important; background: transparent; }
.form:has(> .ask-all-verdict) { border: none; background: transparent; box-shadow: none; }
/* Ergebnisse: Abschnitt pro Persona, dezent gerahmt */
.ask-all-results.block {
    border: 1px solid var(--border-color-primary) !important;
    border-radius: 14px;
    padding: 12px 18px !important;
}
.ask-all-results h3 { margin: 0 0 6px !important; }
.ask-all-results hr {
    margin: 14px 0 !important;
    border-color: var(--border-color-primary) !important;
}

@media (max-width: 640px) {
    .chat-input-row > button { min-width: 0 !important; flex: 0 0 auto !important; padding: 0 14px; }
    /* Die Kennzahlen passen hier nicht neben die Knöpfe: eigene Zeile, und
       der Chat gibt sie her. */
    .gradio-container { --chat-around: 382px; }
    .chat-tools > .chat-status { min-width: 160px !important; }
    .history-actions > button { min-width: 0 !important; padding: 10px 4px; white-space: nowrap; }
    .history-actions > button:first-child { flex: 1 1 100% !important; }
    /* Eine Zeile reicht: Name und Modell stehen schon darüber. */
    .focus-text .desc { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
}
"""
