"""Reine Formatierer der WebUI — Text rein, Markdown raus.

Sie hingen als Methoden an `WebUI` (2200 Zeilen, 71 Methoden), obwohl keine
davon den Zustand der Klasse braucht: sie nehmen Daten und den Text-Formatter
der Config. Hier sind sie einzeln testbar, und die God-Class wird kleiner,
ohne dass die Handler-Logik verschoben wird.

``t`` ist überall ``Config.t`` — der i18n-Formatter.
"""

from __future__ import annotations

from html import escape
from typing import TYPE_CHECKING, Any

from yulyen_ai.core.context_utils import approx_token_count
from yulyen_ai.core.context_utils import threshold as CONTEXT_FILL_WARN_RATIO
from yulyen_ai.core.streaming_provider import split_llm_error
from yulyen_ai.wiki.lookup import WikiSnippet, format_snippet_meta

if TYPE_CHECKING:
    from yulyen_ai.core.streaming_provider import StreamStats
    from yulyen_ai.storage import ConversationRef

# Ein Chatbot-Eintrag im `messages`-Format: {"role": …, "content": …}.
#
# Bis #61a waren das Paare `(User-Text, Bot-Text)`. Gradio 6 hat den Parameter
# `type` ersatzlos entfernt — das Paarformat existiert dort nicht mehr. Der
# Wechsel ist deshalb erzwungen, aber er ist auch der ehrlichere Entwurf: eine
# Anzeige-Zeile ist *eine* Nachricht, und das Paar konnte Zustände tragen, die
# es nie gab (beide Seiten gefüllt in einer Zeile, die live nie so entsteht).
ChatMessage = dict[str, str]
Message = dict[str, str]

# Übergangsname. Wer ihn noch importiert, bekommt jetzt das neue Format —
# das ist Absicht: eine stille Weiterverwendung der Paare wäre schlimmer.
ChatPair = ChatMessage


def bubble_text(message: Any) -> str:
    """Der Text einer Anzeige-Zeile — egal in welcher Form sie ankommt.

    **Was wir hineingeben, ist nicht, was zurückkommt.** Wir bauen
    ``{"role": …, "content": "Text"}``; Gradio 6 reicht die Zeile aber
    aufbereitet zurück::

        {"role": "assistant", "metadata": None,
         "content": [{"type": "text", "text": "ECHO: …"}]}

    ``content`` ist dort also eine **Liste von Teilen**, keine Zeichenkette.
    Wer sie mit ``str()`` nimmt, bekommt ``"[{'text': …}]"`` — und genau daran
    scheiterte der Abgleich mit dem LLM-Verlauf schon einmal stumm (#65): der
    Text fand sich dort nie wieder.

    Deshalb liest **jeder** Verbraucher den Text durch diese Funktion. Eine
    Liste ist ein Verlauf aus dem Frontend, ein String einer, den wir selbst
    gerade angehängt haben — beide Formen stehen im selben Verlauf
    nebeneinander.
    """
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            str(part.get("text") or "")
            for part in content
            if isinstance(part, dict) and part.get("text")
        )
    return "" if content is None else str(content)


def bot_bubble(text: str) -> ChatMessage:
    """Eine Bot-Bubble. Auch für Hinweise, die nie ins Kontextfenster gehen."""
    return {"role": "assistant", "content": text}


def waiting_bubble() -> ChatMessage:
    """Steht im Chat, bis das erste Wort kommt — sonst sieht er tot aus."""
    return bot_bubble("…")


def readable_reply(t: Any, reply: str) -> str:
    """Eine Antwort, wie sie im Browser steht: Ausfälle in der Sprache der UI.

    `stream()` liefert einen Ausfall als englischen Text für Log, API und Lab.
    Sagt er Genaueres (etwa, welcher Schalter falsch steht), bleibt das stehen.
    """
    answer, failure = split_llm_error(reply)
    if failure is None:
        return reply
    notice = f"⚠️ {failure or t('web_model_silent')}"
    return f"{answer}\n\n{notice}" if answer else notice


def user_bubble(text: str) -> ChatMessage:
    return {"role": "user", "content": text}


def messages_to_chat_history(messages: list[Message] | None) -> list[ChatMessage]:
    """LLM-Verlauf in die Anzeigeform bringen.

    Seit #61a ist das fast eine Identität — Anzeige und Verlauf haben dieselbe
    Form. Der Unterschied bleibt inhaltlich: die Anzeige trägt zusätzlich
    Hinweis-Bubbles, die nie in den LLM-Verlauf gehen, und der Verlauf kann
    injizierten Fremdkontext tragen, der nie angezeigt wird. Deshalb wird hier
    weiterhin gefiltert statt durchgereicht.
    """
    return [
        {"role": str(item.get("role")), "content": str(item.get("content") or "")}
        for item in messages or []
        if item.get("role") in ("user", "assistant")
    ]


def chat_header(name: str, description: str, model: str = "") -> str:
    """Der Kopf über einem Gespräch: Name, Modell, Beschreibung.

    Als HTML, damit das CSS jede Zeile einzeln fassen kann. Deshalb `escape`:
    der Name eines Gastes und der Auftrag eines Dialogs sind Nutzereingaben.
    """
    model_part = f" <span class='model'>{escape(model)}</span>" if model else ""
    # Eine Leerzeile beendete den HTML-Block, der Rest würde wieder Markdown.
    one_line = " ".join(description.split())
    return (
        f"<div class='name'>{escape(name)}{model_part}</div>"
        f"<div class='desc'>{escape(one_line)}</div>"
    )


