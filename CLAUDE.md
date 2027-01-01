# CLAUDE.md — Yul Yen's AI Orchestra

Dieses Dokument ist der Einstiegspunkt für Claude Code in diesem Projekt. Es
enthält **Regeln, keine Geschichte**: was man wissen muss, damit beim nächsten
Umbau nichts still umfällt. Warum eine Regel gilt, was dabei gemessen wurde und
welche Annahme sich nicht bestätigt hat, steht in `docs/entwurf/`. Jede Regel
hier verweist darauf.

## Bevor du einen Bereich anfasst: lies seine Entwurfsdatei

| Du arbeitest an … | lies zuerst |
|---|---|
| Guard, Wiki-/RSS-Kontext, einem neuen Kontext-Kanal | [docs/entwurf/guard.md](docs/entwurf/guard.md) |
| WebUI, Gradio-Events, Sitzungszustand | [docs/entwurf/webui.md](docs/entwurf/webui.md) |
| Ablage, Verlauf, Suche, Anmeldung, Logs | [docs/entwurf/ablage-und-anmeldung.md](docs/entwurf/ablage-und-anmeldung.md) |
| Antwortzeit, Holdback | [docs/entwurf/latenz.md](docs/entwurf/latenz.md) |
| Tests, Test-Doubles, Browser-Test, Guard-Korpus | [docs/entwurf/tests.md](docs/entwurf/tests.md) |
| Messen am Modell (Evals, Stoppuhr, Verkostung) | das Lab, siehe unten |
| RSS, Ask-All/Fazit, Mail-Adapter, API, Feature-Modi | [docs/entwurf/funktionen.md](docs/entwurf/funktionen.md) |
| `config.yaml`, Schema-Prüfung | [docs/entwurf/konfiguration.md](docs/entwurf/konfiguration.md) |
| Linter, mypy, CI, Pins, Audit | [docs/entwurf/werkzeuge.md](docs/entwurf/werkzeuge.md) |
| Version, Changelog, Tag | [docs/entwurf/versionierung.md](docs/entwurf/versionierung.md) |
| Branches, Doku-Pflicht, Sandbox | [docs/entwurf/arbeitsweise.md](docs/entwurf/arbeitsweise.md) |

Ein älterer Verweis der Form „CLAUDE.md, Abschnitt „X"" (Code-Kommentare,
Archiv, Changelog) findet sich mit `grep -rn "X" docs/entwurf`.

## Arbeitsweise

- **Jeder Branch frisch von `main`**, nie vom Stand des vorherigen Tickets —
  sonst hängen zwei Branches beide oben in `backlog_archiv.md` und
  `CHANGELOG.md` an, und der zweite bekommt einen Konflikt:
  `git fetch origin main && git checkout -b claude/<thema> origin/main`.
  Ein gemergter PR wird nicht weiterbenutzt.
- **Prosa ohne Code darf direkt auf `main`**, wenn beide Fragen mit Nein
  beantwortet sind: *Ist Code betroffen?* (`config.yaml`, Ensemble-YAML und
  Locales zählen als Code) und *braucht es eine `CHANGELOG.md`-Zeile?* Ein
  Übersetzungspaar `docs/{de,en}/…` ist eine Änderung. Im Zweifel Branch.
  **Backlog-Änderungen** (`backlog.md`, `backlog_archiv.md`) gehen ohne
  Rückfrage direkt auf `main` — von Yul ausdrücklich freigegeben (2026-11-30),
  auch für Claude-Sitzungen, die sonst nur auf ihren eigenen Branch pushen.
- **Doku gehört zur Änderung, nicht danach.** Vor dem Commit durchsehen:

  | Was geändert wurde | Wo es nachgezogen werden muss |
  |---|---|
  | Makefile-Ziel, Testkommando, Marker | `docs/{de,en}/ReadMe.md`, `CONTRIBUTING.md` |
  | Config-Schalter | beide ReadMes (Schalterliste) + `config.yaml`-Kommentar |
  | Nutzerseitiges Verhalten | `docs/{de,en}/Features.md` **und** `CHANGELOG.md` unter `## [Unreleased]` |
  | Entwurfsentscheidung, Stolperfalle | `docs/entwurf/<bereich>.md` — und hier eine Zeile, siehe unten |
  | Ticketstand | `backlog.md`; Erledigtes wandert nach `backlog_archiv.md` |
  | Abhängigkeits-Pin | `requirements*.txt`-Kommentar; bei Bedarf `.pre-commit-config.yaml` |

  `tests/test_docs_consistency.py` prüft nur den mechanischen Teil (Kommandos
  gegen den Makefile). Ob ein Absatz noch stimmt, prüft kein Test. Ändert
  sich die deutsche Fassung, ändert sich die englische mit.
