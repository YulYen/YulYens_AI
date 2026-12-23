# Werkzeuge, CI und Pinning

Code-Stil, mypy-Abbruch, import-linter, `make check`, CI-Jobs, Versions-Pins, Audit-Job und die PATH-Shadowing-Falle in allen Fassungen.

## Code-Stil

Black und Ruff, konfiguriert in `pyproject.toml`; `make format` ist Black,
`make fix` Ruff mit `--fix`. Keine Docstrings für einfache Methoden, kurze
Inline-Kommentare nur wenn nötig.

### ⚠️ Ein Prüfer, der abbricht, meldet *weniger* Fehler — nicht keine

mypy lief lange über drei Module. Ein Lauf über `src/yulyen_ai/ui` meldete genau **einen**
Fehler, und zwar diesen: „Source file found twice under different module names",
mit dem Zusatz `errors prevented further checking`. Die Zahl 1 war kein
Qualitätsurteil, sondern ein **Abbruch** — nach der ersten Meldung hat mypy
aufgehört zu schauen. Tatsächlich waren es 46.

Ursache ist `mypy_path = "src"` in Kombination mit den Importen des Projekts
(`from ui.session import …`): `src/yulyen_ai/ui/webui_format.py` ist damit auf zwei Wegen
erreichbar, als `webui_format` und als `ui.webui_format`. mypy weigert sich
dann weiterzuarbeiten. `explicit_package_bases = true` sagt ihm, wo die
Paketwurzel liegt.

