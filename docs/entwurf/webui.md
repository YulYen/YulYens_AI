# WebUI und Gradio-Stolperfallen

Modulschnitt (#56), Sitzungszustand im `gr.State`, und die Gradio-Fallen: Dataframe, `messages`-Format, `js=`, Button-Updates, Links, `cancels`, Kill-Switch.

### Ein Modul bekommt eine Regel, nicht hundert Zeilen (#56)

`web_ui.py` ist von 2440 auf 1438 Zeilen geschrumpft — die Zahl ist aber nicht
das Kriterium, und wer sie zum Kriterium macht, baut den Schaden ein, den #56
vermeiden wollte. **Gemessen** vor dem zweiten Durchgang: die sauberen Nähte
waren die *kleinen* Blöcke (Gast: 69 Zeilen, 2 WebUI-Felder), die Masse lag in
den Blöcken mit der stärksten Kopplung (Navigation: 264 Zeilen, **11** Felder).
Ein mechanischer „fünf Controller"-Schnitt hätte fünf Module mit sechs bis elf
Konstruktor-Argumenten ergeben, die weiter ins WebUI zurückrufen: mehr Dateien,
dieselbe Kopplung, plus eine Indirektion.

Der Test ist deshalb: **besitzt das Modul eine Regel?** `history_access.py`
besitzt „jeder Zugriff trägt `user`". `webui_chat.py` besitzt den
Stream-Lebenszyklus (Button-Updates im selben Yield, genau ein
`record_conversation`, Kill-Switch über Identität). `webui_features.py` besitzt
„welche Funktion ist verfügbar — und warum nicht". Gast und Self-Talk
besitzen keine und bleiben deshalb, wo sie sind; sie zu verschieben wäre
Kosmetik, die sich als Fortschritt ausgibt.

**Nachtrag 2026-11-11 (#97): Ask-All ist umgezogen — weil sich die Antwort auf
die Frage geändert hat, nicht die Zeilenzahl.** Als dieser Abschnitt entstand,
besaßen die Ask-All-Handler keine Regel. Seither sind vier dazugekommen, jede
einmal als Fehler passiert: der Guard vor dem Abruf (#88), der Kill-Switch,
den der Broadcast nur liest (#27), das Fazit als Zugabe, die die Runde nicht
mitnehmen darf, und Hinweis samt Quellen in jedem Yield (#32a). Sie stehen
jetzt im Kopf von `ui/webui_ask_all.py`. Bewusst **nicht** mitgezogen:
`_on_show_ask_all` — das ist Navigation und gehört zu den anderen
`_on_show_…`-Handlern. Und bewusst bei diesem einen Schnitt geblieben: was in
`web_ui.py` jetzt noch steht (Navigation, Verlauf, Gast, Self-Talk, Laden), ist
genau die stark gekoppelte Masse, vor der der Absatz oben warnt.

**Nachtrag 2026-12-27 (#111): der AI-Dialog ist aus demselben Grund umgezogen.**
Seit er keine Obergrenze hat und trotzdem sofort anhaltbar sein muss, besitzt er
eine Regel; sie steht im Kopf von `ui/webui_self_talk.py`. Der Gast bleibt.

Beim Umzug ist die zweite Falle von unten prompt wieder aufgetreten: ein
Testhelfer setzte `web_ui.features = replace(…, broadcast_parallel=False)`
*nach* dem Bauen, der Controller hatte den Schalter da schon. Zwei Tests liefen
still durch den parallelen Weg und fielen erst an der Ausgabe auf.

Zwei Dinge, die beim Schneiden wehtaten:

1. **Keine delegierenden Wrapper.** Der bequeme Weg ist, `WebUI.respond_streaming`
   als Einzeiler stehenzulassen, der auf `self.chat` zeigt — dann müssen die
   Aufrufer nicht angefasst werden. Zwei Namen für eine Sache laufen aber
   auseinander, genau wie `KNOWN_TOP_LEVEL_KEYS` neben den pydantic-Modellen
   (#66). Die Aufrufer zeigen direkt auf `ui.chat.…`.
2. **Ein weitergereichter Wert ist nicht mehr nachträglich zu drehen.** `_t` war
   ein Feld am WebUI; ein Test tauschte es *nach* dem Bauen aus, und das ging
   gut, solange alle Leser dasselbe Feld lasen. Sobald es an den Controller
   weitergegeben wird, liest der still den alten Wert. Aufgefallen an einem
   Test, hätte aber genauso eine Config-Option treffen können. **Was
   weitergereicht wird, kommt beim Bauen herein** — bei Tests also über die
   Config, wie im Betrieb auch.

Und der Grund, warum der Browser-Rauchtest existiert: er hat in dieser Runde
den einen echten Fund gemacht. In-process waren 1154 Tests grün, während der
Patch-Zielpfad `ui.web_ui.module_available` ins Leere zeigte.

### Die Startseite beantwortet eine Frage (#68, 2026-12-27)

„Mit wem willst du reden?" Vorher standen Personas, Gast, Self-Talk, Ask-All,
Upload und Modellwahl gleichrangig nebeneinander, der einzige farbige Knopf war
„Frage an alle", und auf dem Handy war die Seite 2944 px hoch (jetzt knapp
1300). Jetzt gibt es drei Ränge, und **eine neue Funktion bekommt einen davon,
keinen vierten**:

1. **Große Karte** — nur Personas des Ensembles.
2. **Flache Zeile** (`_compact_card`) — was mehrere Personas oder den Verlauf
   betrifft.
3. **Zugeklappt unter „Mehr"** — was man beim ersten Besuch nicht braucht: Gast
   und Modellwahl. Ein Test hält das fest (`test_web_ui_wiring.py`).

Die Akzentfarbe steht in `ui/webui_style.py` (`ACCENT`), nirgends sonst; das
CSS nennt nur Gradios Variablen, auch das prüft ein Test. Petrol, weil es zu
den warmen Porträts einen ruhigen Gegenpol bildet und sich vom Rot von „Stop"
und „Löschen" absetzt. Gefüllte Knöpfe nehmen Stufe 700 statt Gradios 500: weiß
auf Petrol 500 hat nur rund 2,5:1 Kontrast.

Zwei Gradio-Fallen dabei: `theme=` wirkt wie `js=` nur an `launch()`, und
`elem_classes` einer `gr.Group` landet auf **zwei** verschachtelten Elementen —
ein Rahmen steht sonst doppelt.

### Die Unterseiten: ein Rückweg, und die Eingabe bleibt im Bild (#111, 2026-12-27)

Vorher war das Porträt so groß, dass man für die Eingabe scrollen musste, und
der Rückweg hieß „Neue Unterhaltung" und stand je nach Seite woanders. Die
Regeln seither:

- **Ein Rückweg** (`back_btn`, oben links) für alle Seiten. Er bricht deshalb
  auch **alle** Streams ab; ein neuer streamender Handler gehört in seine
  `cancels`-Liste, ein Test zählt nach.
- **Die Höhe des Chats rechnet das CSS** (`--chat-height`: Fenster minus
  `--chat-around`). Wer über oder unter dem Chat etwas dauerhaft einbaut, zieht
  `--chat-around` nach; der Browser-Test prüft beide Fenstergrößen.
- **Knöpfe zur letzten Antwort erscheinen mit der Antwort**
  (`answer_tool_updates`), Verlauf-Knöpfe erwachen mit der Auswahl. Ein Knopf,
  der nur eine Fehlermeldung auslösen kann, ist nicht da oder gesperrt.
- **Unterseiten sind `gr.Column`, nicht `gr.Group`** — die Group legt eine graue
  Fläche unter alles und klebt die Felder aneinander.
- **Die Rückfrage zum Löschen gehört zur Auswahl.** Mit jeder neuen Auswahl
  verschwindet sie, sonst gälte ein „Ja" für ein anderes Gespräch.

Sechs Gradio-Fallen dabei (gemessen auf 6.34):

- **Gradio nimmt den `value` aus einem ausgelieferten Update heraus**
  (`postprocess_update_dict` ruft `pop`). Wer dasselbe Dict ein zweites Mal
  schickt, schickt es ohne Text. Und von zwei Updates, die im selben Moment
  ankommen, verschluckt der Browser manchmal eines: die Statuszeile blieb bei
  sehr schnellen Antworten in 2 von 3 Läufen leer. `with_controls` nennt im
  Schluss-Yield deshalb den vollen Stand, als Kopie (`_settle`).
- **Je Handler läuft sonst nur ein Aufruf, über alle Browser hinweg**
  (`default_concurrency_limit=1`). Ein AI-Dialog ohne Ende sperrte jeden anderen
  aus: der zweite Browser zeigte nach vier Sekunden null Beiträge. Deshalb dort
  `concurrency_limit=None`.
- **Der Papierkorb im Chatbot lässt sich nicht abschalten**, nur per CSS
  ausblenden. Er leert allein die Anzeige, das Modell weiß weiter alles.
- **`.change` feuert auch, wenn ein Handler den Wert setzt, `.input` nur beim
  Nutzer.** Nach dem Löschen räumte die Suche sonst die Meldung wieder ab.
- **`.gradio-container` hat `overflow: hidden`**, und das macht jedes
  `position: sticky` darin wirkungslos. `clip` nicht.
- **Eine `gr.Column` als Ausgabe eines Streams** bekommt einen pulsierenden
  Rahmen um die ganze Seite; `show_progress="hidden"` nimmt ihn weg.

### Warten, Ausfall, Anhalten (#112, 2026-12-28)

Diese Zustände sieht nur, wer ein langsames oder totes Modell hat; mit dem
Dummy-Backend fielen sie nie auf. Wer die WebUI prüft, bremst es deshalb einmal
um ein paar Sekunden und lässt es einmal werfen.

- **Bis zum ersten Wort steht „…" im Chat** (`waiting_bubble`). Es hängt an den
  Yields, die es ohnehin gibt. Ein eigener Yield direkt dahinter käme im selben
  Moment an, und der Browser verschluckt dann einen von beiden, womöglich den
  mit dem Stop-Knopf.
- **Ein Ausfall ist keine Antwort.** `stream()` liefert ihn als englischen Text,
  und daran hängen API, Mail und Lab. Die WebUI übersetzt nur die Anzeige
  (`readable_reply`) und hält den Text aus Prompt und Ablage heraus. Der Verlauf
  endet dann mit der Frage, und „Nochmal" stellt sie erneut.
- **„Stop" bei „Frage an alle" wartet auf kein Token.** Der parallele Broadcast
  sieht alle 0,1 s nach dem Kill-Switch und gibt den Workern danach zusammen
  0,2 s. Vorher hätte er bis zu fünf Sekunden *je Persona* auf sie gewartet.
- **Alle anderen Streams gehen durch `core/stoppable.iter_until_stopped`
  (#113, 2026-12-30):** Einzelchat, Briefing, AI-Dialog und Ask-All-Fazit. Ein
  Thread zieht die Token, der Aufrufer sieht alle 0,1 s nach dem Schalter. Wer
  einen neuen streamenden Weg baut, nimmt ihn, statt den Schalter in der
  Token-Schleife zu prüfen; dort ist er taub, bis das erste Token kommt.
  - **Der Thread läuft nie voraus.** Mit einem Puffer stünde
    `SelfTalkRunner.finished` schon auf „fertig", während der Nutzer beim
    dritten Wort anhält.
  - **Der alte Lauf hängt noch am selben Streamer.** Bei „Frage an alle" bekommt
    jede Frage frische, im Einzelchat nicht. Das geht gut, weil der Guard den
    Eingang am Anfang des Streams prüft, der Moderator je Stream entsteht und ein
    geschlossener Stream keine Kennzahlen setzt. Wer Zustand an den Streamer
    hängt, den `stream()` am Ende schreibt, prüft das neu.
  - **Ollama merkt den Stop erst mit den ersten Worten.** Einen Iterator, der
    gerade wartet, kann niemand von außen schließen. Bis dahin steht eine neue
    Frage womöglich dahinter an, bei `think: true` das ganze Denken lang.
- **„Stop" vor dem ersten Wort ist keine Antwort.** Im Chat steht
  „…[abgebrochen]", in Prompt und Ablage nichts — wie beim Ausfall.
- **Gradio steckt jedes `gr.Image` in einen Knopf.** Auf der Startseite wählt er
  deshalb die Persona (`.select`) und heißt wie sie (`alt_text`). Die kleinen
  Porträts tun nichts: `visibility: hidden` am Knopf und `visible` am Bild nimmt
  sie aus der Tab-Folge, ohne sie auszublenden.
- **Der Cursor springt per `js=` ins Eingabefeld**, und nur mit Maus: auf dem
  Handy klappte sonst ungefragt die Tastatur auf.

### Sitzungszustand gehört in den `gr.State`, nicht ans WebUI-Objekt
Die `WebUI` ist ein **Singleton der AppFactory** und bedient alle Browser
gleichzeitig. Persona, Streamer, die beiden Kill-Switches und der
Self-Talk-Runner hingen anfangs am Objekt — zwei parallele Sitzungen teilten sie
sich also. Belegt im Browser: A wählt LEAH, B danach DORIS, A fragt → die
Nachricht landet in **DORIS'** Gespräch, LEAHs bleibt leer.

Sie liegen deshalb in `SessionContext` (`ui/session.py`) und reisen als
`gr.State` durch die Handler — als **erster** Parameter, passend zur
`inputs=`-Reihenfolge. Gradio legt pro Browser-Sitzung eine eigene Kopie des
Default-Werts an (`SessionState.__getitem__` in `gradio/state_holder.py` macht
einmalig ein `deepcopy` und merkt sie sich), deshalb genügt es, das Objekt
durchzureichen und **in-place** zu ändern; als Output zurück muss es nicht.
Konsequenzen fürs Weiterbauen:

- **Neuer sitzungsabhängiger Zustand gehört in `SessionContext`**, nie an `self`.
  Am WebUI-Objekt bleibt nur, was für alle gleich ist (Config-Flags, Auth, Texte).
- Der Default-Wert muss `deepcopy`-fähig sein — ein Streamer im Default würde die
  Trennung still wieder aufheben.
- Auslieferungsdateien (WAV, Markdown) hängen aus demselben Grund an der
  Sitzung (`SessionContext.tmp_files`): sonst räumt ein Download im einen Browser
  die Datei eines anderen weg. Beim nächsten Mal wird die vorherige Datei
  derselben Art gelöscht, das Verzeichnis räumt ein `atexit`-Handler ab.
  **Nur die Originale:** Gradio kopiert Ausgabedateien in seinen eigenen Cache
  (`blocks.py` → `processing_utils.move_files_to_cache`) und liefert von dort
  aus. Gut, denn das Löschen kann keinen laufenden Abruf zerreißen — aber die
  zweite Kopie verwaltet Gradio, nicht wir.

### ⚠️ Die Konsolenwarnung „Too many arguments provided for the endpoint" ist normal
Sie kommt aus Gradios **Frontend**
(`_frontend_code/client/src/helpers/api_info.ts`) und vergleicht die Zahl der
gesendeten Werte mit `api_info.parameters`. `gr.State` hat `skip_api = True` und
steht dort nicht drin — **jedes Event mit einem State als Input warnt**, ohne
dass etwas kaputt wäre. Nicht suchen, nicht "reparieren".

### ⚠️ Stolperfalle: gr.Dataframe kann kein Streaming (gemessen auf Gradio 4.44)
Die Dataframe-Komponente **verlor Updates aus Generator-Handlern** — das Frontend
fror nach den ersten Yields ein (galt für `gr.update` wie Rohwerte, `str` wie
`markdown`-datatype; per Minimal-Repro bestätigt). Zusätzlich: fester 500px-Scroll-
Viewport und eine virtualisierte Tabelle, deren Mess-Klon-Zeilen DOM-Selektoren in
Browser-Tests verfälschen. **Für live wachsende Ausgaben `gr.Markdown` (Voll-Ersatz
pro Yield) oder `gr.Chatbot` verwenden** — so macht es die Ask-All-Ansicht.

**Unter Gradio 5 ist das nicht nachgemessen.** Der Befund stammt aus der
4.44-Zeit; die Komponente kommt im Code nicht mehr vor, es gab also keinen
Anlass. Wer sie einführen will, misst neu — und schreibt das Ergebnis hierher.
Der frühere `pydantic==2.9.2`-Pin (bool-Schemas ab 2.10 ließen `gradio_client`
1.3 abstürzen) ist mit #61 **entfallen**.

### ⚠️ Der Chat läuft im `messages`-Format — und was zurückkommt, ist anders
Seit #61a ist eine Anzeige-Zeile *eine* Nachricht (`{"role", "content"}`); das
Paarformat ist in Gradio 6 ersatzlos weg. Zwei Dinge, die dabei teuer waren:

1. **`content` kommt als Liste zurück, nicht als String.** Wir hängen
   `{"role": "assistant", "content": "Text"}` an; Gradio reicht die Zeile als
   `{"role": …, "metadata": None, "content": [{"type": "text", "text": …}]}`
   zurück. Mit `str()` wird daraus `"[{'text': …}]"`. **Jeder Verbraucher liest
   den Text durch `webui_format.bubble_text`** — beide Formen stehen im selben
   Verlauf nebeneinander (frisch angehängte Zeilen sind noch Strings).
2. **`evt.index` ist flach**, kein `[row, col]` — das betraf den Daumen
   (`.like()`), der mit 4.0 gegangen ist. Wer wieder ein Event mit Index an den
   Chatbot hängt: ein nicht deutbarer Index wird **verworfen statt geraten**.

### ⚠️ Zwei Skripte, zwei Formen — und die Verwechslung ist stumm (#69/#61a)
Der Theme-Umschalter hat zwei Teile, und Gradio 6 will sie **unterschiedlich**:

| Teil | wohin | Form |
|---|---|---|
| Laden (Wahl wiederherstellen) | `demo.launch(js=…)` | **reiner Anweisungsblock** |
| Klick (umschalten) | `Button.click(js=…)` | Pfeilfunktion `() => {…}` |

`gr.Blocks(js=…)` gibt es nicht mehr — Gradio warnt zwar, aber `demo.js` bleibt
`None`. Und `launch(js=…)` **ignoriert eine Pfeilfunktion stillschweigend**: im
Browser gemessen lief der Rumpf null Mal, als nackter Block einmal. Beides
zusammen hätte den Umschalter still um seine Persistenz gebracht — sichtbar
erst als „das Theme vergisst sich beim Neuladen".

### ⚠️ Stolperfalle: Button-Updates nie als eigenes Event vor den Stream hängen
Der naheliegende Weg für „Senden ⇄ Stop tauschen" ist ein kleines Event vor dem
Stream-Handler (`btn.click(toggle).then(stream)`). **Kostet ~3,5 s bis zum ersten
Token** — das gequeuete `.then()` startet erst nach einem vollen Roundtrip des
ersten Events. Stattdessen die Button-Updates **in denselben Yields** des
Stream-Generators mitschicken (`ChatController.with_controls`, #35): Stop erscheint
dann nach 0,16 s. Achtung beim Schluss-Yield: für `gr.State` müssen die echten
Werte erneut mitgeschickt werden, `gr.update()` würde den Update-Marker als
Zustand speichern.

Verwandt: **`cancels` kann nur gequeuete Events abbrechen.** Zeigt die Liste auf
ein `queue=False`-Event (z. B. das letzte Glied einer `.then()`-Kette), verweigert
Gradio den Start der App komplett mit „Queue needs to be enabled!".

### ⚠️ Ein Link ist ein Reload, und ein Reload ist eine neue Sitzung (#69)
Der Theme-Umschalter waren zwei `<a href="?__theme=…">`. Ein Klick navigierte,
also lud die Seite neu, also bekam Gradio einen neuen `session_hash` — und
damit war **jeder** `gr.State` neu initialisiert: Persona, Streamer,
`conversation_state`, Gast. Im Browser nachgestellt: getippter, noch nicht
abgeschickter Text weg, zurück auf der Startseite. Beim Entwurf von #36 stand
das als „der Reload ist der Preis" im Code; der Preis war aber nie kosmetisch.

Dark-Mode ist im ausgelieferten Gradio-Bundle nichts als die Klasse `dark` am
`<body>` (Funktion `Ue` in `templates/frontend/assets/Index-*.js`). Der
Umschalter setzt sie jetzt selbst: ein `gr.Button` mit `fn=None` + `js=` —
für Gradio heißt das `backend_fn: false`, also **kein Request**. Die Wahl liegt
im `localStorage`, wiederhergestellt über `gr.Blocks(js=…)`.

Zwei Dinge, die beim Bauen wehtaten:
- Die Wiederherstellung muss **nach** Gradios eigener Initialisierung laufen
  (`Je()` liest `?__theme` bzw. `prefers-color-scheme`), sonst flackert es oder
  Gradio gewinnt — daher der `setTimeout(…, 0)`.
- Beide Skripte sind **je für sich vollständig**. Hinge der Klick am Lade-Skript,
  wäre ein früher Klick stumm wirkungslos.

Merksatz fürs Weiterbauen: alles, was rein clientseitig ist (Theme, Fokus,
Scrollen), gehört in `js=` — eine Navigation kostet die ganze Sitzung.

### ⚠️ Stolperfalle: Gradio `cancels` schließt Generatoren nicht (gemessen auf 4.44)
`cancels=[...]` bricht nur den **asyncio-Task** ab (`task.cancel()` in
`gradio/utils.py`); `reset_iterators` löscht bloß die Referenz — das `finally`
eines laufenden Generator-Handlers wird **nicht zuverlässig ausgeführt**, im
Backend gestartete Arbeit (LLM-Streams, Threads) läuft weiter (live gemessen:
Streams liefen nach Cancel komplett durch). **Lösung im Projekt:** expliziter
Kill-Switch — `SessionContext.ask_all_stop` (`threading.Event`) wird vom Reset-Handler
(eigenes, zuverlässig laufendes Gradio-Event) gesetzt und stoppt die
Broadcast-Worker direkt (`stop_event`-Parameter von `iter_broadcast_events_parallel`).
Für neue streamende Handler dasselbe Muster verwenden, nicht auf `cancels` bauen —
für einen einzelnen Stream ist es `iter_until_stopped` (#113).

### ⚠️ Ein Aufgerufener fasst den Kill-Switch seines Aufrufers nicht an (#27)

`iter_broadcast_events_parallel` nimmt ein `stop_event` entgegen und benutzte
**genau dieses Objekt** als sein eigenes Abschaltsignal — inklusive `stop.set()`
im `finally`, das auch beim **normalen** Ende läuft. Für den Aufrufer war
„fertig" damit nicht mehr von „abgebrochen" zu unterscheiden.

Der Schaden lag nicht im Broadcast, sondern beim nächsten, der das Event lesen
wollte: das Ask-All-Fazit (#27) läuft hinter `if not stop.is_set()` und wurde in
der ausgelieferten Konfiguration (`broadcast_parallel: true`) deshalb **nie**
erreicht. Das Häkchen tat nichts, ohne Fehler, ohne Logzeile — nur der
sequenzielle Fallback funktionierte. Seit dieser Runde hat der Generator ein
eigenes `shutdown`-Event; `stop_event` wird nur noch **gelesen**, und
`test_a_finished_broadcast_leaves_the_callers_kill_switch_alone` nagelt das
fest.

**Die teurere Hälfte ist, warum kein Test das gesehen hat.** Es gab einen, der
genau diese Funktion prüfte — er stellte den Broadcast aber als Generator-Attrappe
nach, und die fasste das Event nicht an. Der Test war grün gegen ein Verhalten,
das es nicht gibt. Dieselbe Klasse wie die stille Richtung bei den Doubles (#67),
nur eine Ebene höher: **wo eine Attrappe die Nebenwirkung wegnimmt, um die es
geht, prüft der Test seine eigene Attrappe.** Für einen Zusammenbau, dessen
Korrektheit an einer Nebenwirkung hängt, gehört mindestens ein Test gegen das
**echte** Gegenstück — hier
`test_the_verdict_runs_after_the_real_parallel_broadcast`, der den wirklichen
Parallel-Broadcast fährt und nur das Fazit selbst mockt.

Und ein Nachspann darf den Hauptgang nicht mitnehmen: die Fazit-Phase liegt in
einem `try`, weil sonst eine Ausnahme darin den Schluss-Yield überspringt — die
Eingabe bliebe gesperrt und die vier Antworten wären für einen Fehler in der
Zugabe verloren.

### ⚠️ Ein laufender Stream bindet seinen Streamer am Anfang (#87)

`stream_reply` las `session.streamer` am Ende noch einmal, um aufzuzeichnen.
Die Sitzung kann bis dahin weitergezogen sein: „Neues Gespräch" setzt den
Kill-Switch, der alte Generator bemerkte ihn aber erst beim nächsten Token —
und bis das erste Token kommt, vergehen Sekunden (seit #113 sind es höchstens
0,1 s, die Regel gilt weiter). Wählte der Nutzer in der
Zeit eine andere Persona, schrieb der alte Stream Frage und Teilantwort in
deren frisch angelegtes Gespräch. Der Streamer wird deshalb einmal gebunden
und bis zum Schluss benutzt; dieselbe Überlegung wie beim Kill-Switch, der
über Identität geprüft wird.

### Gradios Telemetrie ist aus (2026-11-13)

`build_ui` baut `gr.Blocks(analytics_enabled=False)`. Ohne das startet Gradio
6.31 zwei **nicht-daemonische** Threads: einen Versionscheck gegen
`api.gradio.app` und eine Analytics-Meldung über die
`huggingface_hub`-Telemetrie. Zwei Gründe, das abzuschalten:

- Ein lokal laufendes System ohne Cloud-Zwang meldet sich nicht bei jedem
  Start nach außen.
- Die Threads halten den Prozess am Leben. Auf einem Rechner mit kaputtem IPv6
  stand die Meldung „Anmeldung nicht benutzbar" nach 3 s da, der Prozess endete
  aber erst nach über zwei Minuten —
  `test_an_unusable_login_stops_the_start_readably[local-ohne-nutzer]` lief in
  den Timeout. In der Sandbox und in der CI fällt das nicht auf, dort antwortet
  das Netz oder lehnt sofort ab.

Am Konstruktor und nicht über `GRADIO_ANALYTICS_ENABLED`, damit es nicht von
der Umgebung des Prozesses abhängt. `tests/test_web_ui_wiring.py` hält es fest.
