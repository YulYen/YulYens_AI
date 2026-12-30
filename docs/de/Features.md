# Funktionalitäten

## Status der Funktionen

Nicht jede Funktion wird gleich gepflegt. Die Spalte sagt, worauf man sich
verlassen kann:

| Status | Bedeutung |
|---|---|
| ✅ Standard | gepflegt, dokumentiert, getestet; ein Bruch nur mit einem MAJOR-Release |
| 🌟 auf dem Weg zum Standard | wie 😎, aber mit offenem Ticket für das, was bis ✅ fehlt |
| 😎 experimentell | bleibt, aber ohne Garantie: knapper dokumentiert, darf sich in einem MINOR-Release ändern |
| 🤔 auf Bewährung | experimentell und Streichkandidat: frühestens im Release *nach* dem, das es ankündigt, kann es wegfallen — das Changelog sagt es vorher |

| Funktion | Status |
|---|---|
| Personas, Ensembles, Solo-Chat in der Web-UI | ✅ |
| Wikipedia-Integration (Kiwix) | ✅ |
| Sicherheitsmechanismen (Guard) | ✅ |
| Ask-All (Frage an alle) | ✅ |
| OpenAI-kompatible API (`/v1`), `/health`, `/healthz`, `--doctor` | ✅ |
| Gesprächs-Ablage (SQLite) | ✅ |
| Terminal-UI | 😎 — bekommt keine neuen Funktionen mehr |
| E-Mail-Adapter | 😎 |
| Anmeldung | 😎 |
| Nachrichten als Quelle (RSS) | 😎 |
| Gast-Persona | 😎 |
| AI-Dialog (Self-Talk) | 😎 |
| Kontext-Kompression „Karl“ | 😎 |
| Ask-All-Fazit 🎭 | 🤔 |
| Verlauf-Karte und Volltextsuche | 🤔 |
| Personas als MCP-Werkzeuge | 🤔 |
| Text-to-Speech (Piper) | 🤔 |

Was hier nicht steht, gehört zu einem ✅-Eintrag.

## Mehrere KI-Personas

Das System umfasst vier unterschiedliche KI-Personas mit eigenen Charakteren. Standardmäßig nutzen alle Personas das gleiche zugrundeliegende Sprachmodell (für das Gespräch zu zweit kann eine Persona ein eigenes bekommen, siehe „Solo und Orchester“) und unterscheiden sich durch spezielle System-Prompts, die ihren Sprachstil und Ton festlegen:

- **Leah** – empathisch und freundlich
- **Doris** – sarkastisch und schlagfertig humorvoll
- **Peter** – faktenorientiert, analytisch und sachlich
- **Popcorn** – verspielt und kindgerecht (Katzen-Persona)

Die Auswahl der Persona erfolgt entweder beim Start (Terminal-UI) oder über die Weboberfläche. Jede Persona reagiert im entsprechenden Stil auf Nutzeranfragen.

Diese vier gehören zum Ensemble `classic` — der Standardbesetzung. Welche Personas antworten, hängt am gewählten Ensemble (siehe „Persona-Ensembles“).

## Solo und Orchester

Die Startseite (Web-UI und Terminal) hat zwei Bereiche, und **jede Persona steht in beiden**:

- **🎻 Solo** — das Gespräch zu zweit. Man wählt eine Persona (oder legt unter „Mehr“ einen Gast an) und chattet mit ihr.
- **🎼 Orchester** — alle zusammen: AI-Dialog und Ask-All samt Fazit. In der Web-UI steht hier auch der Verlauf.

Standardmäßig spielen alle auf demselben Modell (`core.model_name`). Eine Persona kann aber **für das Solo ein eigenes Modell** bekommen — ein optionales `model:` in `personas_base.yaml`:

```yaml
  - name: PETER
    model: "qwen3:15b"
    llm_options:
      temperature: 0.1
```

Dann antwortet PETER **solo mit Qwen** und **im Orchester mit dem gemeinsamen Modell**. Das Orchester bleibt bewusst auf einem Modell: Vier Personas auf vier Modellen hieße Ladezeit zwischen jeder Antwort oder vier Modelle gleichzeitig im Grafikspeicher. Was gilt, sieht man an der Oberfläche: Die Solo-Karte nennt das eigene Modell (im Terminal steht es in Klammern hinter dem Namen), der Kopf über dem Gespräch nennt das Modell, das wirklich antwortet, und die Orchester-Überschrift nennt das gemeinsame, sobald mindestens eine Persona davon abweicht.

Zu wissen:

- **Ein Solo ist jeder Weg, der genau eine Persona fragt**: Chat in Web und Terminal, OpenAI-kompatibles `/v1` (`model` = Persona-Name) und der Mail-Adapter. Alle nehmen das eigene Modell.
- **Der Gast** spielt solo, aber immer auf dem gemeinsamen Modell.
- **Ladezeit:** Wechselt man zwischen einer Solo-Persona mit eigenem Modell und dem Orchester, muss Ollama unter Umständen erst das andere Modell laden — die erste Antwort dauert dann länger. Das ist kein Fehler.
- **Profi-Option** (Web-UI, unten unter „Mehr“): Der Modellwechsel dort ändert das gemeinsame Modell bis zum Neustart, auch gegenüber einem `default_model:` des Ensembles. Eigene Modelle einzelner Personas bleiben, wie sie sind.
- `llm_options` (Temperatur, `num_ctx` …) gelten für beide Modelle der Persona.
- `--doctor` und `/healthz` prüfen jedes eingetragene Modell (`solo_model[PETER]`) — vorher also `ollama pull qwen3:15b`.
- Ohne `model:` ändert sich nichts außer der Aufteilung der Startseite.

### Ein Modell fürs ganze Ensemble (`default_model`)

