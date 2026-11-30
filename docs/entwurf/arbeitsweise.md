# Arbeitsweise, Doku-Pflicht und Sandbox

Wie hier gearbeitet wird und warum: Branches, Doku-Durchsicht, die Ausnahme für Prosa direkt auf `main`, was in der Sandbox fehlt.

## Arbeitsweise: jeder Branch frisch von `main`

**Immer `git fetch origin main` und den neuen Branch von dort abzweigen** — nie
vom Stand des vorherigen Tickets, auch nicht, wenn dessen PR „gleich gemergt
wird". Zwei Zweige, die nacheinander entstehen, hängen sonst beide eine Zeile an
dieselbe Stelle in `backlog_archiv.md` (oben ins Archiv), und der zweite bekommt
einen Konflikt, sobald der erste drin ist. Genau so passiert, deshalb steht es
hier — der Split von Backlog und Archiv (2026-08-06) nimmt dem Fall nichts,
zwei erledigte Tickets hängen weiterhin beide oben in dieselbe Datei:

```bash
git fetch origin main
git checkout -b claude/<thema> origin/main
```

Ist ein PR bereits gemergt, wird er nicht weiterbenutzt — neue Arbeit heißt
neuer Branch von `main`.

## Doku gehört zur Änderung, nicht danach

**Vor dem Commit wird geprüft, was die Änderung an Doku veraltet — nicht auf
Nachfrage.** Der Anlass steht als Test da: `make test` bekam ein `not browser`
dazu, die Doku behielt ihr altes Kommando samt der Zeile „entspricht: make
test". Wer sie kopierte, zog sich Playwright-Tests herein. Aufgefallen ist das
erst, als jemand nachfragte.

Die Durchsicht dauert eine Minute und geht immer gleich:

