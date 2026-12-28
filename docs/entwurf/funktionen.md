# Funktionen: Modi, RSS, Ask-All-Fazit, Mail, API

Solo und Orchester (#85), die RSS-Entscheidungen (#73), das Ask-All-Fazit (#27), der E-Mail-Adapter (#14) und die OpenAI-Kompatibilität der API (#37).

## Feature-Modi

Was die Modi tun, beschreibt `docs/de/Features.md`; das *Warum* je Modus steht
im Kopf des Moduls, das ihn baut (`core/orchestrator.py`, `rss/feeds.py`,
`ui/webui_chat.py`, `ui/continuation.py`, `wiki/lookup.py`).
Hier stehen nur die Entscheidungen, die mehrere Module zugleich betreffen.

### Solo und Orchester: wer welches Modell bekommt (#85)

Eine Persona darf in `personas_base.yaml` ein eigenes `model` tragen — **nur
fürs Solo**. Yuls Konzept vom 2026-11-08 ersetzt einen ersten Entwurf mit
Config-Schalter, der Ask-All und Self-Talk beim Einschalten ganz abgeschaltet
hätte. Jetzt steht jede Persona in beiden Bereichen der Startseite und
antwortet je nach Bereich mit einem anderen Modell. Was dabei leicht umfällt:

1. **Die Weiche liegt in der Factory, nicht in der Oberfläche.**
   `get_streamer_for_persona` ist das Solo (eigenes Modell),
   `get_streamer_for_orchestra` das Orchester (`core.model_name`). Orchester
   sind `core/orchestrator.py` (beide Broadcast-Varianten), `ui/self_talk.py`
   und die Stoppuhr im Lab (`bench/drivers.py` dort — sie schreibt
   `core.model_name` in den Bericht, ein Solo-Modell würde die Zeile Lügen
   strafen). Das Fazit läuft
   über `get_streamer_for_guest` und damit ohnehin auf dem Default. **Wer einen
   neuen Weg baut, der mehrere Personas zusammenspielen lässt, nimmt den
   Orchester-Streamer** — sonst lädt Ollama zwischen den Antworten Modelle um.
   `tests/test_solo_orchestra.py` hält das für Ask-All fest.
2. **Der Gast spielt solo, aber nie mit eigenem Modell** — auch nicht, wenn er
   wie eine Ensemble-Persona heißt. Deshalb fragt `WebUI._chat_model` zuerst
   nach `GUEST_APP` und erst dann nach dem Namen; dieselbe Falle wie in
   `ui/continuation.py`.
3. **Was angezeigt und aufgezeichnet wird, ist das Modell, das antwortet.**
   Begrüßung, `meta.model`, `ConversationStore.start(model=…)` und die
   Cutoff-Zeile im System-Prompt (#19) nehmen das Solo-Modell; aufgezeichnet
   wird ohnehin nur das Solo (#77). Ein Solo-Modell
   ohne Eintrag in `core.knowledge_cutoffs` bekommt ehrlich „unbekannt".
4. **Angezeigt wird ein Modell nur, wo es abweicht.** Ohne `model:` sieht die
   Startseite bis auf die Zweiteilung aus wie vorher; eine Persona, deren
   `model` gleich dem Default ist, gilt nicht als Solistin.
5. **Die Profi-Option wechselt den Default**, nicht die Solo-Modelle; die
   Orchester-Überschrift zieht beim Wechsel mit.

> **Hinweis 2026-11-29 (#105):** „Orchester = `core.model_name`" oben heißt
> seither „Orchester = das gemeinsame Modell" — und das kann aus dem Ensemble
> kommen.

### Das Ensemble bestimmt das Modell, wenn der Betreiber es erlaubt (#105)

Ein Ensemble darf auch das **gemeinsame** Modell vorschlagen (`default_model:`
auf oberster Ebene von `personas_base.yaml`). Anlass: `-e examples/coding_team`
spielte solo auf Qwen, Ask-All und AI-Dialog aber auf `gemma4:26b`.

**Rangfolge:** Profi-Wahl > Ensemble (`model:` fürs Solo, `default_model:`
für alles andere) > `core.model_name`. **Ausschalten** kann der Betreiber das
Ensemble mit `core.allow_ensemble_models: false`; dann spielt alles auf
`core.model_name`, auch die Solo-Modelle fallen weg. Ein Schalter für beides,
nicht zwei: Persona-Modelle wollen, das Ensemble-Default aber nicht, ist
konstruiert, und vier Kombinationen wären vier Fälle zum Testen.

**Warum ein Schalter statt einer Rangfolge der Dateien** („`config.local.yaml`
schlägt das Ensemble"): In `config.yaml` steht *immer* ein `core.model_name`.
Ob er bewusst gesetzt ist oder nur der ausgelieferte Default, sieht nach dem
Deep-Merge niemand mehr. Der Schalter sagt, was der Betreiber will.

Was dabei leicht umfällt:

1. **Welches Modell spielt, entscheidet `config/models.py`** (gemeinsam,
   Solo, Schalter) plus die Profi-Wahl in `AppFactory.default_model()`. **Nie
   `core.model_name` direkt lesen**, um das gespielte Modell zu zeigen oder zu
   laden — vorher taten das WebUI (Begrüßung, Orchester-Überschrift, Profi-
   Dropdown), Terminal, Warm-up, `warmup_ping.py` und `--doctor`; mit einem
   `default_model:` hätten sie alle das falsche Modell genannt bzw. geladen.
   `core.model_name` ist nur noch, was der Betreiber eingetragen hat.
2. **Die Profi-Option schreibt nicht mehr in die Config**, sondern in die
   Factory (`choose_default_model`). Mit `cfg.override("core", …)` hätte sie
   nur `core.model_name` gewechselt, und das Ensemble-Modell hätte sie
   überstimmt. Wie vorher gilt sie prozessweit bis zum Neustart.
3. **`--doctor`/`/healthz` prüfen das Modell, das spielt.** `ollama_model`
   meint das gemeinsame Modell, nicht `core.model_name`; bei `false` fallen
   die `solo_model[…]`-Zeilen weg, weil nichts davon gespielt wird.
4. **Ein Persona-`model:` gleich dem `default_model:` ist kein Solist** — das
   Coding-Team trägt deshalb kein `model:` mehr je Persona.
5. **Das Lab** setzt das Modell per `cfg.override("core", {"model_name": …})`.
   Bei einem Ensemble mit `default_model:` greift das nicht mehr; dort braucht
   das Lab `allow_ensemble_models: false` oder eine Ensemble-Kopie.

Offen gelassen: eigene `llm_options` je Modell (Temperatur und Prompt sind auf
das 14B abgestimmt und gelten auch fürs Solo-Modell).

### RSS: vier Entscheidungen, die man leicht umdreht (#73)

1. **Der Guard filtert *pro Meldung*, bevor zusammengefügt wird.** Seit alles in
   *einer* System-Nachricht landet, wäre die umgekehrte Reihenfolge eine stille
   Abschwächung: eine schräge Schlagzeile risse entweder den ganzen Block mit
   oder rutschte in ihm durch. Derselbe Fehler wie damals bei
   `WikiLookup.snippets()`, nur andersherum.
2. **`items_for` holt nie selbst.** Ein Lazy-Load lässt genau die Frage zahlen,
   die nach Ablauf der Frist zuerst kommt — zwei Feeds à 13 s Timeout im
   Request-Pfad, die Lektion aus #51. Der Hintergrund-Thread startet in
   `launch.py`, nicht in der Factory: `--doctor` und die Tests bauen die
   Factory auch und dürfen nie ins Netz.
3. **Nur Plural löst aus.** „Nachrichten" sind Nachrichten, „eine Nachricht" ist
   eine Nachricht an den Chef; „Schlagzeilen" will Schlagzeilen, „eine
   Schlagzeile" ist eine Wortbedeutungsfrage. Diese eine Regel ersetzt eine
   ganze Klasse von Sonderfällen gegen Definitionsfragen. Einzelne Zeitwörter
   („heute", „aktuell", „neu") lösen **nichts** aus — sie stehen in jedem
   zweiten Satz.
4. **Ein Personenbezug schlägt alles.** „Was gibt's Neues **bei dir**?" ist
   Small Talk; der Fehlalarm wäre teuer, weil die Persona anfinge, Schlagzeilen
   aufzusagen.

Gemessen wie beim Guard (#62): die naive Wortliste traf **9 von 12** harmlosen
Sätzen, die Fassung im Repo **0** — bei unveränderter Trefferzahl. Wer eine
Regel ergänzt, legt in `tests/test_rss_trigger.py` den Satz daneben, den sie
nicht treffen darf.

**Die Feed-Namen sind Auslöser und kommen aus der Config** (`rss/trigger.py`,
`feed_aliases`): „Was sagt die Tagesschau?" zieht nur diese Quelle. Wer einen
Feed ergänzt, bekommt seinen Auslöser geschenkt — keine zweite Wortliste.

**Gattungswörter im Feed-Namen lösen nichts aus (#87).** „Jedes Wort ab vier
Zeichen" unterschied nicht zwischen Eigenname und Gattungswort: mit dem
ausgelieferten Feed „heise online" holte jeder Satz mit „online" die
heise-Schlagzeilen in den Prompt („Kann ich die Pizza online bestellen?").
`_GENERIC_FEED_WORDS` in `rss/trigger.py` nimmt diese Wörter aus; der volle Name
bleibt ein Auslöser. Was die Liste nicht lösen kann: ein Feed, dessen
*Eigenname* ein Alltagswort ist („Die Zeit", „Der Spiegel").

### Das Ask-All-Fazit: opt-in, und ausdrücklich kein Kontext-Kanal (#27)

`core/ask_all_moderator.py` hängt an eine fertige Ask-All-Runde einen weiteren
Modelllauf, der die vier Antworten zusammenfasst und die stärkste benennt.
Vier Entscheidungen, die man beim Anfassen leicht umdreht:

1. **Das Häkchen ist die Entscheidung — es gibt keinen Config-Schalter
   daneben.** Ein Fazit kostet einen *vollen* zusätzlichen Lauf; das ist nichts,
   was man einmal einstellt und dann vergisst, sondern etwas, das man pro Frage
   will oder nicht. Ein zweiter Schalter in `config.yaml` könnte das Häkchen nur
   verbergen und wäre damit eine Einstellung, die eine Einstellung versteckt.
   Im Terminal ist es dieselbe Entscheidung als eine Rückfrage vor der Runde —
   *vor* ihr, weil danach vier Antworten auf dem Schirm stehen und eine
   Rückfrage dort untergeht.
2. **Kein dritter Kontext-Kanal (#75), und das ist kein Schlupfloch.** Die
   Regel aus #75 gilt für abgerufenen **Fremdtext**. Die vier Antworten sind
   die eigene Modellausgabe desselben Turns und auf dem Weg nach draußen
   bereits durch `_StreamModerator` gelaufen — PII maskiert, Blocklist
   angewandt. Sie durch `inject_context` zu schicken prüfte die Maskierung,
   nicht das Modell; genau das Argument, mit dem `respond_one_shot` keine
   zweite `check_output` fährt. Das Vorbild steht daneben: Karl
   (`context_summarizer`) gibt den Gesprächsverlauf ebenso direkt in einen
   Prompt. Wer hier einmal Fremdtext hineingibt, der *nicht* durch unseren
   Stream kam, dreht diese Begründung um und braucht dann den Kanal.
3. **Genau eine `user`-Nachricht.** `stream()` prüft die *letzte*
   user-Nachricht — zwei daraus zu machen führte die Antworten still am
   Eingangs-Guard vorbei. Der bekannte Preis: vier zusammengefügte Antworten
   können eine Guard-Brücke über eine Zeilengrenze schlagen (dieselbe Klasse
   wie `test_the_guard_bridges_can_span_a_line_break`), dann fällt das Fazit
   mit einer sichtbaren Absage aus. Sichtbar und behebbar ist der bessere
   Tausch als eine Ausnahme, die als einzige Stelle im Projekt ungeprüft in
   ein Modell geht.
4. **Gekürzt wird vor dem Prompt, mit Marker.** Das Budget je Antwort kommt
   aus dem `num_ctx` des Ensembles (halbes Fenster, geteilt durch die Zahl der
   Antworten), nicht aus einer runden Zahl — vier ausführliche Personas
   sprengen sonst genau dann, wenn es interessant wird. Der Marker
   („[…gekürzt]") ist nicht Kosmetik: ohne ihn liest der Moderator einen mitten
   im Satz endenden Absatz als vollständige Antwort und zieht daraus Schlüsse.

**Aufgezeichnet wird nichts** — der Moderator-Streamer bekommt nie eine
Gesprächs-ID. Das ist dieselbe Entscheidung wie bei Ask-All selbst (siehe
„Ablage der Gespräche" in [ablage-und-anmeldung.md](ablage-und-anmeldung.md)): ein Fazit über vier Fäden passt in ein Datenmodell
„eine Persona, ein Faden" noch weniger als die vier Fäden selbst.

**Von der ruhigsten Persona kommen die Sampling-Optionen, nicht die Stimme.**
Moderiert wird mit einem eigenen, neutralen Systemprompt
(`ask_all_moderator_system` in den Locales): Zusammenfassen und Bewerten ist
eine *Aufgabe*, keine Rolle. Eine der vier Personas moderieren zu lassen wäre
naheliegend gewesen — das Projekt hat schließlich eine Besetzung — und kostet
an zwei Stellen, die man erst beim Lesen ihres Prompts sieht:

* **Sie müsste die stärkste Antwort küren, und eine davon ist ihre eigene.**
  Der Prompt sagt „Du bist PETER", der Stoff trägt eine Sektion `### PETER`.
* **PETERs Prompt enthält bereits eine Rangfolge**, nämlich die
  Zuständigkeitsliste des Ensembles („für Wärme und Empathie an LEAH, für
  verspielte Katzenenergie an POPCORN, für trockenen Sarkasmus an DORIS").
  Das ist eine Bewertung *vor* der Runde, unabhängig davon, was diesmal
  tatsächlich dastand. Dazu käme über `system_prompt_with_date` der
  Zeitstempel- und Guardrail-Block, der fürs Beantworten von Nutzerfragen
  geschrieben ist — und die Zeile „vermeide Meta-Erklärungen über dein
  Vorgehen", während Moderieren genau das ist.

Übernommen wird deshalb nur `llm_options` der Persona mit der niedrigsten
Temperatur — und davon nur, was in `INHERITED_OPTIONS` steht: die Persona leiht
ihr **Sampling**, nicht die *Form* der Antwort. `format`, `stop`, `num_predict`,
`system` und `template` bleiben draußen, weil ein fremdes Ensemble sie sonst
still gegen den Moderator drehen könnte (JSON statt Fazit, nach zwanzig Tokens
abgeschnitten, eigener Systemprompt) — und an einem Fazit sieht niemand, wie es
hätte aussehen sollen. In `classic` ändert der Filter nichts: dort stehen nur
`temperature`, `repeat_penalty` und `num_ctx`, bei den letzten beiden für alle
vier gleich. Es läuft also weiter auf „Ensemble-Optionen plus niedrigste
Temperatur" hinaus, und genau das ist gewollt: sachlich statt kreativ. Abgeleitet statt
verdrahtet, damit es auch für ein fremdes Ensemble stimmt; die Regel liegt in
`config.personas.quietest_persona_name`, weil die Stoppuhr (#42, im Lab) dieselbe Wahl
aus einem anderen Grund trifft und zwei Fassungen derselben Regel
auseinanderlaufen.

**Der Preis steht auf der anderen Seite und ist bekannt:** das Fazit ist eine
fünfte Stimme ohne Gesicht in einer Oberfläche, in der jede andere Stimme ein
Porträt hat. Wer das ändern will, macht den Moderator zu einer **eigenen**
Persona im Ensemble-YAML — mit Namen und Prompt, die ein fremdes Ensemble
überschreiben kann, aber nicht auf der Startseite — und nicht zu einer der
vier, die gerade bewertet werden.

### Der AI-Dialog hat keine Obergrenze (#111)

**Entschieden von Yul am 2026-12-27:** Der Dialog geht so lange, wie er braucht.
Eine Rundenzahl, auch als Config-Schalter, dreht diese Entscheidung um. Was ein
endloser Lauf stattdessen braucht, steht in `ui/self_talk.py` und
`ui/webui_self_talk.py`:

1. **Er endet, wenn das Modell nicht antwortet.** Ein Fehler kommt sofort und
   als gewöhnlicher Text; ohne diese Regel redeten sich die Personas im
   Sekundentakt `[ERROR] …` zu. Der Fehler kann mitten im Beitrag stehen. Ein
   leerer Beitrag ist noch keiner, zwei hintereinander schon.
2. **Die Aufgabe fällt nie aus dem Kontext.** Sie steht samt Schlusswort in der
   ersten Nachricht, also in der, die Ollama bei vollem Fenster als Erste
   verwirft. Zwei Personas ohne Aufgabe finden kein Ende mehr. Gekürzt wird
   deshalb vorher, und erst ab der zweiten Nachricht.
3. **„Stop" wirkt beim nächsten Token** und lässt den Dialog stehen.
4. **Ein geschlossener Tab beendet ihn** — das leistet Gradio, nachgemessen: null
   Modellaufrufe nach dem Schließen. Nach einem Gradio-Sprung noch einmal
   ansehen, sonst rechnet die Grafikkarte für niemanden.

### E-Mail-Adapter: die Reihenfolge ist die Regel (#14)

Der Adapter (`email_adapter/service.py`, opt-in) ist der einzige Kanal, über den
**Fremde** die Instanz erreichen — und der einzige, der unter der Domain des
Betreibers nach außen sendet. Vier Regeln, die man beim nächsten Umbau leicht
umdreht und die dann teuer sind:

1. **Geantwortet wird an `From`, nie an `Reply-To`.** Über `Reply-To` ließ sich
   die Instanz dazu bringen, an einen *Dritten* zu schreiben — mit gültigem
   SPF/DKIM der eigenen Domain und dem Text des Absenders im Zitat. Dieselbe
   Zeile speist die Schleifenerkennung; mit `Reply-To` war auch die umgehbar.
2. **Erst markieren, dann senden.** Andersherum kostet ein fehlgeschlagenes
   Markieren nicht *eine* Antwort, sondern *jede*: die Mail bleibt UNSEEN und
   wird bei jedem Poll neu beantwortet (gemessen: 4 Zyklen, 4 identische
   Antworten, `run_once()` meldete jedes Mal 0). `_mark_processed` fällt
   deshalb auf `\Seen` zurück, wenn das Verschieben scheitert.
   **Der Status zählt, nicht das Ausbleiben einer Ausnahme (#87):** `imaplib`
   wirft nur bei `BAD`, ein `NO` kommt als Rückgabewert. Ungeprüft war die
   Regel bei fehlenden Rechten oder einem abgelehnten Schlüsselwort wirkungslos
   — die Mail blieb UNSEEN und wurde bei jedem Poll beantwortet. Jedes `STORE`
   wird jetzt geprüft; lehnt der Server `(\Seen YulYenProcessed)` ab, wird
   `(\Seen)` allein versucht, und erst wenn auch das scheitert, unterbleibt
   das Senden.
3. **Ohne `allowed_senders` startet der Adapter nicht.** Fail-closed wie bei
   fehlenden Zugangsdaten: der Dienst kostet LLM-Läufe und verschickt Mail.
4. **Gekürzt wird einmal beim Lesen** (`max_body_chars`), nicht an jeder
   Verwendungsstelle — Prompt und Antwortzitat erben es dadurch.

Nicht behoben und deshalb ticketiert (#14a): der IMAP-Ordnertrenner wird
geraten statt per `LIST` erfragt. Regel 2 nimmt dem Fehler die Katastrophe.

### MCP-Server: drei Entscheidungen (#39)

`src/yulyen_ai/mcp_adapter/server.py` ist eine dünne Schicht: `PersonaTools` hält die
Werkzeuge als gewöhnliche Methoden und kennt kein MCP, `build_server` bindet
sie an das `MCPServer` des SDK (2.x, nicht mehr `FastMCP`).

1. **Der Prozess setzt `ui.type` auf `None` (`configure_process`).** In der
   geteilten `config.yaml` steht meist `web`, und damit greift in der Factory
   die Regel der Web-UI „ohne Anmeldung keine Aufzeichnung" (#72). Die gilt,
   weil jeder Besucher derselbe Nutzer wäre — ein MCP-Client über stdio ist
   *ein* lokaler Nutzer wie Terminal und API. Ohne die Zeile zeichnete der
   Server auf einer Standardinstallation still nichts auf; eine Mutationsprobe
   in `tests/test_mcp_server.py` fängt das.
2. **Nur die erwartete Absage geht mit Text an den Client.** `PersonaTools`
   wirft ihre eigene `ToolError` (unbekannte Persona samt Namensliste, leere
   Frage, Broadcast aus); die Bindung übersetzt sie in die `ToolError` des SDK.
   Alles andere zeigt das SDK als „Error executing tool …" ohne die Meldung —
   ein Stacktrace mit Pfaden gehört nicht in das Gespräch eines Clients.
3. **Die Antwort läuft in einem Thread** (`anyio.to_thread`): sie blockiert
   Sekunden bis Minuten, und der Server soll derweil Pings beantworten.

**stdout gehört dem Protokoll.** Das SDK biegt Dateideskriptor 1 während des
Betriebs selbst auf stderr um; ein `print` im App-Pfad zerschießt also keine
Nachricht. Geloggt wird trotzdem nur in die Datei: was ein Client von stderr
mitliest, landet je nach Client im Log seines Nutzers.

**Nicht gebaut: ein Wiki-Werkzeug.** `WikiLookup.snippets` sucht Stichworte in
einer *Frage* (spaCy); ein Client würde einen *Titel* übergeben. Das wäre ein
zweiter Abrufweg mit eigener Guard-Prüfung vor dem Netz und eigener Filterung —
ein eigenes Ticket, kein Teil des Wrappers.

## API

### OpenAI-Kompatibilität: worauf zu achten ist
- **`model` = Persona**, nicht LLM. `/v1/models` listet Personas; das echte Modell
  bleibt Serversache (`core.model_name`).
- **`api.openai_compatible.api_key` gilt für alle Endpunkte außer `/health`**
  — also `/v1` und seit #93 auch `/healthz`. Der Name sagt nur, wo die
  Option steht. Vorher hing `require_access` allein am
  `/v1`-Router, während das damalige `/ask` auf demselben Port dieselbe
  Fähigkeit ohne Schlüssel und ohne Rate-Limit anbot. Die Regel liegt in
  `check_api_access`, die Fehler*form* bleibt pro Router verschieden (`/v1`:
  OpenAI, `/healthz`: FastAPI). Ein neuer Endpunkt, der ein LLM anspricht,
  gehört dort mit dran.
- **Über HTTP gibt es genau einen Frage-Weg: `/v1`.** `POST /ask` ist mit 4.0
  gegangen — es konnte nichts, was `/v1/chat/completions` nicht kann, und war
  der zweite Ort, an dem Schlüssel und Limit stimmen mussten (die Lücke aus
  #93). Der Einzelfrage-Weg dahinter, `AiApiProvider.answer()`, bleibt: Mail
  und MCP gehen hindurch. Ein neuer Frage-Endpunkt wäre wieder ein zweiter
  Weg; erst fragen, ob `/v1` es nicht schon kann.
- **Fehler-Bodies müssen `{"error": {...}}` auf oberster Ebene haben.** FastAPIs
  `HTTPException(detail=…)` erzeugt `{"detail": {"error": …}}` — eine Ebene zu tief,
  das offizielle openai-SDK findet die Felder dann nicht. Deshalb eigene
  `OpenAIError` + Exception-Handler (`api/openai_compat.py`), und
  `RequestValidationError` wird unter `/v1` auf 400 + OpenAI-Form gemappt (alles
  außerhalb von `/v1` behält FastAPIs Standardform).
- **`temperature`/`top_p`/`max_tokens` werden angenommen und ignoriert** — Sampling
  gehört zur Persona, sonst kann jeder Aufrufer den Charakter plattmachen.
- **Client-History wird durchgereicht**, Karl/Heuristik greifen hier nicht
  (OpenAI-Semantik: der Client besitzt sein Kontextfenster).
- Verifikation gegen das echte SDK: `pip install openai`, dann `base_url` auf
  `http://127.0.0.1:8013/v1` zeigen. Bewusst **keine** Dependency im Projekt.

Dieselben Deep-Checks gibt es auch ohne laufenden Server: `python -m yulyen_ai --doctor`.