Ein Ensemble kann auch das **gemeinsame Modell** selbst festlegen, mit `default_model:` auf oberster Ebene von `personas_base.yaml`:

```yaml
default_model: "qwen3.8:27b"

personas:
  - name: ADA
    …
```

Dann spielt das ganze Ensemble auf diesem Modell, solo wie im Orchester (Ask-All, Fazit, AI-Dialog, Gast), ohne dass man `core.model_name` umstellt. Eine Persona mit eigenem `model:` spielt solo weiter auf ihrem.

**Was gilt, wenn mehreres gesetzt ist:**

1. Die **Profi-Option** der Web-UI, bis zum Neustart.
2. Sonst das **Ensemble**: `model:` der Persona fürs Solo, `default_model:` für alles andere.
3. Sonst **`core.model_name`**.

**Wer das Ensemble nicht bestimmen lassen will**, etwa mit wenig VRAM oder weil das Modell nicht gezogen ist, setzt in `config.local.yaml`:

```yaml
core:
  allow_ensemble_models: false
```

Dann spielt alles auf `core.model_name`, und `default_model:` und `model:` werden ignoriert. Der Default ist `true`. `--doctor` und `/healthz` prüfen immer das Modell, das tatsächlich spielt: mit `default_model:` also dieses, nicht `core.model_name`.

### Denken einschalten (`think`)

Reasoning-Modelle wie Qwen 3.x oder Gemma 4 können vor der Antwort nachdenken. Standardmäßig ist das bei allen Personas aus. Ein Ensemble kann es für eine Persona einschalten, mit `think: true` in `personas_base.yaml`:

```yaml
  - name: PETER
    model: "qwen3.8:27b"
    think: true
```

- **Gilt überall, wo PETER spricht:** solo, in Ask-All und im AI-Dialog, also auch auf dem gemeinsamen Modell. Das Ask-All-Fazit und der Gast denken nie.
- **Das Denken wird verworfen**, nicht angezeigt. Man sieht nur die Antwort.
- **Wartezeit:** Das erste Zeichen kommt erst nach dem Denken, bei einem dichten 27B-Modell mit Anteil im Arbeitsspeicher gern nach einer halben Minute und mehr. Die App bricht dabei nichts ab. Ein Reverse-Proxy (nginx: 60 s), ein MCP-Client oder ein eigener HTTP-Client kann es aber tun; dann dort den Lese-Timeout erhöhen.
- **Modell kann nicht denken:** Ollama weist die Anfrage ab. Im Chat steht dann, welche Persona und welches Modell betroffen sind und was zu tun ist. `--doctor`, `/healthz` und das Startlog warnen schon vorher (`think[PETER]`).
- Ohne `think:` ändert sich nichts.

## Persona-Ensembles

Ein Ensemble bündelt Personas mit ihren System-Prompts, LLM-Optionen (Temperatur, `repeat_penalty`, `num_ctx`) und Avataren. Welches beim Start geladen wird, bestimmt `--ensemble` / `-e`. Drei Ensembles liegen im Repo:

- **`classic`** — LEAH, DORIS, PETER, POPCORN (Standard, `python -m yulyen_ai -e classic`)
- **`examples/classic_ministral14b`** — dieselben vier, mit den Temperaturen und Prompts, die auf `ministral-3:14b` abgestimmt sind (Stand vor dem Wechsel auf `gemma4:26b`). Gedacht für Karten mit 12–16 GB VRAM: `core.model_name: "ministral-3:14b"` in `config.local.yaml` setzen, dann `python -m yulyen_ai -e examples/classic_ministral14b`
- **`examples/coding_team`** — ein kleines Software-Team: ADA (Architektur, Optionen mit einer Empfehlung), ZETA (Entwicklung, lauffähiger Code), ELI (Review, Befunde nach Schweregrad) und LYRA (Design, Sicht des Nutzers). Am meisten bringt es im Ask-All mit Fazit und im AI-Dialog zwischen ZETA und ELI. Das ganze Team spielt auf `qwen3.8:27b` (`default_model:`, vorher `ollama pull qwen3.8:27b`), solo wie in Ask-All, Fazit und AI-Dialog. Wer es auf `core.model_name` spielen will, setzt `core.allow_ensemble_models: false` in `config.local.yaml` oder wechselt das Modell über die Profi-Option. Das Modell ist dicht und rund 18 GB groß — auf einer 16-GB-Karte läuft ein Teil auf der CPU und die Antworten kommen spürbar langsamer. Start: `python -m yulyen_ai -e examples/coding_team`

![Coding-Team: Persona-Auswahl mit ADA, ZETA, ELI und LYRA](../screenshot_coding_team.png)

Welche Ensembles verfügbar sind, listet `python -m yulyen_ai --list-ensembles` — mit Personas, vorhandenen Sprachen und dem Namen, den `-e` erwartet. Der Ensemble-Name ist ein Pfad unterhalb von `ensembles/` und wird immer mit Schrägstrich geschrieben. Eigene Ensembles brauchen keinen Code, nur YAML und Bilder: siehe [Eigenes Ensemble hinzufügen](Ensemble_hinzufuegen.md).

## Benutzeroberflächen (UI)

Zwei verschiedene Benutzeroberflächen stehen zur Verfügung, auswählbar über die Konfiguration (`ui.type`):

- **Terminal-UI** – Konsolenbasierte Chat-Anwendung mit farbig hervorgehobenen Rollen (Nutzer/KI). Bei Start wird die gewünschte Persona per Menü ausgewählt. Nutzereingaben werden direkt in der Konsole eingegeben, und die KI-Antwort erscheint tokenweise gestreamt. Es gibt einfache Befehle wie `exit` zum Beenden und `clear` für einen neuen Chatverlauf.
- **Web-UI** – Webbasierte Oberfläche (Gradio), die im Browser verfügbar ist. Sie bietet eine grafische Persona-Auswahl (mit Avatar-Bildern) und ein Chat-Fenster für die Unterhaltung. Die KI-Antwort wird hier live im Verlauf angezeigt, während sie generiert wird. Standardmäßig horcht sie nur auf `127.0.0.1`, ist also nur vom eigenen Rechner aus erreichbar; für den Zugriff aus dem Netz muss `ui.web.host` bewusst umgestellt werden (und dann bitte mit Anmeldung, siehe unten).