def format_status_line(
    t: Any,
    persona_options: dict | None,
    history: list[Message] | None,
    stats: StreamStats | None,
) -> str:
    """Kontext-Füllstand und Tempo der letzten Antwort (#36).

    Beides misst das Projekt längst — der Füllstand steckt in
    ``context_near_limit``, die Zeiten schrieb ``stream()`` bisher nur ins
    Logfile. Sichtbar erklärt der Balken die Kompressions-Meldung, *bevor*
    sie kommt.

    Sichtbar sind die zwei Werte, auf die man schaut; die genauen Zahlen stehen
    im Tooltip. Ausgeschrieben brach die Zeile auf dem Handy dreimal um.
    """
    parts: list[str] = []
    details: list[str] = []
    limit = int((persona_options or {}).get("num_ctx") or 0)
    if limit > 0:
        used = approx_token_count(history or [])
        ratio = used / limit
        text = t("web_status_context", percent=f"{ratio * 100:.0f}")
        # Ab dieser Schwelle greift die Kompression — dann fett statt still.
        parts.append(f"<b>{text}</b>" if ratio >= CONTEXT_FILL_WARN_RATIO else text)
        details.append(
            t(
                "web_status_tokens",
                used=f"{used:,}".replace(",", "."),
                limit=f"{limit:,}".replace(",", "."),
            )
        )

    if stats is not None and stats.tokens:
        parts.append(
            t("web_status_speed", tokens_per_second=f"{stats.tokens_per_second:.1f}")
        )
        if stats.t_first_ms is not None:
            details.append(
                t("web_status_first_token", seconds=f"{stats.t_first_ms / 1000:.1f}")
            )
    if not parts:
        return ""
    title = escape(" · ".join(details), quote=True)
    return f"<span title='{title}'>{' · '.join(parts)}</span>"


def format_wiki_sources(snippets: list[WikiSnippet] | None, t: Any) -> str:
    """Markdown für das Quellen-Accordion (#32).

    Zeigt bewusst den *injizierten* Text und dessen Länge, nicht nur Titel
    und Link: nur so ist erkennbar, worauf eine Antwort beruht — und ob der
    Artikel an ``wiki.snippet_limit`` abgeschnitten wurde, das Modell den
    Rest also nie gesehen hat.
    """
    sections = []
    for idx, snip in enumerate(snippets or [], start=1):
        title = snip.topic or "?"
        heading = f"[{title}]({snip.link})" if snip.link else title
        meta = format_snippet_meta(snip, t)
        # Blockquote: hebt den fremden Text vom Rahmen ab und bleibt auch
        # bei 1200 Zeichen am Stück lesbar.
        quoted = "\n".join(
            f"> {line}" if line.strip() else ">" for line in snip.snippet.splitlines()
        )
        sections.append(f"### {idx}. {heading}\n*{meta}*\n\n{quoted}")
    return "\n\n---\n\n".join(sections)


def format_ask_all_results(
    replies: dict[str, str], verdict: str = "", verdict_heading: str = ""
) -> str:
    """One markdown section per persona, separated by horizontal rules.

    Das Fazit (#27) ist eine weitere Sektion in derselben Form und hängt hinten
    an — leer bleibt es weg, damit eine Runde ohne Fazit keine leere
    Überschrift trägt.
    """
    sections = [f"### {persona}\n\n{reply}" for persona, reply in replies.items()]
    if verdict:
        sections.append(f"### {verdict_heading}\n\n{verdict}")
    return "\n\n---\n\n".join(sections)


def history_label(ref: ConversationRef) -> str:
    """`2026-07-31 05:10 · PETER · Wie ist der Status …`"""
    stamp = ref.updated_at[:16].replace("T", " ")
    return f"{stamp} · {ref.persona} · {ref.title or '—'}"


def search_label(hit: Any) -> str:
    """`2026-07-31 05:10 · PETER · …Kiwix serviert »ZIM«…`

    Anders als `history_label` zeigt die Suche nicht den Titel, sondern die
    **Fundstelle** — der Titel ist die erste Frage des Gesprächs und sagt bei
    einem Treffer weiter hinten nichts darüber, warum es hier steht.
    """
    stamp = hit.updated_at[:16].replace("T", " ")
    snippet = " ".join((hit.snippet or "").split())
    return f"{stamp} · {hit.persona} · {snippet}"


def conversation_markdown(ref: ConversationRef, messages: list[Message], t: Any) -> str:
    """Ein Gespräch als Markdown — dieselbe Form für Vorschau und Export."""
    head = t(
        "history_export_head",
        persona=ref.persona,
        model=ref.model,
        created_at=ref.created_at[:16].replace("T", " "),
        user=ref.user,
    )
    lines = [f"# {ref.title or ref.persona}", "", f"*{head}*", ""]
    for message in messages:
        who = (
            ref.persona
            if message.get("role") == "assistant"
            else t("history_role_user")
        )
        lines.append(f"**{who}:** {message.get('content', '')}")
        lines.append("")
    return "\n".join(lines)