**Die Lehre ist allgemeiner als mypy:** eine niedrige Fehlerzahl kann bedeuten,
dass wenig kaputt ist — oder dass wenig geprüft wurde. Dieselbe Klasse wie der
immer-rote Audit-Job (#61), nur andersherum: dort war die Farbe wertlos, weil
sie sich nie änderte, hier war die Zahl wertlos, weil sie nicht zu Ende gezählt
wurde. Wer ein Prüfwerkzeug einhängt, sieht **einmal** nach, wie viele Dateien
es tatsächlich angefasst hat (`checked N source files`).

**`--platform win32` ist kein Luxus.** mypy wertet `if sys.platform == "win32"`
statisch aus: auf dem Linux-Runner ist der `winsound`-Zweig toter Code und wird
nie geprüft. Bei einem Windows-primären Projekt ist das die falsche Richtung —
die Tests haben seit #45 eine Windows-Matrix, die Typprüfung hatte keine. Der
zweite Lauf braucht keinen Windows-Runner, nur die Annahme, und hat sofort einen
Befund geliefert, den der Linux-Lauf nie sehen konnte (typeshed gibt
`SND_FILENAME` als `Literal[131072]`, das folgende `|=` macht ein `int` daraus).

Was dabei **nicht** passieren darf: eine Prüfung abschalten, damit die Zahl
sinkt. Alle 55 Befunde sind behoben, nicht stummgeschaltet; wo ein `Any` steht
(`WebUI.texts`), steht die Begründung daneben — ein `Any` ohne Grund ist ein
Stummschalter, genau wie ein Allowlist-Eintrag ohne Grund. Der `cast` im
Mail-Adapter ist mit mypy 1.20 entfallen: typeshed kennt die Überladung von
`message_from_bytes(..., policy=default)` inzwischen selbst, und
`warn_redundant_casts` hat das gemeldet — eine Begründung, die der Prüfer
überholt, gehört raus wie ein erledigter Allowlist-Eintrag.

### Schichten sind ein Vertrag, keine Absichtserklärung (import-linter)

CLAUDE.md sagt seit langem in Prosa, was wohin gehört. Ein Import, der das
verletzt, fällt trotzdem niemandem auf — er funktioniert ja. `lint-imports`
(Verträge in `pyproject.toml` unter `[tool.importlinter]`) macht daraus einen
roten Job, der den konkreten Pfad nennt, inklusive der indirekten:
`wiki.lookup -> security.tinyguard -> ui.session`.

Fünf Verträge, jeder mit einem Grund:

| Vertrag | Warum |
|---|---|
| Der Guard hängt an nichts außer der Config | Er wird von Wiki, RSS, Streamer und API gerufen. Eine Regel, die ihren Aufrufer kennt, ist keine Regel mehr |
| Die Konfiguration kennt niemanden | Sonst wird jeder Start eine Frage der Import-Reihenfolge |
| Oberflächen liegen oben | Drei benannte Ausnahmen: die AppFactory *baut* UI, WebUI und API-Provider |
| Wiki weiß nichts von RSS (und umgekehrt) | Zwei Kontextquellen; sonst wandert die Guard-Regel der einen in die andere und gilt bald nur halb |

**Bewusst `forbidden`-Verträge statt strenger Schichtung.** Die echten
Aufwärts-Abhängigkeiten sind damit *benannte* Ausnahmen mit Begründung
(`core.factory -> ui.web_ui` und zwei weitere), statt die Schichtung unmöglich
zu machen. Der Wert liegt genau darin: eine **vierte** solche Abhängigkeit fällt
auf, statt sich stillschweigend anzuschließen.

Zwei Dinge, die beim Einbau aufgefallen sind:

1. **Der Linter sieht, was `grep` nicht sieht.** Beim ersten Lauf fand er zwei
   Importe, die in keiner Dateikopf-Suche auftauchen: **verzögerte Importe
   innerhalb von Funktionen** (`security.tinyguard` holt sich lazy die
   Config-Texte, `core.factory` den One-Shot-Provider). Beide sind legitim und
   im Code begründet — aber ein Vertrag, der nur die Dateiköpfe kennt, hätte
   sie nie gesehen.
2. **Eine Mutationsprobe, die nicht greift, sieht aus wie ein blindes Gate.**
   Mein erster Versuch, einen verbotenen Import einzuschleusen, blieb grün — ich
   hätte fast auf „der Linter prüft gar nichts" geschlossen. Tatsächlich hatte
   mein `replace` die Importzeile nicht getroffen, die Mutation war nie im
   Code. **Vor dem Schluss „das Gate ist blind" also nachsehen, ob die Mutation
   überhaupt drinsteht.** Richtig eingesetzt schlug der Vertrag sofort an.

### Das Paket wird nur editierbar installiert (#44)

Seit 2026-11-26 liegt alles unter `src/yulyen_ai/`, installiert mit
`pip install -e .`, gestartet mit `python -m yulyen_ai`. Drei Dinge, die beim
nächsten Umbau leicht umfallen:

- **Die Projektwurzel kommt aus `yulyen_ai.paths`**, nie aus
  `Path(__file__).parents[n]`. Beim Umzug zeigte genau diese Zahl in vier
  Modulen still auf `src/` statt auf die Wurzel — Ensembles und Locales wären
  nicht mehr gefunden worden, und erst ein Test hätte es gemerkt, der zufällig
  eine Datei lädt.
- **Kein Wheel.** `config.yaml`, `ensembles/`, `locales/`, `static/` und
  `evals/` liegen neben `src/`. Ein Wheel enthielte sie nicht, und `__file__`
  zeigte in `site-packages`. `paths.checkout_root` prüft das beim Import und
  bricht mit `NotACheckoutError` ab, statt still ins Leere zu zeigen
  (`tests/test_paths.py`). Wer das ändern will, muss die Daten ins Paket
  holen *und* alle cwd-relativen Pfade (`config.yaml`, `logs/`, `data/`) an
  `PROJECT_ROOT` hängen — erst dann ergibt auch ein Konsolenbefehl Sinn.
- **Kein `sys.path`-Griff und kein `PYTHONPATH=src` mehr.** Ein Skript, das
  ohne Installation läuft, verdeckt, ob das Paket installiert ist; so hätte
  ein venv zwei Wahrheiten. Ein neues Skript in `scripts/` importiert
  `yulyen_ai.…` direkt.

Abhängigkeiten und Version stehen weiter in `requirements.txt` und
`src/yulyen_ai/version.py`; `pyproject.toml` liest beide per `dynamic`.
Eine zweite Liste in `[project]` liefe beim nächsten Pin auseinander.

### `make check` — ein Kommando vor dem Push

`make check` fährt `lint` (Black prüfend und Ruff, wie der CI-Job), `lint-imports`,
`types` und `test` nacheinander und stoppt beim ersten Fehler; die Reihenfolge ist nach Laufzeit sortiert, damit das
Billige zuerst fehlschlägt. Bewusst **ohne** `audit` (braucht Netz) und ohne
`test-browser` (braucht einen Browser-Build) — beides läuft getrennt, und ein
Ziel, das ohne Netz fehlschlägt, würde bald umgangen.

### CI-Jobs (`.github/workflows/ci.yml`)
| Job | Was er prüft |
|---|---|
| **Format, lint & Schichten** | `black --check` + `ruff check`, beide als Modul (PATH-Falle unten), dazu `lint-imports` — die Schichtenverträge (siehe unten). Statische Prüfungen, alle in Sekunden |
| **Tests (3 Jobs)** | Volle Suite ohne `ollama`-Marker. Zwei Achsen, **kein** Kreuzprodukt: Ubuntu+Windows auf 3.12 (die versprochene Untergrenze — das Projekt läuft Windows-primär, Pfad-/`winsound`-Probleme fielen auf reinem Linux nie auf, #45) plus Ubuntu auf 3.14 (die neueste ausgereifte Fassung, #64e; 3.15 fehlt noch das onnxruntime-Wheel für Piper). Coverage nur im ersten Job |
| **Typen (mypy)** | `python -m mypy` — blockierend über das **ganze** `src` (Konfiguration in `pyproject.toml`). Dazu ein zweiter Lauf `--platform win32`: mypy wertet `sys.platform` statisch aus, der `winsound`-Zweig wäre auf dem Linux-Runner sonst ungeprüfter toter Code |
| **Tests mit spaCy-Modell** | `de_core_news_lg` per `actions/cache` (versionierter Key), dann gezielt `test_spacy_keywords.py` + `test_wiki.py` — die liefen sonst nur als Skips |

Coverage steht als Zahl in der Job-Summary (kein externer Badge-Dienst, der
Account + Token bräuchte). mypy läuft seit #52 blockierend, seit dieser Runde über das
gesamte `src`; `make types` ist die lokale Kurzform und fährt beide Läufe.

### Pre-commit / Versions-Pinning (wichtig!)
CI (`.github/workflows/ci.yml`) prüft `black --check .` + `ruff check .`. **Black/Ruff
sind in `requirements-dev.txt` gepinnt** (aktuell `black==26.10.1`, `ruff==0.17.3`) —
exakt dieselben Versionen in `.pre-commit-config.yaml`. Eine **abweichende lokale
Black-Version formatiert anders und lässt die CI fehlschlagen.** Daher:

```bash
pip install -r requirements-dev.txt   # gepinnte Tool-Versionen ins venv
pre-commit install                    # Hook aktivieren (einmalig pro Clone)
```

Danach formatiert jeder Commit automatisch mit der CI-Version (Hook läuft isoliert,
unabhängig von sonstigen venv-Versionen). Tool-Versionen nur bewusst und **synchron**
in `requirements-dev.txt` **und** `.pre-commit-config.yaml` ändern.

#### Der Audit-Job ist grün für Bekanntes und rot für Neues (#61)
`scripts/audit_deps.py` (lokal `make audit`) hält `pip-audit` gegen
`audit_allowlist.yaml`. Nacktes `pip-audit` stünde dauerhaft rot: Gradio 5.50
deckelt `pillow<12.0` und `starlette<1.0`, die behobenen Fassungen liegen
darüber und sind innerhalb von 5.x nicht erreichbar. **Ein Job, der immer rot
ist, wird ignoriert** — und entwertet dabei die Farbe der übrigen Jobs mit.
Genau das war der erste Anlauf: `continue-on-error` hält den Workflow grün,
die Kachel am PR bleibt trotzdem rot.

Der Abgleich schlägt in **beide** Richtungen an, wie `known_gap` im
Guard-Korpus: ein Befund, der nicht in der Liste steht, ist rot (er braucht
eine Entscheidung); ein Eintrag, den pip-audit nicht mehr meldet, ist ebenfalls
rot (er ist erledigt und muss raus, sonst trägt die Liste bald Altlasten statt
Beschlüsse). **Wer einen Eintrag ergänzt, schreibt die Begründung dazu und was
ihn auflöst** — ein Eintrag ohne Grund ist ein Stummschalter, und
`test_audit_deps.py` besteht darauf.

**Die Liste altert mit dem Kalender, nicht nur mit dem Code.** Zweimal war sie
voll, ohne dass eine Zeile Code sich geändert hatte: einmal deckelte Gradio 5
`pillow` und `starlette` (weg mit Gradio 6, #61a), einmal die eigene
Python-Untergrenze nach dem EOL von 3.10 (weg mit #79). Ein roter Audit-Job
ohne Codeänderung heißt deshalb zuerst: was deckelt hier? Und wer die
Untergrenze hebt, hebt sie bis dorthin, wo numpy & Co. schon sind — nicht eine
Stufe, sonst ist derselbe Job ein Jahr später wieder rot.

**Und zuerst nachsehen, ob der Deckel noch steht (2026-11-14).** Die
pillow-Gruppe war in zwei Wochen auf 40 Einträge gewachsen, jeder mit
derselben richtigen Begründung (Gradio 6.31 deckelt `pillow<13.0`). Als zwei
weitere Meldungen kamen, war am Vorabend Gradio 6.32 mit `pillow<14.0`
erschienen — ein 41. und 42. Eintrag wäre begründet gewesen und trotzdem
falsch. Vor jedem neuen Eintrag in eine bestehende Gruppe also:
`pip index versions <deckelndes paket>` und dessen `requires_dist` ansehen.
Die Untergrenze `pillow>=13.0.0` steht seitdem selbst in `requirements.txt`,
weil `pip install -r` ein vorhandenes 12.x sonst nicht hebt.

**„Keine behobene Fassung" gilt für das Paket, nicht für den Baum
(2026-12-23).** Für vier Befunde in `orjson` 3.13.0 gab es upstream keinen Fix,
ein Allowlist-Eintrag lag nahe. Gradio hatte die Abhängigkeit aber schon in
6.33.1 gegen `meteorjson` getauscht, einen API-gleichen Fork von Trail of Bits.
Also auch nachsehen, ob das *ziehende* Paket inzwischen ausgewichen ist. Zwei
Dinge bleiben daran hängen: der Fork ist ausdrücklich vorläufig und wird nur
**bis 2027-05-31** gepflegt, danach muss Gradio weitergezogen sein. Und
`pip install -r` entfernt ein verwaistes `orjson` aus einem bestehenden venv
nicht, das macht erst `pip uninstall orjson`.

#### ⚠️ Zweite Fassung derselben Falle: ein Werkzeug als Laufzeit-Abhängigkeit
`gradio` führt **`ruff` als eigene Abhängigkeit** und fordert `>=0.9.3`. Der Pin
`ruff==0.4.10` war damit unerfüllbar — und `pip install` sagt das nicht
deutlich, sondern zieht eine passende Version über den Pin. Lokal lief plötzlich
0.16.1 gegen eine Konfiguration, die für 0.4 geschrieben war, und meldete zehn
Befunde in Dateien, die niemand angefasst hatte.

Merksatz: **wenn ein gepinntes Werkzeug plötzlich anders urteilt, zuerst
`python -m <tool> --version` gegen den Pin halten** — nicht die Meldungen
einzeln erklären wollen. Die Ursache ist die Version, in beiden Fassungen: über
den PATH (unten) oder über die Abhängigkeiten (hier).

#### Opt-in-Pakete haben keinen Pin — und kein Gate, das sie prüft (2026-11-27)

*Seit 4.0 (2026-11-30) ist die Spracheingabe gestrichen; der Abschnitt bleibt,
weil dieselbe Lage für `piper-tts` und `mcp` gilt.*
`piper-tts` und `faster-whisper` stehen in keiner `requirements*.txt`; CI und
Sandbox haben sie nicht, die Tests fälschen sie. Eine Unverträglichkeit *unter*
ihnen fällt deshalb nur auf einem Rechner auf, auf dem sie installiert sind. So
geschehen: PyAV 19 kennt `metadata_errors` nicht mehr, faster-whisper 1.2.1
ruft es auf und deckelt `av` nicht. Das Mikrofon war auf Yuls Kiste drei Wochen
lang kaputt, während jede Prüfung grün war.

Der Deckel steht deshalb **im Installationsbefehl der Doku**
(`pip install faster-whisper "av<19"`, ReadMes, `Features.md`,
`src/yulyen_ai/stt/ReadMe.md`) und der Fehler wird in `stt/whisper_stt.py` in
genau diesen Befehl übersetzt. Weg kann beides, sobald eine faster-whisper-Version
mit PyAV 19 umgehen kann. Merksatz: **nach einem Update der Opt-in-Pakete einmal
von Hand durch den Kanal** — eine Aufnahme, ein Vorlesen.

#### ⚠️ Bekannte Falle: PATH-Shadowing (ist schon mehrfach passiert!)
Black/Ruff **immer als Modul aufrufen**, nie als nacktes Binary:

```bash
python -m black .        # statt: black .
python -m ruff check .   # statt: ruff check .
```

Grund: In Sandboxes/CI-Runnern/Systemen liegt oft ein **anderes Black im
PATH** (z. B. `/root/.local/bin/black`), das das pip-installierte, gepinnte
verdeckt. Black-Versionen formatieren Multiline-Strings verschieden
("hugging" von `gr.HTML("""…""")`) → lokal sieht alles sauber aus, aber
`black --check .` in der CI schlägt fehl. Beim Sprung von 24.4.2 auf 26 (#79)
war genau das Hugging der ganze Diff, zwei Dateien. Seither läuft die Gefahr
andersherum: ein *älteres* Black aus einem nicht aufgefrischten venv macht es
rückgängig. Vor dem Formatieren im Zweifel
`python -m black --version` gegen den Pin in `requirements-dev.txt` prüfen
(`black --version` zeigt ggf. das falsche PATH-Binary!). Das Makefile ruft
bewusst `python -m black`/`python -m ruff` auf.

**Dritte Fassung derselben Falle, gleiche Woche: `pytest`.** Der Makefile rief
Black, Ruff und mypy längst als Modul auf — `pytest` aber nackt. Beim Bau von
`make check` fiel es sofort auf: `ModuleNotFoundError: No module named
'requests'`, während `python -c "import requests"` daneben anstandslos lief. Ein
`pytest` im PATH kann auf einen **anderen Interpreter** zeigen als `python`;
dann fehlen plötzlich Pakete, die installiert sind. Alle Testziele rufen
deshalb jetzt `python -m pytest`.

**Und eine vierte Fassung, die keine PATH-Falle ist, aber dieselbe Form hat:
lokal installiert ≠ in der CI installiert.** Der mypy-Job installierte nur
`requirements-dev.txt`; solange nur `src/yulyen_ai/core` geprüft wurde, genügte das. Mit
dem erweiterten Prüfbereich meldete er 12-mal `import-not-found` statt zu
prüfen — lokal war alles grün, weil hier alles installiert ist. Merksatz: **wer
einen CI-Job ändert, stellt seine Installationsmenge nach, nicht nur sein
Kommando** (ein `python -m venv` und zwei `pip install` reichen).