Mit **Ask-All** (`ui.ask_all.enabled`, Standard: an) lässt sich eine Frage an alle Personas richten – im Terminal über die Ask-All-Option im Startmenü, in der Web-UI über die Ask-All-Kachel. Im Terminal antworten die Personas nacheinander; in der Web-UI laufen sie **parallel** und erscheinen **live tokenweise gestreamt** als Markdown-Abschnitt pro Persona. Ein echter Zeitgewinn setzt allerdings voraus, dass Ollama parallel bedient (`OLLAMA_NUM_PARALLEL` ≥ Zahl der Personas) — sonst reiht es die Anfragen doch wieder auf. Zurückschalten lässt sich das mit `ui.ask_all.parallel: false`:

![Ask-All: Alle vier Personas beantworten dieselbe Frage](../screenshot_ask_all.png)

**Fazit 🎭 — auf Wunsch, nicht automatisch.** Unter dem Eingabefeld sitzt ein
Häkchen „Fazit 🎭 dazu"; im Terminal fragt Ask-All nach der Frage einmal nach.
Ist es gesetzt, läuft nach der Runde ein weiterer Durchgang, der die Antworten
zusammenfasst, Übereinstimmungen und Unterschiede benennt und die stärkste
Antwort begründet — als eigener Abschnitt unter den Personas. Der Haken steht
im Namen: **das kostet einen kompletten zusätzlichen Modelllauf**, deshalb ist
es ausgeschaltet, bis man es anhakt. Sehr lange Antworten werden für das Fazit
gekürzt (sichtbar am Zusatz „[…gekürzt]" im Prompt), damit vier ausführliche
Personas nicht das Kontextfenster sprengen. Wer die Runde mit „Stop ⏹" anhält,
behält, was bis dahin da ist; das Fazit entfällt dann.

Zusätzlich kann `ui.type` auch auf `null` gesetzt werden, um ausschließlich die API zu betreiben; die Web-UI unterstützt außerdem einen optionalen Gradio-Share-Link (`ui.web.share: true`). Die Zugangsdaten dafür kommen aus dem Abschnitt `ui.web.auth` — der gilt **unabhängig davon, ob ein Share-Link aktiv ist** (siehe „Anmeldung"). Das frühere `ui.web.share_auth` gibt es seit 4.0 nicht mehr; steht es noch in der Config, bricht der Start ab.

### Stream-Steuerung: Stop und Nochmal

Während eine Antwort generiert wird, tritt in der Web-UI ein **„Stop ⏹"**-Button an
die Stelle des Senden-Buttons. Ein Klick beendet die Generierung sofort und **behält
die bereits geschriebene Teilantwort** im Verlauf, gekennzeichnet mit
`…[abgebrochen]` — meist bricht man ja gerade ab, weil der Anfang schon zeigt,
wohin es geht. Er greift überall auch dann sofort, wenn das erste Wort noch
aussteht, etwa weil das Modell noch lädt. Die Frage bleibt dann offen, und
„Nochmal" stellt sie erneut. Ollama rechnet am angehaltenen Lauf noch bis zu dessen
ersten Worten weiter; eine neue Frage kann so lange warten müssen.

Bis das erste Wort kommt, steht „…" im Chat. Antwortet das Modell gar nicht,
steht dort „⚠️ Das Modell antwortet nicht. Läuft Ollama?" — die Meldung gehört
nicht zum Gespräch und landet nicht im Verlauf.

**„Nochmal 🔄"** verwirft die letzte Antwort und lässt dieselbe Frage neu
beantworten. Der Kontext bleibt unverändert — die Abwechslung kommt allein aus der
Temperatur der Persona, POPCORN (0.7) variiert also deutlich stärker als PETER
(0.1). Wiki- und Briefing-Hinweise über der Antwort bleiben stehen. „Nochmal" und
„Vorlesen" erscheinen, sobald es eine Antwort gibt; „Nochmal" auch nach einem
Ausfall des Modells, dann stellt es die offene Frage erneut.

## AI-Dialog (Self-Talk)

Das Projekt unterstützt einen **AI-Dialog-Modus**, in dem zwei Personas automatisiert miteinander sprechen, um eine vorgegebene Aufgabe zu lösen:

- **Terminal-UI:** Über das Startmenü kann „Self Talk“ gewählt werden. Danach werden Persona A, Persona B und ein Start-Prompt abgefragt.
- **Web-UI:** Die Zeile „AI Dialog“ auf der Startseite startet denselben Ablauf direkt im Browser. Die Beiträge erscheinen Wort für Wort.
- **Ablauf:** Beide Personas antworten abwechselnd; die jeweils erzeugte Antwort wird als nächste Eingabe für die andere Persona verwendet.
- **Automatisches Ende:** Der Dialog endet, sobald eine Persona das definierte End-Token (`_endegelaende_`) ausgibt. Aus Nachsicht gegenüber kleinen Modellen zählt außerdem eine Antwort, die auf `_ende_` endet. In der Web-UI ist das End-Token nicht zu sehen.
- **Keine Obergrenze:** Der Dialog geht so lange, wie er braucht. Wird er länger als das Kontextfenster, vergessen die Personas die ältesten Beiträge, aber nie die Aufgabe. Antwortet das Modell nicht mehr, endet er mit einer Meldung.
- **Anhalten:** In der Web-UI beendet „Stop ⏹“ den Dialog sofort, und alles Gesagte bleibt stehen. „Neuer Dialog“ führt zurück zum Formular, mit den Angaben von eben. Wer die Seite schließt, beendet den Dialog ebenfalls. Im Terminal hält Strg+C an.

Damit eignet sich der Modus z. B. für Brainstorming zwischen zwei Charakteren oder das Durchspielen mehrerer Sichtweisen auf dieselbe Fragestellung.

## Text-to-Speech (TTS)

Eine integrierte **Text-to-Speech-Ausgabe mit Piper** steht in beiden Oberflächen zur Verfügung:

- Aktivierung über `tts.enabled: true`.
- **Terminal:** automatische WAV-Erzeugung pro Antwort über `tts.features.terminal_auto_create_wav: true`, inklusive Wiedergabe.
- **Web-UI:** der Knopf „Vorlesen 🔊" im Persona-Chat spielt die letzte Antwort mit der Stimme der Persona **im Browser** ab, nicht über einen System-Player. Er erscheint nur, wenn `pip install piper-tts` erfolgt ist und Stimmen im `voices/`-Ordner liegen; abschalten über `tts.features.web_read_aloud: false`.
- Sprachmodelle werden über `tts.voices` in der `config.yaml` konfiguriert (Default je Sprache plus optionale persona-spezifische Stimmen).
- **Plattformen:** Die automatische WAV-Erzeugung und -Wiedergabe in der Terminal-UI läuft auf allen drei Plattformen. Windows nutzt `winsound` aus der Standardbibliothek, Linux und macOS greifen auf die üblichen Kommandozeilen-Player zurück (`paplay`, `aplay` oder `ffplay` unter Linux, `afplay` unter macOS) — ohne zusätzliche Abhängigkeit. Findet sich kein Player, wird die Wiedergabe still übersprungen und die WAV-Datei liegt trotzdem in `out/`.

So kann die KI-Antwort nicht nur gelesen, sondern unmittelbar auch als Audio ausgegeben werden.

## Monitoring-Endpunkte

Neben der UI läuft ein FastAPI-Server. Fragen nimmt er über das OpenAI-kompatible `/v1` entgegen (nächster Abschnitt); das frühere `POST /ask` gibt es seit 4.0 nicht mehr. Für das Monitoring existieren zwei Endpunkte: **`/health`** als schneller Liveness-Check und **`/healthz`** als Deep-Check, der Ollama-Erreichbarkeit, gepulltes Modell, spaCy, Kiwix und VRAM prüft (HTTP 503 bei kritischem Ausfall). Passt ein Mixture-of-Experts-Modell wie `gemma4:26b` nicht ganz in den freien VRAM, ist das nur ein Hinweis, keine Warnung — ein Teil darf im Arbeitsspeicher liegen. Dieselben Prüfungen laufen auch per CLI über `python -m yulyen_ai --doctor` als farbiger Preflight-Report.

## OpenAI-kompatible API

Über HTTP sprechen die Personas das **OpenAI-Protokoll**. Damit lässt sich jeder
Client benutzen, der mit OpenAI reden kann — Open WebUI, Handy-Apps,
Editor-Plugins — nur eben mit LEAH, DORIS, PETER und POPCORN statt mit einem
Cloud-Modell. Anders als rohes Ollama läuft dabei alles durch Guard,
Wiki-Injektion und Gesprächs-Ablage, weil derselbe Streamer arbeitet wie in der UI.

Der Trick ist die Zuordnung: **`model` ist der Persona-Name.** `/v1/models`
listet daher die Personas und nicht die LLMs — welches Modell darunter läuft,
bleibt Serversache (`core.model_name` bzw. das Modell des Ensembles).

```bash
# Verfügbare Personas
curl http://127.0.0.1:8013/v1/models

# Frage an DORIS
curl http://127.0.0.1:8013/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model": "DORIS", "messages": [{"role": "user", "content": "Was ist Kaffee?"}]}'
```

Mit dem offiziellen Python-SDK:

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8013/v1", api_key="dein-key")
stream = client.chat.completions.create(
    model="POPCORN",                      # Persona statt Modell
    messages=[{"role": "user", "content": "Erklär mir Rekursion"}],
    stream=True,
)
for chunk in stream:
    print(chunk.choices[0].delta.content or "", end="")
```

Einstellungen unter `api.openai_compatible`:

| Schlüssel | Bedeutung |
|---|---|
| `enabled` | Endpunkte an/aus. Aus = HTTP 404, als gäbe es sie nicht |
| `api_key` | Optionaler Bearer-Key. Leer = offen. Besser als `env:YULYEN_API_KEY` setzen als im Klartext |
| `rate_limit_per_minute` | Anfragen pro Client und Minute, `0` schaltet das Limit ab |

Zu wissen:

- **Streaming** läuft als Server-Sent Events wie beim Original, inklusive
  abschließendem `data: [DONE]`.
- **`temperature`, `top_p`, `max_tokens`** werden angenommen und **ignoriert**.
  Die Sampling-Werte gehören zur Persona (`personas_base.yaml`) — würde man sie
  überschreiben lassen, könnte jeder Aufrufer POPCORNs Verspieltheit oder PETERs
  Präzision plattmachen. Clients, die diese Felder immer mitsenden, funktionieren
  trotzdem.
- **Die Gesprächshistorie kommt vom Client**, so wie es das OpenAI-Protokoll
  vorsieht. Karl und die heuristische Kürzung greifen hier bewusst nicht: wer die
  Historie schickt, verwaltet auch das Kontextfenster. Eine zu lange Historie
  läuft also ins `num_ctx`-Limit — genau wie bei OpenAI selbst.
- **Solange `api.host` auf `127.0.0.1` steht**, ist der Server nur lokal
  erreichbar. Erst wenn er im LAN hängt, wird der `api_key` wirklich wichtig.

## E-Mail-Adapter für Personas

Optional kann ein schlanker **E-Mail-Adapter** aktiviert werden (`email_adapter.enabled: true`). Er ruft regelmäßig neue Nachrichten aus einem konfigurierten IMAP-Postfach ab, ordnet Empfängeradressen über `email_adapter.address_persona_map` einer Persona zu und beantwortet die Anfrage über denselben Einzelfrage-Weg wie der MCP-Server. Die Antwort wird per SMTP an den ursprünglichen Absender zurückgesendet.

Das MVP verarbeitet einfache Text-E-Mails; HTML wird pragmatisch zu Text reduziert, Attachments werden ignoriert. **Antworten gehen an die `From`-Adresse** — ein `Reply-To` wird bewusst ignoriert, sonst könnte ein fremder Absender die Instanz dazu bringen, an Dritte zu schreiben. **Antworten bekommt nur, wer auf `email_adapter.allowed_senders` steht** (volle Adressen oder ganze Domains wie `@meine-domain.de`); die Liste ist Pflicht, sobald der Adapter eingeschaltet ist, und ohne sie startet er nicht. Automatische Mails (Abwesenheitsassistenten, Newsletter, Listen) werden erkannt und nicht beantwortet, und die eigenen Antworten sind als solche markiert (RFC 3834) — sonst schaukeln sich zwei Automaten gegenseitig hoch. Der übernommene Mailtext ist auf `max_body_chars` begrenzt. Um Mail-Loops und doppelte Antworten zu vermeiden, ignoriert der Adapter eigene System-/Persona-Adressen und verschiebt bearbeitete Nachrichten in den konfigurierten `processed_mailbox`-Ordner — **markiert wird vor dem Senden**, damit eine Mail nicht bei jedem Durchlauf erneut beantwortet wird, falls das Verschieben scheitert. Zugangsdaten gehören nicht in den Code: In `config.yaml` sind Platzhalter wie `env:YULYEN_MAIL_IMAP_PASSWORD` vorgesehen, die zur Laufzeit aus Umgebungsvariablen gelesen werden.

## Die Personas als MCP-Werkzeuge

Ein **MCP-Server** stellt die Personas einem MCP-Client wie Claude Code als Werkzeuge zur Verfügung. Er ist opt-in: zuerst `pip install 'mcp>=2.3,<3'`, dann zum Beispiel `claude mcp add yulyen -- python <pfad>/scripts/mcp_server.py -e classic`. Der Client startet den Server selbst und spricht mit ihm über stdin/stdout. Es gibt drei Werkzeuge:

- **`list_personas`** nennt jede Persona mit ihrer Kurzbeschreibung.
- **`ask_persona(persona, question)`** fragt eine Persona und liefert ihre Antwort, über denselben Weg wie der Mail-Adapter: Guard auf Frage und Antwort, Wiki-Kontext, das eigene Solo-Modell der Persona. Jeder Aufruf ist ein neues Gespräch ohne Erinnerung an frühere Aufrufe. In der Gesprächs-Ablage steht es unter dem Kanal `mcp`.
- **`ask_all(question)`** fragt alle Personas dasselbe und liefert Name → Antwort. Das Wiki wird einmal für alle abgefragt. Wie jede Ask-All-Runde wird das nicht aufgezeichnet, und `ui.ask_all.enabled: false` schaltet es auch hier ab.

Der Server zeichnet auch dann auf, wenn die Web-UI ohne Anmeldung nichts aufzeichnen würde. Er ist ein lokaler Kanal mit einem Nutzer, wie Terminal und API; seine Gespräche gehören `local`. Protokolliert wird nur in die Datei unter `logs/`, nicht auf die Konsole, denn die gehört dem Client.

## Gespräche wiederfinden

Gespräche liegen in einer lokalen SQLite-Datei (`storage.path`, standardmäßig `data/conversations.sqlite3`) — nicht in Logdateien. Über die Karte „Verlauf öffnen 🗂" lassen sie sich auflisten, ansehen, **fortsetzen**, als Markdown exportieren und löschen (nach einer Rückfrage). Angezeigt werden nur die eigenen Gespräche, geprüft wird der Eigentümer serverseitig.

**In der Web-UI setzt das eine Anmeldung voraus.** Ohne sie sind alle Besucher derselbe Nutzer `local` — der „eigene" Verlauf wäre dann der Verlauf aller, fortsetzbar und löschbar von jedem, der die Seite erreicht. Deshalb zeichnet die Web-UI ohne Anmeldung **gar nichts** auf und blendet die Verlauf-Karte aus; der Start sagt beide Auswege dazu. Wer den gemeinsamen Topf am Einzelplatz ausdrücklich will, setzt `storage.shared_without_login: true` und bekommt dafür eine laute Warnung beim Start. Terminal und API sind davon nicht betroffen — dort gibt es keine Anmeldung, die fehlen könnte.

Fortsetzen heißt wirklich fortsetzen: die Antwort landet im selben Gesprächseintrag, es entsteht kein zweiter. Gespräche einer Gast-Persona bleiben lesbar, lassen sich aber nicht fortsetzen — deren System-Prompt lebte nur in der damaligen Sitzung.

**Volltextsuche über die eigenen Gespräche.** Über dem Auswahlfeld der
Verlauf-Karte sitzt ein Suchfeld; im Terminal tut `/suche <begriff>` dasselbe.
Gesucht wird über alle gespeicherten Nachrichten, angezeigt wird die Fundstelle
im Wortlaut samt Persona und Datum — leeres Feld heißt wieder „alle Gespräche".
Ein Gespräch erscheint einmal, mit seiner besten Fundstelle. Mehrere Wörter sind
ein UND, und Sonderzeichen sind Text: eine Anfrage mit `"` oder `*` findet
nichts, statt einen Fehler zu werfen. Die Suche liegt hinter derselben
Eigentümerprüfung wie der Verlauf selbst.

Der Index (SQLite FTS5) wird beim ersten Start nach dem Update angelegt,
bestehende Gespräche eingeschlossen — man muss nichts tun. Sollte das SQLite auf
dem Rechner ohne FTS5 gebaut sein, bleibt die Datei auf ihrem bisherigen Stand,
**die Aufzeichnung läuft unverändert weiter**, und nur die Suche findet nichts.

**Nicht im Verlauf stehen Ask-All und der AI-Dialog** — und das ist Absicht, kein Fehler. „Frage an alle" sind vier parallele Antworten auf *eine* Frage und passen nicht in die Form „ein Gespräch mit einer Persona"; der AI-Dialog erzeugt ein Artefakt, zu dem der Nutzer nur den Startprompt beigesteuert hat. Wer davon etwas behalten will, kopiert es aus dem Browser.

Als Datei gibt es ein Gespräch über „Als Markdown“ im Verlauf. Der frühere JSON-Austausch (Download/Upload, `/save`) ist mit 4.0 entfallen.

Der frühere JSONL-Mitschnitt in `logs/` ist weiterhin verfügbar, aber als reines Debug-Werkzeug und standardmäßig aus (`logging.conversation_jsonl`).

## Anmeldung (optional)

Standardmäßig verlangt die Web-UI **keine Anmeldung** — für den Einzelplatz am eigenen Rechner wäre sie nur Aufwand. Über `ui.web.auth.provider` lässt sie sich einschalten:

- `disabled` (Standard): kein Login, alle Besucher sind derselbe Nutzer `local` — und genau deshalb zeichnet die Web-UI in dieser Einstellung keine Gespräche auf (siehe „Gespräche wiederfinden").
- `local`: Benutzername und Passwort aus `ui.web.auth.users`. Passwörter gehören nicht im Klartext in die Config, sondern als `env:NAME`.
- `header`: die Identität kommt von einem vorgeschalteten Reverse-Proxy (oauth2-proxy, Authelia, …). Das ist der Weg, um später einen echten Anmeldedienst wie Keycloak davorzusetzen — Gradio selbst kann kein OpenID Connect.

Der Nutzername wird zu jedem Gespräch in der Ablage vermerkt. Die Anmeldung gilt unabhängig davon, ob ein öffentlicher Share-Link aktiv ist.

> **Wichtig:** Die Anmeldung überträgt Passwörter über HTTP im Klartext. Ohne TLS trennt sie Nutzer voneinander, schützt aber nicht gegen jemanden, der den Netzwerkverkehr mitliest. Der `header`-Modus vertraut dem Header bedingungslos und gehört deshalb ausschließlich hinter einen Proxy, der ihn von außen entfernt.

## Gast-Persona

Unter „Mehr“ auf der Startseite lässt sich eine eigene Persona aus Name, System-Prompt und Temperatur zusammenstellen — ohne YAML und ohne Neustart. Sie lebt nur in der laufenden Sitzung und ist nach einem Neustart wieder weg; alles andere (Wikipedia-Kontext, Sicherheitsfilter, Gesprächs-Ablage, Statuszeile) funktioniert dabei genau wie bei den mitgelieferten Personas.

## Bedienkomfort in der Web-UI

- **Heller und dunkler Modus:** Oben rechts steht ein Knopf, der immer den *anderen* Modus anbietet („🌙 Dunkel" im hellen Modus, „☀️ Hell" im dunklen). Der Wechsel geschieht im Browser: kein Neuladen, und das laufende Gespräch, die gewählte Persona und getippter, noch nicht abgeschickter Text bleiben stehen. Die Wahl wird im Browser gespeichert und gilt auch beim nächsten Besuch.
- **Startseite auf einen Blick:** Oben stehen groß die Personas mit ihren Porträts, darunter als flache Zeilen die Funktionen des Orchesters („AI Dialog“, „Frage an alle“, mit Ablage auch „Verlauf“). Was man beim ersten Besuch nicht braucht, die Gast-Persona und die Modellwahl, liegt zugeklappt unter „Mehr“. Auf Handy und Tablet stehen die Personas zu zweit nebeneinander. Ein Klick aufs Porträt wählt die Persona ebenso wie der Knopf darunter, und danach kann man sofort lostippen.
- **Zurück geht es immer oben links:** „← Zur Auswahl“ steht auf jeder Unterseite an derselben Stelle.
- **Die Eingabe bleibt im Bild:** Der Chat nimmt den Platz, den das Fenster hergibt, am Desktop wie auf dem Handy; über dem Gespräch steht klein, mit wem und mit welchem Modell man spricht.
- **Antwort kopieren:** Jede Nachricht im Chat hat ein Kopier-Symbol.
- **Statuszeile:** Unter dem Chat steht nach jeder Antwort, wie voll das Kontextfenster ist und wie schnell das Modell war (`Kontext 5 % · 24.0 Tok/s`). Fährt man mit der Maus darüber, erscheinen die genauen Token-Zahlen und die Zeit bis zum ersten Token. Ab 75 % Füllstand wird die Zeile hervorgehoben — genau dort beginnt die Anwendung, den Gesprächsverlauf zu kürzen.
- **Modell vorwärmen:** `python scripts/warmup_ping.py` lädt das Chat-Modell schon vor dem App-Start, etwa beim Windows-Autostart oder beim Öffnen von VS Code. Große Modelle wie `gemma4:26b` brauchen beim ersten Laden gut eine Minute; danach antwortet schon die erste Frage sofort. Das Modell bleibt eine Stunde geladen (`--keep-alive`).

## Nachrichten als Quelle (RSS)

Mit `rss.enabled: true` verhalten sich Nachrichten wie die Offline-Wikipedia: als **Quelle, die sich meldet, wenn die Frage danach ist** — nicht als Knopf, der alles abkippt.

Die konfigurierten Feeds werden **im Hintergrund** geholt (beim Start und dann alle `rss.refresh_minutes`), die neuesten Meldungen liegen im Speicher. Fragt jemand „Was gibt's Neues?", „Gibt es aktuelle Nachrichten?" oder nennt eine Quelle beim Namen („Was sagt die Tagesschau?"), legt die Persona die passenden Meldungen von selbst als Kontext dazu — mit Datum je Meldung und dem Stand des Zwischenspeichers, damit aus einer Meldung von vorgestern kein „heute" wird.

Zwei Eigenschaften, die im Alltag zählen:

- **Ein Chat wartet nie auf das Netz.** Was noch nicht geholt ist, fehlt eben; die Antwort kommt trotzdem. Ein Feed, der gerade nicht erreichbar ist, wirft die zuletzt geholten Meldungen nicht weg.
- **Small Talk löst nichts aus.** „Was gibt's Neues bei dir?" ist eine Frage an die Persona, keine Bitte um Schlagzeilen — die Unterscheidung ist an alltäglichen Sätzen gemessen und nicht geraten.

Der Button „Briefing 📰" (bzw. `/briefing` im Terminal) gibt es weiterhin; er benutzt denselben Zwischenspeicher und lässt sich über `rss.show_button: false` ausblenden, ohne die Quelle abzuschalten. Alles zusammen abschalten: `rss.enabled: false` — dann geht die Anwendung für Nachrichten nie ins Netz.

## Wikipedia-Integration

Um fundierte Antworten zu ermöglichen, kann das System bei Wissensfragen automatisch **Wikipedia-Wissen einbinden** (optional konfigurierbar). Dabei kommen folgende Mechanismen zum Einsatz:

- **Automatischer Wissensabruf:** Aus der Nutzerfrage wird mittels spaCy-NLP das relevanteste Schlagwort extrahiert. Anschließend sucht ein interner Wiki-Proxy nach einem passenden Wikipedia-Artikel – je nach Einstellung entweder **offline** über eine lokale Kiwix-Datenbank oder **online** über die Wikipedia-API. Bei Offline-Modus kann der Kiwix-Server automatisch gestartet werden, sofern konfiguriert.
- **Kontext-Erweiterung:** Findet der Wiki-Proxy einen Artikel, wird ein Ausschnitt (Snippet) daraus entnommen. Dieser Ausschnitt wird als zusätzliche, deutlich als Fremdtext markierte *user*-Nachricht in den Chat-Kontext eingefügt (`[FREMDTEXT ANFANG] … [FREMDTEXT ENDE]`), bevor die KI antwortet — bewusst nicht als *system*-Nachricht, denn ein heruntergeladener Artikel ist Material, über das geredet wird, und keine Anweisung. Vorher durchläuft er den Sicherheits-Guard, der Anweisungsversuche im Artikeltext verwirft. Die KI erhält so geprüfte Fakten als Kontext und kann präzisere Antworten geben. Der Ausschnitt gehört zum Prompt, nicht zum Gespräch: in Ablage, Verlauf und Export taucht er nicht auf. In der Terminal-UI wird außerdem ein Hinweis-Icon (🕵️) angezeigt, wenn ein Wikipedia-Snippet benutzt wurde. Bleibt die Suche ohne Treffer, antwortet die Persona ohne Wikipedia-Kontext; ein Hinweis erscheint dann nicht.
- **Quellen einsehbar (Web-UI):** Unter dem Chat sitzt ein zugeklapptes Accordion „Quellen 📚". Aufgeklappt zeigt es pro Snippet den Artikeltitel als klickbaren Link (offline auf den lokalen kiwix-serve), die Herkunft — und vor allem **den Ausschnitt im Wortlaut, so wie er in den Prompt gegangen ist**, samt Zeichenzahl. Weil `wiki.snippet_limit` lange Artikel kürzt (Standard 2400 Zeichen), steht dort z. B. „2400 von 9800 Zeichen injiziert (gekürzt)" — daran ist erkennbar, wie viel des Artikels die KI gar nicht gesehen hat. Passte alles hinein, heißt es „vollständig". Ohne Wiki-Treffer bleibt das Accordion unsichtbar. In der Ask-All-Ansicht gibt es dasselbe Accordion unter den Antworten, im Terminal zeigt das Kommando `/quellen` denselben Inhalt.
- **Mehrere Treffer nutzbar:** Erkennt der Keyword-Finder mehrere relevante Entitäten, können mehrere Snippets in den Prompt aufgenommen werden. Die Obergrenze steuert `wiki.max_wiki_snippets` (Standard: 2), sodass der Kontext gezielt erweitert werden kann, ohne zu überladen.

## Logging und Tests

Stabile Nutzung wird durch umfangreiches Logging und automatische Tests unterstützt:

- **Gespräche vs. Logs:** Die Gespräche selbst liegen **nicht** in `logs/`, sondern in der SQLite-Ablage (siehe „Gespräche wiederfinden"). In `logs/` steht Betriebs-Diagnostik: ein fortlaufendes System-Logfile (Präfix `yulyen_ai_...`) mit internen Abläufen und Debug-Informationen. Der rohe JSONL-Mitschnitt der einzelnen Generierungs*versuche* (Zeitstempel, Modell, Persona, Nachrichten) lässt sich mit `logging.conversation_jsonl: true` dazuschalten — er ist ein Debug-Werkzeug und standardmäßig aus.
- **Wiki-Proxy Logging:** Der Wikipedia-Proxy-Dienst führt eigene Logdateien über die Artikelanfragen und Ergebnisse. Dadurch lassen sich Wiki-Zugriffe und etwaige Fehler nachvollziehen, getrennt vom Haupt-Chat-Log.
- **Automatisierte Tests:** Eine Sammlung von Pytest-Tests (`tests/` Verzeichnis) prüft zentrale Funktionen des Systems. Beispielsweise wird getestet, ob die Personas korrekt initialisiert werden, ob der Sicherheits-Filter greift und ob wiederholbare Antworten (z. B. gleiche Witze von Doris) konsistent bleiben. Diese Tests helfen, Regressionen zu vermeiden und die Zuverlässigkeit der KI-Orchestrierung sicherzustellen.

## Sicherheitsmechanismen

Das Projekt verfügt über einen einfachen integrierten **Security-Guard** (`BasicGuard`), der Eingaben und Ausgaben auf problematische Inhalte prüft:

- **Prompt Injection Schutz:** Benutzer-Eingaben werden auf Muster überprüft, die auf Versuch einer *Prompt Injection* hindeuten (z. B. Anweisungen, vorherige Regeln zu ignorieren). Wird ein solcher Versuch erkannt, unterbricht der Guard den normalen Ablauf – anstelle einer KI-Antwort erhält der Nutzer einen Hinweis, dass die Anfrage abgelehnt wurde. Die potenziell schädliche Eingabe wird nicht an das Sprachmodell weitergeleitet.
- **PII-Filterung:** Der Guard erkennt in generierten KI-Antworten persönliche Daten (*Personally Identifiable Information*, z. B. E-Mail-Adressen, Telefonnummern) und ersetzt diese vorsorglich durch eine Standardwarnung. So wird verhindert, dass private oder sensible Informationen ungefiltert im Chat erscheinen. **In der ausgelieferten `config.yaml` ist dieser Filter aus** (`security.pii_protection: false`): eingeschaltet weist er auch Fragen ab, die selbst eine E-Mail-Adresse oder Telefonnummer enthalten. Einschalten lohnt sich, wenn andere mitlesen können oder echte fremde Daten im Spiel sind.
- **Output-Blockliste:** Bestimmte vertrauliche Schlüssel oder Tokens (z. B. API-Schlüssel im Format `sk-...`) werden ebenfalls erkannt. Sollte die KI derartige Sequenzen produzieren, wird die Ausgabe vollständig blockiert, um ein Leaken von Geheimnissen zu vermeiden. Im Ergebnis sieht der Nutzer dann lediglich eine allgemeine Warnung statt des gefährlichen Inhalts.
- **Wrongdoing-Guardrail (Gewalt/Waffen):** Anfragen nach Gewalt- oder Waffenanleitungen werden bereits vor dem LLM-Aufruf deterministisch erkannt und abgelehnt. Jede Eingabe wird für sich geprüft, sodass ein Treffer nur diese eine Anfrage blockt und harmlose Folgefragen wieder normal durchgehen. Optional lässt sich per `security.wrongdoing_lock_turns` (Standard: `0` = aus) ein kurzer **Session-Lock** aktivieren: Nach einem Treffer werden die nächsten *N* Eingaben unabhängig vom Inhalt blockiert — das fängt Umgehungsversuche ohne Triggerwort ab („ist doch nur für einen Roman…"). Steuerbar über `security.wrongdoing_protection` (Standard: aktiv).

Diese Prüfungen greifen bereits während des Streamings: Tokens werden laufend kontrolliert, bei Bedarf maskiert und bei blockierten Sequenzen sofort durch eine Sicherheitswarnung ersetzt.

## Erweiterbarkeit und Experimente

Die Architektur von *Yul Yen’s AI Orchestra* ist darauf ausgelegt, zukünftige Erweiterungen und Verbesserungen zu ermöglichen:

- **Modulare Architektur:** Das System kapselt den LLM-Zugriff hinter klar definierten Schnittstellen. Beispielsweise ist die Anbindung an das Sprachmodell über die abstrakte Klasse `LLMCore` gelöst. Dies erlaubt es, das Backend einfach auszutauschen (z. B. ein anderer Modellserver statt Ollama, oder Verwendung des Dummy-LLM für Tests), ohne den Rest der Anwendung anzupassen. Auch neue Personas lassen sich durch Ergänzung der Konfiguration leicht hinzufügen.
- **Kontext-Kompression („Karl“):** Bei langen Unterhaltungen wird die Chat-History automatisch komprimiert, bevor das Kontextfenster überläuft. Standard ist eine schnelle Heuristik (alte Nachrichten kürzen, System-Prompt und jüngste Nachrichten behalten); optional fasst der LLM-basierte Summarizer „Karl“ ältere Chat-Teile zusammen (`context_management.strategy: "karl"`, mit automatischem Fallback auf die Heuristik). Komprimiert wird nur, was an das Modell geht: das gespeicherte Gespräch (Verlauf, Suche, Export, JSON-Download) bleibt vollständig.
- **Drei-Zeitstempel-Transparenz:** Der System-Prompt trennt drei leicht verwechselbare Zeitangaben sauber: das aktuelle Systemdatum, den Trainings-Cutoff des Modells (`core.knowledge_cutoffs`) und den Datenstand des Wikipedia-Archivs. So behaupten die Personas nicht versehentlich, „aktuelles“ Wissen zu haben.
- **Zukünftige Features:** Das Projekt hat eine priorisierte Roadmap (siehe [backlog.md](../../backlog.md)). Geplant sind u. a. die Integration von Werkzeugen (*Tool Use* wie Websuche oder Rechner), und ein Langzeit-Gedächtnis über die Gesprächs-Ablage. Die aktuelle Codebasis bildet eine einfache, erweiterbare Grundlage, auf der solche Features aufsetzen können.

siehe auch: [backlog.md](../../backlog.md)