| Was geändert wurde | Wo es nachgezogen werden muss |
|---|---|
| Makefile-Ziel, Testkommando, Marker | `docs/{de,en}/ReadMe.md`, `CONTRIBUTING.md` |
| Config-Schalter | beide ReadMes (Schalterliste) + `config.yaml`-Kommentar |
| Nutzerseitiges Verhalten | `docs/{de,en}/Features.md` **und** `CHANGELOG.md` unter `## [Unreleased]` |
| Entwurfsentscheidung, Stolperfalle | der passende Bereich in `docs/entwurf/`; eine Zeile in `CLAUDE.md` nur, wenn sie ohne Nachschlagen umfiele (siehe dort, „Wohin neue Regeln gehören") |
| Ticketstand | `backlog.md`; Erledigtes wandert nach `backlog_archiv.md` |
| Abhängigkeits-Pin | `requirements*.txt`-Kommentar; bei Bedarf `.pre-commit-config.yaml` |

**`tests/test_docs_consistency.py` nimmt davon den mechanischen Teil ab:** jedes
`pytest`-Kommando in der lebenden Doku muss eines sein, das der Makefile auch
benutzt, und jedes Makefile-Ziel steht in der Doku oder mit Begründung auf der
Ausnahmeliste. Beides schlägt in beide Richtungen an, wie `known_gap` im
Guard-Korpus.

**Was der Test nicht kann, ist der größere Teil.** Ob ein Absatz noch stimmt,
sagt kein `assert` — nur, ob ein Kommando noch existiert. Die englische Fassung
ist außerdem eine Übersetzung: ändert sich die deutsche, ändert sich beide.

**Datierte Berichte werden nicht nachgezogen.**
Ein Archiv-Eintrag hält fest, was *damals* mit welcher Begründung entschieden
wurde — der Modellwechsel-Bericht vom Juni 2026 (seit 2026-11-26 im Lab) etwa,
warum `ministral-3:8b` und nicht LeoLM 13B, was 8 GB VRAM zulassen. Den Inhalt anzupassen fälscht die Aufzeichnung; ist eine
Aussage überholt, kommt ein datierter Hinweis davor. Der Konsistenztest lässt
solche Aufzeichnungen deshalb ausdrücklich aus (`LIVING_DOCS`).

**Aber ein Bericht ist nicht automatisch erhaltenswert.** Nebenan lag
`framework_update_juni_2026.md` und protokollierte einen Routine-Bump zweier
Patch-Versionen. Das ist ein *Arbeitsprotokoll*, keine Entscheidung: die zwei
Versionen waren überholt, alle vier dort festgehaltenen „bewusst nicht
geändert"-Beschlüsse inzwischen umgekehrt, die einzige dauerhaft nützliche
Zeile stand ohnehin hier — und **verlinkt hat ihn niemand**. Ein Dokument,
dessen sämtliche Aussagen falsch sind und auf das nichts zeigt, ist keine
Aufzeichnung, sondern Altlast; es ist gelöscht. Die Frage vor dem Hinweis
lautet also: hält das hier eine *Entscheidung* fest, oder nur, dass jemand
gearbeitet hat? `modellwechsel` besteht diese Probe (drei lebende Dokumente
verlinken darauf), `framework_update` nicht.

### Ausnahme: Prosa ohne Code darf direkt auf `main`

Eine übersichtliche Änderung, die **keinen Code anfasst** — ein Backlog-Ticket,
eine Zeile Doku, ein korrigierter Tippfehler, derselbe falsche Pfad in vier
Dateien — geht ohne Branch und ohne PR direkt auf `main`. Ein Review-Prozess
für eine Zeile Prosa kostet mehr Aufmerksamkeit, als er einbringt.

**Bis zum 2026-08-25 stand hier „genau eine Datei", und die Zahl war der
falsche Maßstab.** Der Anlass: `feedback_votes.jsonl` war von `logs/` nach
`data/` gezogen, vier beschreibende Dokumente nannten weiter den alten Ort.
Vier Dateien, je eine Zeile, viermal dieselbe Ersetzung — ein Branch, ein PR
und eine Beschreibung für etwas, das ein `grep` in einer Sekunde abnimmt.
Umgekehrt wäre eine **einzelne** Datei, in der ein ganzer Abschnitt neu
geschrieben wird, einen PR wert gewesen. Die Dateizahl war ein Stellvertreter
für „klein", und ein schlechter.

Der Maßstab sind stattdessen zwei Fragen, beide mit Nein zu beantworten:

1. **Ist Code betroffen?** Dann PR — dort sieht man die Änderung als Ganzes,
   und dort laufen Linter, Typen und Tests, bevor sie auf `main` liegt.
   `config.yaml`, Ensemble-YAML und Locale-Dateien zählen als Code: sie ändern
   das Verhalten der laufenden App.
2. **Braucht es einen `CHANGELOG.md`-Eintrag?** Dann merkt es jemand beim
   Betreiben — und was der Betreiber merkt, verdient den Blick von außen.

Sonst gilt: lässt sich die Änderung in *einem* Satz sagen und nachprüfen, geht
sie direkt. Ein Übersetzungspaar (`docs/{de,en}/…`) ist dabei **eine**
Änderung, keine zwei; die beiden Fassungen gehören ohnehin zusammen.

Im Zweifel Branch — die Ausnahme ist für den offensichtlichen Fall gedacht,
nicht für den grenzwertigen.

## Jede Funktion hat einen Status (2026-11-30)

Anlass war die Frage, ob die Codebasis zu groß ist. Die Antwort: der Code nicht
(rund 15 000 Zeilen, Schichten per import-linter geprüft), aber die Breite —
jede Funktion zieht Changelog, `Features.md` auf Deutsch und Englisch, eine
Entwurfsdatei und Regeln hier nach sich, ob sie benutzt wird oder nicht. Seit
September berührten 84 Commits die Doku und 40 den Code. Statt Plugins (YAGNI,
siehe Backlog, „Gestrichen") deshalb ein Status pro Funktion, der festlegt, wie
viel Pflege sie bekommt.

**Der Status steht an genau einer Stelle:** in der Tabelle oben in
`docs/{de,en}/Features.md`. Dort liest ihn auch der Betreiber. Nicht in
`CLAUDE.md`, nicht im Modulkopf — eine Kopie davon veraltet still.

| Status | Pflege |
|---|---|
| ✅ Standard | volle Doku (eigener Abschnitt in `Features.md`, Entwurfsdatei für Entscheidungen), volle Tests, Bruch nur mit MAJOR |
| 🌟 auf dem Weg | wie 😎, plus ein Ticket im Backlog, was bis ✅ fehlt |
| 😎 experimentell | knapper Abschnitt in `Features.md` genügt; Entwurfsdatei nur, wenn eine Entscheidung festzuhalten ist; Changelog nur bei Eintritt, Austritt und Schalteränderung; Änderung oder Wegfall ist MINOR |
| 🤔 auf Bewährung | wie 😎, plus eine Zeile im Backlog-Abschnitt „Auf Bewährung" mit dem, was die Funktion retten würde, und eine Ankündigung im Changelog (`Deprecated`) |
| 🗑️ weg | ausbauen mit allem, was nur ihretwegen existiert; Zeile in „Gestrichen" mit dem **letzten Commit, in dem sie noch steht** — der Weg zurück |

**Was nie weniger wird:** Sicherheitstests. Ein experimenteller Kanal, der
Fremdtext liest oder nach außen sendet (Mail, RSS, MCP), behält seine Guard-,
Absender- und Eigentümer-Tests — „experimentell" heißt „ohne Garantie auf
Bestand", nicht „ohne Schutz". Ebenso bleibt `make check` grün und der Kern
importiert nichts, was oben in der Schichtung liegt.

**Neue Funktionen starten als 😎 mit Default aus**, außer sie gehören erkennbar
zum Kern. Das ist der eigentliche Gewinn: eine Idee wie das Traum-Log (#48)
kann gebaut werden, ohne gleich die volle Doku-Pflicht zu tragen. Bestehende
😎-Funktionen behalten ihren Default — ihn jetzt umzustellen wäre selbst ein
Bruch.

**Entschieden wird beim Taggen**, also wenn Yul „runder Stand" sagt — derselbe
Takt wie die Versionsnummer (siehe [versionierung.md](versionierung.md)). Eine
🤔-Funktion muss mindestens ein Release lang angekündigt gewesen sein; dann
steigt sie zu 😎 auf, bleibt noch eine Runde, oder geht. Faustregel: ist sie
in der Zwischenzeit kaputtgegangen und hat es niemand gemerkt, geht sie.

**Bestehende Tests nicht vorsorglich löschen**, nur weil eine Funktion 😎 ist.
Ein Test kostet erst etwas, wenn sich der Code darunter ändert; dann darf er
schrumpfen.

### Die Terminal-UI bekommt nichts Neues

Sie ist 😎 und bleibt — als praktischer Beweis, dass Oberfläche und Kern
getrennt sind: zwei Oberflächen auf derselben Factory. Genau dafür muss sie
aber nicht alles können. **Neue Funktionen entstehen nur in der Web-UI**; die
Terminal-UI behält den Gesprächsweg (Persona wählen, chatten, Ask-All) und das,
was sie heute hat. Ein schlankes Terminal beweist die Trennung besser als eins,
das jede Web-Funktion nachbaut — und kostet nicht bei jeder Neuerung doppelt.

## Wo diese Sitzung läuft — und was dort fehlt

Claude läuft mal in einer **Sandbox** (Claude Code im Web), mal auf **Yuls
Rechner**. Der Unterschied ist keine Randnotiz: in der Sandbox fehlt fast alles,
was das Projekt zur Laufzeit braucht.

Die Tabelle dazu steht in `CLAUDE.md` — sie gehört dorthin, wo sie in jeder
Sitzung gelesen wird.

Ihre letzte Zeile ist die überraschendste: ein Tag lässt sich aus der Sandbox
nicht setzen. Das geht über die Releases-Oberfläche (siehe [versionierung.md](versionierung.md)) oder von Hand.

**Die ersten beiden Zeilen erledigt ein Hook**
(`.claude/hooks/session-start.sh`, registriert in `.claude/settings.json`): er
installiert die Abhängigkeiten und macht den Clone tief. Drei Entwurfspunkte,
die man beim Anfassen leicht umdreht:

1. **Er läuft nur remote** (`CLAUDE_CODE_REMOTE`). Auf Yuls Rechner wäre ein
   `pip install` bei jedem Sitzungsstart Lärm und im schlimmsten Fall der
   falsche Interpreter — und flach ist der Clone dort nicht. *Weil* er
   remote-only ist, darf er bash sein und Linux annehmen, obwohl das Projekt
   sonst Windows-primär ist.
2. **Er endet immer mit 0.** Ein Werkzeug, das die Sitzung am Start scheitern
   lässt, ist schlimmer als die Handarbeit, die es ersetzt.
3. **Das spaCy-Modell holt er nicht** (~575 MB). Es schaltet nur Tests frei,
   die sonst sauber übersprungen werden; der Download bei jedem Start wäre der
   schlechtere Tausch.

4. **Playwright installiert er in der Version des Node-Pakets** (#96). Die
   Sandbox bringt Chromium mit, aber nur das Node-Paket dazu; der Browser-Test
   ist Python und wurde deshalb übersprungen — fünf PRs in Folge stand
   `make test-browser` unter „Nicht geprüft". Die Version wird *abgelesen*
   (`require('playwright/package.json').version`), nicht festgeschrieben: ein
   Python-Paket anderer Version erwartet eine andere Browser-Revision und
   findet den vorhandenen Build nicht. Kein Browser-Download, ein paar MB.

**`.gitignore` hatte `.claude/`** — der Hook wäre also stumm nicht mitgekommen.
Jetzt steht dort `.claude/*` mit zwei Ausnahmen: aus einem ausgeschlossenen
*Verzeichnis* lassen sich einzelne Dateien nicht zurückholen, git steigt gar
nicht erst hinein. `settings.local.json` bleibt draußen.

Was hier steht, gehört auch in den Abschnitt „Nicht geprüft" der
PR-Vorlage — dort wird danach gefragt, hier steht, was die Antwort ist.

## Das Training läuft nicht in diesem Repo (#7)

*Seit 2026-11-30 ruht es ganz:* lehrreich, aber ohne praktischen Nutzen. Die
Votes, die hier dafür sammelten, sind mit 4.0 gegangen (Backlog, „Gestrichen").
Die Abhängigkeitsfalle unten bleibt trotzdem stehen.

`transformers` ist im venv dieses Projekts **nicht importierbar**, und das ist
Absicht, kein Defekt: Gradio 6 verlangt `huggingface_hub>=1.0`, `transformers`
4.43 verlangt `<1.0`. Wer den ImportError „repariert", zieht `hf_hub` unter
Gradio weg und legt damit die Anwendung lahm.

Die LoRA-Strecke lebt in einem **eigenen Repository** (`YulYen/YulYens_AI_Training`,
privat) mit eigenem venv und eigenen Pins. Der *Vergleich* — Eval-Suite (#41)
und Baseline — liegt seit 2026-11-26 im Lab (`YulYen/YulYen_Lab`); hier steht
davon nichts mehr.

Der Satz steht hier, weil er sich zweimal aufdrängt — einmal als scheinbar
kaputte Abhängigkeit, einmal als Versuchung, „schnell ein Trainings-venv
daneben" anzulegen. Beim zweiten Mal ist es tatsächlich passiert; die
Umgebung existierte im Schwesterprojekt längst, funktionsfähig und mit
denselben Pins.