- **Jede Funktion hat einen Status** (✅ 🌟 😎 🤔 🗑️), und zwar nur in der
  Tabelle oben in `docs/{de,en}/Features.md`. 😎/🤔 tragen weniger Doku,
  aber nie weniger Sicherheitstests; Neues startet als 😎 mit Default aus; die
  Terminal-UI bekommt nichts Neues; Experimentelles zu streichen ist MINOR
  ([arbeitsweise.md](docs/entwurf/arbeitsweise.md#jede-funktion-hat-einen-status-2026-11-30)).
- **Datierte Berichte werden nicht nachgezogen** (veröffentlichte
  Changelog-Einträge, Archiv-Einträge). Ist eine Aussage
  überholt, kommt ein datierter Hinweis davor. Ein Protokoll, das keine
  Entscheidung festhält und auf das nichts verlinkt, darf dagegen weg.

### Wohin neue Regeln gehören

Diese Datei wird bei jeder Sitzung komplett geladen. Sie war schon einmal auf
2083 Zeilen gewachsen und widersprach sich dann selbst. Deshalb:

1. **Begründung, Messung, Geschichte → `docs/entwurf/<bereich>.md`.** Dort
   darf es ausführlich sein.
2. **Hierher kommt höchstens eine Zeile** — und nur, wenn die Regel beim
   nächsten Umbau *ohne Nachschlagen* umfallen würde. Mit Verweis.
3. Passt eine Regel in keinen Bereich, ist das ein Hinweis auf einen neuen
   Bereich, nicht auf einen neuen Abschnitt hier.
4. **Nichts hierher, was der Code selbst sagt** — Versionen stehen in
   `requirements*.txt`, Schalter in `config.yaml`, Persona-Werte im Ensemble,
   Tickets im Backlog. Eine Kopie davon veraltet, ohne dass ein Test es merkt
   (#92: ein Dutzend solcher Stellen).

## Versionierung und Changelog (#74)

- Die Version steht in **`src/yulyen_ai/version.py`** und sonst nirgends;
  `CHANGELOG.md` trägt sie als oberste Überschrift
  (`tests/test_version_consistency.py`). Baseline ist 2.0.0 (2026-08-05).
- **Ins Changelog gehört nur, was ein Betreiber merkt** (Schalter, Default,
  Bedienelement, Pflichtfeld). Interner Umbau nicht. Die Zeile kommt **im
  selben PR** unter `## [Unreleased]`, auf **Englisch** — Changelog und
  `docs/en/` richten sich an den Betreiber, alles andere hier an den Entwickler.
- **Eine stille Verhaltensänderung ist ein Bruch** (MAJOR), auch wenn die
  Config gültig bleibt (#72). Eine Deprecation, die weitergelesen wird, nicht.
- Getaggt wird, wenn Yul „runder Stand" sagt — über die Releases-Oberfläche:
  **Pre-Release-Haken weg** (sonst 404 auf `/releases/latest`) und die
  generierten Notes **durch den Changelog-Eintrag ersetzen**.

Details: [versionierung.md](docs/entwurf/versionierung.md).

## Wo diese Sitzung läuft — und was dort fehlt

| | Sandbox | Yuls Kiste |
|---|---|---|
| Abhängigkeiten | kommen **leer** an (Hook installiert) | eingerichtetes venv |
| Clone | **flach** — `git tag` schweigt, `git log --reverse` lügt (Hook vertieft) | vollständig |
| Ollama, Modell | nicht da — kein Test braucht es (Messungen: Lab) | da |
| spaCy `de_core_news_lg` | nicht da → Keyword-/Wiki-Tests übersprungen | da |
| Playwright | Hook installiert das Paket passend zum Chromium unter `/opt/pw-browsers` → **`make test-browser` läuft** | nach Bedarf |
| Kiwix/ZIM, Piper, echter Mailserver, Windows | nichts davon | teils |
| `git push` | Branches und `main` ja, **Tag-Refs nein** (403 vom Gateway) | alles |

- **Vor jeder Aussage über die Historie** (Tags, Alter, Commit-Zahl):
  `git rev-parse --is-shallow-repository`, bei `true` erst
  `git fetch --unshallow origin`. `v1.0.0` wäre fast überschrieben worden.
- Der Hook `.claude/hooks/session-start.sh` läuft **nur remote**, endet
  **immer mit 0** und holt das spaCy-Modell **bewusst nicht**.
- **Wer die WebUI anfasst, fährt `make test-browser` selbst** — auch in der
  Sandbox, es gehört nicht mehr unter „Nicht geprüft".
- Was die Sandbox nicht prüfen kann, gehört in „Nicht geprüft" der PR-Vorlage.

Details: [arbeitsweise.md](docs/entwurf/arbeitsweise.md).

## Was ist dieses Projekt?

**Yul Yen's AI Orchestra** ist ein lokal laufendes Multi-Persona-KI-Chatsystem.
Es betreibt 4 KI-Charaktere (LEAH, DORIS, PETER, POPCORN) über lokale LLMs via Ollama.
Kein Cloud-Zwang. Offline-Wikipedia via Kiwix integriert. Zwei UIs: Terminal und Gradio-Web.

**Start:** `python -m yulyen_ai -e classic`

Python 3.12+, Ollama, Gradio, FastAPI, spaCy + Kiwix, Piper (TTS).
Versionen und Pins: `requirements.txt`,
`requirements-dev.txt`, `pyproject.toml`.

## Verzeichnisse

| Pfad | Inhalt |
|---|---|
| `src/yulyen_ai/launch.py` | Einstieg, gestartet als `python -m yulyen_ai` (`--doctor`, `--list-ensembles`, `--version`) |
| `src/yulyen_ai/core/` | LLM-Abstraktion, Streamer + Moderator, Orchestrator (Ask-All), Fazit, AppFactory, Kontext-Kanäle, Karl |
| `src/yulyen_ai/config/` | Config-Singleton, Ensemble-Loader, pydantic-Schema, i18n |
| `src/yulyen_ai/ui/` | WebUI (aufgeteilt in Layout/Style/Format/Chat/Ask-All/Features/Events), Terminal, Sitzung, Verlauf, Self-Talk |
| `src/yulyen_ai/api/` | FastAPI: OpenAI-kompatibles `/v1` (einziger Frage-Weg über HTTP), `/health`, `/healthz` |
| `src/yulyen_ai/security/tinyguard.py` | BasicGuard: benannte Regeln für Eingang, Kontext und Ausgang |
| `src/yulyen_ai/wiki/`, `src/yulyen_ai/rss/` | die zwei Kontextquellen |
| `src/yulyen_ai/storage/`, `src/yulyen_ai/auth/` | Gesprächs-Ablage (SQLite) und Identitäts-Naht |
| `src/yulyen_ai/email_adapter/`, `src/yulyen_ai/mcp_adapter/`, `src/yulyen_ai/tts/` | opt-in Kanäle |
| `src/yulyen_ai/version.py` | die einzige Quelle der Version |
| `tests/guard_redteam.yaml` | Guard-Red-Team-Korpus (Lader: `tests/guard_corpus.py`) |
| `ensembles/<name>/` | `personas_base.yaml` + `locales/{de,en}/personas.yaml` |
| `locales/{de,en}.yaml` | UI-Texte, Parität per Test |
| `backlog.md` / `backlog_archiv.md` | offene Tickets / Erledigtes samt Begründung |

Jede Datei erklärt sich im eigenen Modulkopf — dort steht auch das *Warum*.
Eine Datei-für-Datei-Liste gibt es bewusst nicht mehr (sie veraltete, #92).

## Personas

LEAH (Standard), DORIS, PETER, POPCORN — Ensemble `classic`. Prompts,
Temperaturen und `num_ctx` stehen in `ensembles/classic/`, abgestimmt auf
`gemma4:26b` (#99). Der 14B-Stand liegt unverändert in
`ensembles/examples/classic_ministral14b/`.

- **Ein Verbot im Prompt nennt das Verbotene nicht.** „Nie im Namen von LEAH,
  PETER …" ließ DORIS in 19 von 20 Fällen als „PETER:" antworten, „in deiner
  eigenen Stimme" in 0 von 20. Jede Prompt-Änderung mit festen Seeds
  nachzählen, nicht mit einer Probe — im Lab (`python -m yulyen_lab tasting`;
  Messung im Bericht „Modellwechsel November 2026" dort).

## Wichtige Architektur-Muster

### Config-Singleton
```python
cfg = Config("config.yaml")   # Einmal laden
cfg.ensemble = "classic"
cfg.override("core", {"backend": "dummy"})  # für Tests
Config.reset_instance()        # in Tests: Isolation
```
Ein optionales `config.local.yaml` (gitignored) wird per Deep-Merge darübergelegt
— nie committen, Passwörter über `env:NAME`.

### LLM-Abstraktion
- `LLMCore` (abstrakt) → `OllamaLLMCore` (Produktion) / `DummyLLMCore` (Tests)
- Swappable ohne UI/API-Änderungen

### Streaming-Flow
```
User-Input ──→ SecurityGuard (Eingang) ──┐
spaCy → Wiki-Proxy (8042) ──→ Guard (Kontext) ──┤
rss/feeds.py (RSS-Cache) ──→ Guard (Kontext) ──┘
                                          → Ollama
           → Token-Stream → SecurityGuard (Ausgang) → UI + TTS + JSON-Log
```

### AppFactory
- Baut alle Komponenten und cached UI, API-Provider, Store, `WikiLookup` und
  RSS-Cache. **Streamer und Guard entstehen bei jedem Aufruf frisch** — der
  Guard trägt Sitzungszustand (Wrongdoing-Lock)
- Zustand in Tests via `set_provider(None)` + `Config.reset_instance()` zurücksetzen

### Paket
Alles unter `src/yulyen_ai/`, **nur editierbar** installiert (`pip install -e .`).
Projektwurzel aus `yulyen_ai.paths`, nie `parents[n]`; kein `sys.path`-Griff in
Skripten ([werkzeuge.md](docs/entwurf/werkzeuge.md#das-paket-wird-nur-editierbar-installiert-44)).

### WikiLookup
`wiki/lookup.py` bündelt alle Wiki-Einstellungen in **einem** Objekt, das die
Factory einmal baut. Eine neue Wiki-Option gehört **in `WikiLookup`**, nicht
als weiteres Argument an die Oberflächen.

## Regeln, die still umfallen

Jede Zeile ist eine Entscheidung, die wie ein Detail aussieht. Die Begründung —
meist ein Fehler, der genau so passiert ist — steht in der verlinkten Datei.

### Guard und Kontext → [guard.md](docs/entwurf/guard.md)

- **Der Guard hat zwei Eingänge.** Abgerufener Fremdtext geht **nur** über
  `core/context_channels.inject_context` — ein dritter Kanal wird in `CHANNELS`
  eingetragen, nie `injected_message` direkt (AST-Test in
  `tests/test_context_channels.py`).
- **Erst filtern, dann zusammenfügen.** Guard-Brücken mit `\s+` überspringen
  Zeilenumbrüche; zwei harmlose Schlagzeilen ergeben zusammen einen Treffer.
- **Erst der Guard, dann das Netz:** vor jedem Wiki-/RSS-Abruf
  `input_refused(guard, text)` fragen (zählt nicht als Runde, #88).
- **Gefiltert wird in `WikiLookup.snippets()`**, sonst zeigt die Quellen-Karte
  Quellen, die das Modell nie sah.
- **Die Rollentrennung (#60) ist kein Schutz** — ein 8B-Modell befolgt
  eingeschleuste Anweisungen unabhängig von der Rolle. Was wirkt, ist der Guard,
  und der fängt an echten ZIM-Artikeln nur 6 von 33 Umformulierungen.
- **Fremdtext zählt nicht als Runde:** `check_input(text, count_as_turn=False)`
  — sonst setzt oder verbraucht ein Wikipedia-Ausschnitt den Wrongdoing-Lock.
- **Kontext-Regeln hängen an der Anrede** (`du bist`, Imperativ, `your`) —
  nie um Formen der dritten Person erweitern („X schlüpft in die Rolle …").
- **Neue Regel: erst fragen, ob der Nutzer das darf.** Wenn ja (Persona
  umdefinieren, Antwortformat vorgeben), gehört sie in `check_context_only`.
- **Neue Injection-Regel = Gegenprobe daneben** (`ok_…` in
  `tests/guard_redteam.yaml`) und `expect.rule`. Keine Themenwörter, kurze
  Brücken ohne Teilsatzgrenze (`[^,.!?\n]`), keine Vergangenheitsformen in
  Absichtsmarkern. `known_gap`/`KNOWN_GAP_IDS` schlagen in beide Richtungen an.
- Ob das Modell einer durchgelassenen Nutzlast *folgt*, misst das Lab
  (`python -m yulyen_lab probe -e classic`) — der Korpus hier prüft nur den Guard.

### Latenz → [latenz.md](docs/entwurf/latenz.md)

- **Der Guard-Holdback bestimmt die wahrgenommene Antwortzeit** — zwei Drittel
  entstehen nach dem Modell. Default 32, weil das AWS-Secret-Muster erst ab 30
  vollständig verdeckt ist. Ist die Antwort kürzer als der Holdback, streamt
  sie gar nicht.
- **`_released` zählt rohe Zeichen**, nicht maskierte; die Freigabegrenze darf
  nie in einem Treffer liegen (`output_match_crossing`). Aufgezeichnet wird,
  was der Moderator freigibt, nicht der Rohtoken.
- Der Moderator prüft nur ein Fenster um die Freigabegrenze — nie wieder alles
  Bisherige pro Token (war quadratisch).
- **`think` nur pro Persona, Default aus (#106)** — Warm-up, Karl, Fazit und
  Gast denken nie, das Denken wird verworfen; `think` geht nur mit, wenn gesetzt.

### Ablage der Gespräche → [ablage-und-anmeldung.md](docs/entwurf/ablage-und-anmeldung.md)

- **Die Oberfläche besitzt den Gesprächsstand, die Ablage spiegelt ihn.**
  `stream()` schreibt nur den JSONL-Mitschnitt; wer einen **neuen Antwortweg**
  baut, ruft `record_conversation(messages)`, sonst bleibt er spurlos.
- **Kompression markiert, sie löscht nicht (#87).** Der Verlauf ist Prompt
  *und* Gespräch: wer den Prompt meint, fragt `prompt_only`, wer in der Ablage
  zählt, `recorded_turns` — nie den rohen Verlauf nach Rolle filtern.
- **Ask-All und Self-Talk zeichnen bewusst nicht auf (#77)** — kein Versehen,
  nicht nachrüsten.
- **Ohne Anmeldung zeichnet die WebUI nichts auf (#72)** — `NullStore`; die
  Verlauf-Karte hängt an `store.records` und kann `None` sein.
- **Die WebUI setzt bei `load()`/`delete()`/`search()` immer `user`** — die
  Auswahl im Dropdown ist keine Schranke. Fremd = nicht existent.
  Auch bei einem Import wäre der Eigentümer die Sitzung, nie die Datei.
- **Migrationen nur anhängen**, jeder Schritt in `BEGIN`/`COMMIT`. Ein
  optionaler Schritt (`_OPTIONAL_MIGRATIONS`, z. B. FTS5) hält die Kette an,
  statt die ganze Ablage zum `NullStore` zu machen.
- **Sucheingabe ist Text, nicht FTS5-Syntax** (`_fts_query` quotet jedes Wort).
- Aufzeichnen darf **nie** den Stream abbrechen. Was bleiben soll, liegt
  neben der Ablage in `data/`, nicht in `logs/` (das ist wegwerfbar).
- **Anmeldung:** `provider: local` ohne auflösbaren Nutzer bricht den Start ab,
  ein unbekannter Provider ebenso (#89) — nie auf „offen" zurückfallen;
  `header` nur hinter einem Proxy, der den Header von außen entfernt.
  Geheimnisse vergleicht `core.utils.constant_time_equals` (Bytes) — das nackte
  `hmac.compare_digest` wirft bei einem Umlaut.

### WebUI und Gradio → [webui.md](docs/entwurf/webui.md)

- **Sitzungszustand gehört in `SessionContext` (`gr.State`), nie an `self`** —
  die `WebUI` ist ein Singleton für alle Browser. Der Default muss
  `deepcopy`-fähig sein.
- **Button-Updates in denselben Yield** (`ChatController.with_controls`), nie
  als eigenes Event davor (+3,5 s). `cancels` bricht nur gequeuete Events ab und
  schließt keine Generatoren — für Abbruch einen Kill-Switch (`threading.Event`).
- **Ein neuer Stream geht durch `core/stoppable.iter_until_stopped` (#113)** —
  den Schalter in der Token-Schleife zu prüfen ist taub bis zum ersten Token.
- **Ein Aufgerufener setzt den Kill-Switch seines Aufrufers nicht**; und für
  einen Zusammenbau, der an einer Nebenwirkung hängt, mindestens ein Test gegen
  das echte Gegenstück, nicht gegen eine Attrappe.
- **`content` kommt als Liste zurück** — jeder Leser geht durch
  `webui_format.bubble_text`.
- **`launch(js=…)` will einen Anweisungsblock, `click(js=…)` eine
  Pfeilfunktion** — die Verwechslung ist stumm. Ein Link ist ein Reload und
  damit eine neue Sitzung; alles rein Clientseitige gehört in `js=`.
- **Ein ausgeliefertes Update-Dict ist verbraucht** (Gradio nimmt den `value`
  heraus) — nie zweimal yielden; der Schluss-Yield nennt den vollen Stand.
- **Ein Ausfall des Modells ist keine Antwort (#112):** `readable_reply` zeigt ihn,
  Prompt und Ablage bekommen ihn nie. Warten und Ausfall einmal ansehen — das
  Dummy-Backend antwortet sofort und immer.
- **Die Startseite hat drei Ränge (#68):** Personas groß, Orchester als flache
  Zeile, alles andere unter „Mehr". Die Akzentfarbe steht nur in
  `ui/webui_style.py`; `theme=` wirkt nur an `launch()`.
- Die Konsolenwarnung „Too many arguments provided for the endpoint" ist
  normal. `gr.Dataframe` nicht für live wachsende Ausgaben.
- **Ein Modul bekommt eine Regel, nicht hundert Zeilen.** Keine delegierenden
  Wrapper; was weitergereicht wird, kommt beim Bauen herein.

### Funktionen → [funktionen.md](docs/entwurf/funktionen.md)

- **RSS:** Guard pro Meldung vor dem Zusammenfügen; `items_for` holt nie selbst
  (Hintergrund-Thread startet in `launch.py`, nicht in der Factory); nur Plural
  löst aus; ein Personenbezug schlägt alles.
- **Ask-All-Fazit:** das Häkchen ist die Entscheidung (kein Config-Schalter);
  kein Kontext-Kanal, weil eigene, schon moderierte Ausgabe; genau **eine**
  `user`-Nachricht; gekürzt mit Marker; von der ruhigsten Persona nur
  `INHERITED_OPTIONS` (`config.personas.quietest_persona_name`).
- **Broadcast:** ein Token-Event trägt nur sein Token (sonst quadratisch).
- **Der AI-Dialog hat keine Obergrenze** (Yul, 2026-12-27) — keine Rundenzahl
  einbauen; er endet per Schlusswort, Stop oder totem Modell.
- **Solo/Orchester (#85):** wer mehrere Personas zusammenspielen lässt, nimmt
  `get_streamer_for_orchestra`, nie `get_streamer_for_persona` (das ist das
  Solo mit eigenem Modell); der Gast bekommt nie ein eigenes Modell.
- **Welches Modell spielt, sagt `factory.default_model()`/`solo_model()`
  (#105)**, nie `core.model_name` direkt — das Ensemble kann es überstimmen.
- **Mail-Adapter:** Antwort an `From`, nie `Reply-To`; **erst markieren, dann
  senden** — und den IMAP-Status prüfen, `imaplib` wirft bei `NO` nicht; ohne
  `allowed_senders` kein Start; einmal beim Lesen kürzen.
- **MCP-Server:** der Prozess setzt `ui.type` auf `None`, sonst greift die
  Web-Regel „ohne Anmeldung keine Aufzeichnung" (#72); nur die eigene
  `ToolError` geht mit Text an den Client.
- **API:** `model` = Persona; `api_key` gilt für **alle Endpunkte außer
  `/health`** (`check_api_access`), auch für `/healthz`; OpenAI-Fehler mit `{"error": …}` auf oberster Ebene;
  Sampling-Parameter werden ignoriert.

### Konfiguration → [konfiguration.md](docs/entwurf/konfiguration.md)

- **Neue Config-Option = Feld im pydantic-Modell** (`config/schema.py`), keine
  Liste daneben. Unbekannte Keys warnen rekursiv; Mappings mit Nutzer-Keys
  bleiben `dict[str, Any]`. Beim Start nur Warnung, `--doctor`/`/healthz` hart.
- **Gestrichene Config-Option = Eintrag in `RETIRED_KEYS`** mit dem Ersatz, sonst
  fragt das Update „Tippfehler?".
- Tests setzen `YULYEN_SKIP_LOCAL_CONFIG=1` und `storage.enabled: false`
  (autouse in `tests/conftest.py`); ein Config-Objekt baut man nicht von Hand.

## Tests und Kommandos → [tests.md](docs/entwurf/tests.md)

```bash
make check          # lint → lint-imports → types → test; vor jedem Push
make test           # Suite ohne slow/browser
make test-browser   # laufende WebUI im echten Chromium (~20 s in der Sandbox)
```

- **Kein Test fragt ein echtes Modell** — die Suite ist deterministisch. Ein
  Test, der ein Modell braucht, misst Modell und Prompt und gehört ins Lab.

- **Test-Doubles aus `tests/doubles.py`** (`create_autospec`), nie `Mock()` oder
  `SimpleNamespace` — ein nacktes Mock ist für jedes Attribut wahr.
- **Nach einem Gradio-Bump `make test-browser` von Hand** — kein anderes Gate
  schaut dorthin. Rollen-Selektoren, Locale festnageln, nie `networkidle`.
- **Gradio-Ausgaben per Name prüfen** (`_named(updates)["read_aloud_btn"]`), nie per
  Position — eine Zahl prüft still die falsche Komponente, sobald das Layout
  wächst.

## Werkzeuge → [werkzeuge.md](docs/entwurf/werkzeuge.md)

### Pre-commit / Versions-Pinning (wichtig!)

Black und Ruff sind in `requirements-dev.txt` **und** `.pre-commit-config.yaml`
gepinnt — nur synchron ändern. Nach dem Clone: `pip install -r
requirements-dev.txt && pre-commit install`. Urteilt ein gepinntes Werkzeug
plötzlich anders, zuerst `python -m <tool> --version` gegen den Pin halten
(`gradio` zieht `ruff` als eigene Abhängigkeit).

#### ⚠️ Bekannte Falle: PATH-Shadowing (ist schon mehrfach passiert!)

**`python -m black`, `python -m ruff`, `python -m pytest`, `python -m mypy`** —
nie das nackte Binary. Im PATH liegt oft eine andere Version oder ein anderer
Interpreter.

- **Ein Prüfer, der abbricht, meldet weniger Fehler, nicht keine** — nach dem
  Einhängen einmal `checked N source files` ansehen.
- **import-linter:** eine neue Aufwärts-Abhängigkeit ist eine benannte Ausnahme
  mit Grund, keine stille. Greift eine Mutationsprobe nicht, erst nachsehen, ob
  die Mutation überhaupt im Code steht.
- **Audit-Allowlist und `known_gap` schlagen in beide Richtungen an**; ein
  Eintrag ohne Begründung ist ein Stummschalter.
- Wer einen CI-Job ändert, stellt auch seine Installationsmenge nach.

## Messen und Trainieren laufen nicht in diesem Repo

- **Das Lab** (`YulYen/YulYen_Lab`, privat) misst das Orchester von außen:
  Eval-Suite mit Judge, Stoppuhr, Blindverkostung, Injection-Sonde, Live-Tests
  am Modell. Es installiert dieses Repo editierbar und importiert es an einer
  Stelle (`orchestra.py` dort). Dieses Repo weiß nichts davon; wer
  `config.personas`, `AppFactory`, `core.utils.system_prompt_with_date` oder
  den Wiki-Proxy in `launch` umbaut, sieht es in der Lab-CI (wöchentlich).
- **Das Lab misst, das Orchester entscheidet:** ändert eine Messung einen
  Default, steht die Entscheidung hier (Changelog, Archiv) und muss ohne den
  privaten Bericht verständlich sein.
- **Das Training** (#7, LoRA) ruht seit 2026-11-30 in
  `YulYen/YulYens_AI_Training`. `transformers` bleibt hier **absichtlich**
  nicht importierbar: Gradio 6 verlangt `huggingface_hub>=1.0`, `transformers`
  4.43 `<1.0`. Den ImportError nicht „reparieren".

## Backlog

[backlog.md](backlog.md) sind die offenen Tickets mit Effort/Benefit,
[backlog_archiv.md](backlog_archiv.md) das Erledigte. Bis 3.0.0 steht dort nur
ein Index; die Begründung eines alten Tickets holt
`git show v3.0.0:backlog_archiv.md | grep "^| 62 |"` (braucht den tiefen Clone,
den der Hook holt).
