"""Ablage der Gespräche (#54).

Der Store ersetzt den Missbrauch des Logfiles als Persistenz. Geprüft wird
deshalb vor allem, was das Logfile *nicht* konnte: Gespräche als eigenständige
Objekte, Filtern nach Nutzer, und ein Schema, das sich weiterentwickeln lässt.
"""

import sqlite3

import pytest

from yulyen_ai.storage import NullStore, SqliteStore, build_store
from yulyen_ai.storage.store import _MIGRATIONS


@pytest.fixture()
def store(tmp_path):
    return SqliteStore(tmp_path / "conversations.sqlite3")


def test_conversation_round_trip(store):
    cid = store.start(user="yulyen", persona="LEAH", model="m1", app="web")
    store.append(cid, "user", "Hallo")
    store.append(cid, "assistant", "Moin")

    ref, messages = store.load(cid)

    assert ref.persona == "LEAH"
    assert ref.user == "yulyen"
    assert ref.message_count == 2
    assert messages == [
        {"role": "user", "content": "Hallo"},
        {"role": "assistant", "content": "Moin"},
    ]


def test_title_comes_from_the_first_question(store):
    cid = store.start(user="u", persona="P", model="m", app="web")
    store.append(cid, "user", "Was ist die Hauptstadt von Deutschland?")
    store.append(cid, "assistant", "Berlin.")

    assert (
        store.list_conversations()[0].title == "Was ist die Hauptstadt von Deutschland?"
    )


def test_long_titles_are_shortened(store):
    cid = store.start(user="u", persona="P", model="m", app="web")
    store.append(cid, "user", "wort " * 100)

    title = store.list_conversations()[0].title
    assert len(title) <= 82 and title.endswith("…")


def test_list_only_returns_the_given_users_conversations(store):
    """Genau dafür kam #53 vorher — sonst sieht im Verlauf jeder alles."""
    mine = store.start(user="yulyen", persona="LEAH", model="m", app="web")
    store.start(user="jemand_anders", persona="DORIS", model="m", app="web")

    ids = [ref.id for ref in store.list_conversations(user="yulyen")]

    assert ids == [mine]
    assert len(store.list_conversations()) == 2  # ohne Filter beide


def test_list_is_ordered_by_last_activity(store):
    first = store.start(user="u", persona="A", model="m", app="web")
    second = store.start(user="u", persona="B", model="m", app="web")
    store.append(first, "user", "später angefasst")

    assert [ref.id for ref in store.list_conversations()][0] == first
    assert second in [ref.id for ref in store.list_conversations()]


def test_delete_removes_the_conversation_and_its_messages(store):
    cid = store.start(user="u", persona="P", model="m", app="web")
    store.append(cid, "user", "Hallo")

    assert store.delete(cid) is True
    assert store.load(cid) is None
    assert store.list_conversations() == []
    # ON DELETE CASCADE: keine verwaisten Nachrichten
    rows = store._conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    assert rows == 0


def test_delete_of_an_unknown_id_is_not_an_error(store):
    assert store.delete("gibtesnicht") is False


def test_load_of_an_unknown_id_returns_none(store):
    assert store.load("gibtesnicht") is None


def test_load_and_delete_can_be_bound_to_a_user(store):
    """Ein fremdes Gespräch verhält sich wie ein nicht existierendes.

    Ohne diese Bindung reichte die bloße Kenntnis einer Gesprächs-ID, um ein
    fremdes Gespräch zu lesen, zu exportieren und zu löschen — die Filterung
    saß nur in der Auswahlliste der Oberfläche, nicht im Store.
    """
    fremd = store.start(user="alice", persona="LEAH", model="m", app="web")
    store.append(fremd, "user", "Alices privates Gespräch")

    assert store.load(fremd, user="bob") is None
    assert store.delete(fremd, user="bob") is False
    # …und es ist wirklich noch da:
    assert store.load(fremd, user="alice") is not None

    assert store.delete(fremd, user="alice") is True
    assert store.load(fremd) is None


def test_without_a_user_the_store_stays_open_for_terminal_and_api(store):
    """Terminal und API kennen keinen Nutzerbegriff — sie rufen ohne `user`."""
    cid = store.start(user="alice", persona="LEAH", model="m", app="terminal")

    assert store.load(cid) is not None
    assert store.delete(cid) is True


def test_append_without_a_conversation_is_ignored(store):
    """Ein Streamer ohne gesetztes Gespräch darf nichts kaputt machen."""
    store.append("", "user", "ins Leere")

    assert store.list_conversations() == []


def test_user_defaults_to_local_when_empty(store):
    cid = store.start(user="", persona="P", model="m", app="terminal")

    assert store.load(cid)[0].user == "local"


# ---- Schema und Migrationen -------------------------------------------------


def test_schema_is_migrated_and_reopening_is_idempotent(tmp_path):
    path = tmp_path / "conversations.sqlite3"
    first = SqliteStore(path)
    cid = first.start(user="u", persona="P", model="m", app="web")
    first.close()

    second = SqliteStore(path)

    version = second._conn.execute("PRAGMA user_version").fetchone()[0]
    assert version == len(_MIGRATIONS)
    assert [ref.id for ref in second.list_conversations()] == [cid]


def test_migration_starts_from_an_empty_file(tmp_path):
    path = tmp_path / "leer.sqlite3"
    sqlite3.connect(str(path)).close()  # existiert, aber ohne Schema

    store = SqliteStore(path)

    assert store.list_conversations() == []


# Ein Schritt, wie ihn #49 bringen wird: mehrere Anweisungen, ein Trigger mit
# eigenen Semikolons im Rumpf — und als letzte eine Anweisung, die auf manchen
# SQLite-Builds scheitert (FTS5 fehlt dort).
# Bewusst eigene Namen (`probe_…`): der Schritt ist eine Attrappe und darf sich
# nicht mit echten Schemaobjekten stoßen. Er hieß einmal `messages_fts` und
# kollidierte prompt, als es die Tabelle mit Schritt 2 wirklich gab.
_STEP_THAT_FAILS_AT_THE_END = """
    CREATE TABLE probe_meta (k TEXT PRIMARY KEY);
    CREATE TRIGGER probe_ai AFTER INSERT ON messages BEGIN
        INSERT INTO probe_meta(k) VALUES (new.role);
    END;
    CREATE VIRTUAL TABLE probe_index USING fts_gibt_es_nicht(content);
"""
_STEP_THAT_WORKS = _STEP_THAT_FAILS_AT_THE_END.replace(
    "CREATE VIRTUAL TABLE probe_index USING fts_gibt_es_nicht(content);",
    "CREATE TABLE probe_index (content TEXT);",
)


def _object_names(path):
    with sqlite3.connect(str(path)) as con:
        return sorted(
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
            )
        )


def test_a_failing_migration_step_leaves_the_file_untouched(tmp_path, monkeypatch):
    """Ein Schritt gilt ganz oder gar nicht.

    Vorher lief jeder Schritt über ``executescript``, das die Anweisungen ohne
    Transaktion ausführt: scheiterte die letzte, blieben die vorherigen stehen,
    ``user_version`` blieb zurück — und damit war der Schritt **nie wieder**
    anwendbar ('table … already exists'). Der Store degradierte beim nächsten
    Start dauerhaft zum NullStore, und die App zeichnete still nichts mehr auf.
    """
    path = tmp_path / "conversations.sqlite3"
    first = SqliteStore(path)
    cid = first.start(user="u", persona="LEAH", model="m", app="web")
    first.append(cid, "user", "wichtige Daten")
    first.close()
    before = _object_names(path)

    monkeypatch.setattr(
        "yulyen_ai.storage.store._MIGRATIONS",
        _MIGRATIONS + (_STEP_THAT_FAILS_AT_THE_END,),
    )
    with pytest.raises(sqlite3.Error):
        SqliteStore(path)

    with sqlite3.connect(str(path)) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == len(_MIGRATIONS)
    assert _object_names(path) == before, "der halbe Schritt blieb in der Datei stehen"


def test_a_repaired_migration_step_still_applies_afterwards(tmp_path, monkeypatch):
    """Die Gegenprobe: nach dem Fehlschlag darf der Schritt nicht verbrannt sein."""
    path = tmp_path / "conversations.sqlite3"
    first = SqliteStore(path)
    cid = first.start(user="u", persona="LEAH", model="m", app="web")
    first.append(cid, "user", "wichtige Daten")
    first.close()

    monkeypatch.setattr(
        "yulyen_ai.storage.store._MIGRATIONS",
        _MIGRATIONS + (_STEP_THAT_FAILS_AT_THE_END,),
    )
    with pytest.raises(sqlite3.Error):
        SqliteStore(path)

    # Umgebung repariert (oder Schritt korrigiert) — jetzt muss er durchlaufen.
    monkeypatch.setattr(
        "yulyen_ai.storage.store._MIGRATIONS", _MIGRATIONS + (_STEP_THAT_WORKS,)
    )
    store = SqliteStore(path)

    with sqlite3.connect(str(path)) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == len(_MIGRATIONS) + 1
    assert "messages_fts" in _object_names(path)
    assert [ref.id for ref in store.list_conversations()] == [cid]
    store.close()


# ---- NullStore und Konfiguration -------------------------------------------


def test_null_store_swallows_everything(tmp_path):
    store = NullStore()

    assert store.start(user="u", persona="P", model="m", app="web") == ""
    store.append("egal", "user", "text")
    assert store.list_conversations() == []
    assert store.load("egal") is None
    assert store.delete("egal") is False
    assert not list(tmp_path.iterdir())


def test_build_store_honours_the_switch(tmp_path):
    assert isinstance(build_store({"enabled": False}), NullStore)
    built = build_store({"enabled": True, "path": str(tmp_path / "db.sqlite3")})
    assert isinstance(built, SqliteStore)


def test_build_store_degrades_instead_of_blocking_the_start(tmp_path, caplog):
    """Eine unbrauchbare Datei darf die App nicht am Start hindern."""
    blocked = tmp_path / "verzeichnis.sqlite3"
    blocked.mkdir()

    store = build_store({"enabled": True, "path": str(blocked)})

    assert isinstance(store, NullStore)
    assert "nicht nutzbar" in caplog.text


# ---- Alle Kanäle zeichnen auf (#54) ----------------------------------------
# Vorher hing die Aufzeichnung am JSONL-Mitschnitt; seit der aus ist, muss jeder
# Kanal ein Gespräch eröffnen — sonst schreibt er ins Leere.


def test_factory_opens_a_conversation_for_any_channel(tmp_path, monkeypatch):
    from yulyen_ai.config.config_singleton import Config
    from yulyen_ai.core.factory import AppFactory

    Config.reset_instance()
    try:
        cfg = Config("config.yaml")
        cfg.ensemble = "classic"
        cfg.override("core", {"backend": "dummy"})
        factory = AppFactory()
        store = SqliteStore(tmp_path / "conversations.sqlite3")
        monkeypatch.setattr(factory, "get_store", lambda: store)

        cid = factory.open_conversation("PETER", "terminal")

        ref, _messages = store.load(cid)
        assert ref.app == "terminal"
        assert ref.user == "local"  # ohne Anmeldung die ehrliche Antwort
    finally:
        Config.reset_instance()


def test_open_conversation_never_breaks_the_caller(tmp_path, monkeypatch, caplog):
    """Ein kaputter Store darf kein Gespräch verhindern, nur keins aufzeichnen."""
    from yulyen_ai.config.config_singleton import Config
    from yulyen_ai.core.factory import AppFactory

    class _Broken:
        def start(self, **_kwargs):
            raise RuntimeError("Platte voll")

    Config.reset_instance()
    try:
        cfg = Config("config.yaml")
        cfg.ensemble = "classic"
        cfg.override("core", {"backend": "dummy"})
        factory = AppFactory()
        monkeypatch.setattr(factory, "get_store", lambda: _Broken())

        assert factory.open_conversation("PETER", "api") == ""
        assert "nicht angelegt" in caplog.text
    finally:
        Config.reset_instance()


def test_build_store_closes_the_database_at_exit(tmp_path, monkeypatch):
    """close() war nie gerufen — der WAL-Inhalt blieb dem nächsten Start.

    Registriert wird der Handler in build_store; der Test prüft beides:
    dass er registriert ist und dass er die Verbindung wirklich schließt.
    """
    import atexit

    registered: list = []
    monkeypatch.setattr(
        atexit, "register", lambda fn, *args, **kw: registered.append((fn, args))
    )

    store = build_store(
        {"enabled": True, "path": str(tmp_path / "conversations.sqlite3")}
    )

    assert registered and registered[0][0] == store.close
    registered[0][0]()
    with pytest.raises(sqlite3.ProgrammingError):
        store.start(user="local", persona="LEAH", model="m", app="test")


# ---- Die Ablage spiegelt das Gespräch, nicht den LLM-Aufruf (#59) -----------


def test_sync_replaces_instead_of_appending(store):
    """„Nochmal 🔄": die verworfene Antwort darf nicht stehen bleiben.

    Beim Anhängen entstand pro Neuversuch ein weiteres Frage/Antwort-Paar —
    dreimal „Nochmal" ergab drei identische Fragen und drei Antworten im Store,
    obwohl die Oberfläche eine zeigte. Beim Fortsetzen sah das Modell diesen
    erfundenen Verlauf als echten Kontext.
    """
    cid = store.start(user="u", persona="LEAH", model="m", app="web")

    store.sync(
        cid,
        [
            {"role": "user", "content": "Witz?"},
            {"role": "assistant", "content": "Erster Versuch"},
        ],
    )
    store.sync(
        cid,
        [
            {"role": "user", "content": "Witz?"},
            {"role": "assistant", "content": "Zweiter Versuch"},
        ],
    )

    _ref, messages = store.load(cid)
    assert [m["content"] for m in messages] == ["Witz?", "Zweiter Versuch"]


def test_sync_keeps_the_partial_answer_of_a_stopped_stream(store):
    """„Stop ⏹": die Teilantwort ist das, was der Nutzer behält."""
    cid = store.start(user="u", persona="LEAH", model="m", app="web")

    store.sync(
        cid,
        [
            {"role": "user", "content": "Erzähl"},
            {"role": "assistant", "content": "Es war einmal …[abgebrochen]"},
        ],
    )

    _ref, messages = store.load(cid)
    assert messages[1]["content"].endswith("[abgebrochen]")


def test_sync_drops_injected_system_context(store):
    """Wiki- und Briefing-Kontext gehören zum Prompt, nicht zum Gespräch."""
    cid = store.start(user="u", persona="LEAH", model="m", app="web")

    store.sync(
        cid,
        [
            {"role": "system", "content": "=== WIKI SNIPPET 1 === …"},
            {"role": "user", "content": "Was ist Backpulver?"},
            {"role": "assistant", "content": "Ein Triebmittel."},
        ],
    )

    _ref, messages = store.load(cid)
    assert [m["role"] for m in messages] == ["user", "assistant"]


def test_sync_updates_the_title_from_the_first_question(store):
    cid = store.start(user="u", persona="LEAH", model="m", app="web")

    store.sync(
        cid,
        [
            {"role": "user", "content": "Wie geht es dir?"},
            {"role": "assistant", "content": "Gut."},
        ],
    )

    assert store.list_conversations()[0].title == "Wie geht es dir?"


def test_sync_without_a_conversation_is_ignored(store):
    """Ein Streamer ohne gesetztes Gespräch darf nichts kaputt machen."""
    store.sync("", [{"role": "user", "content": "ins Leere"}])

    assert store.list_conversations() == []


# ---- Volltextsuche (#49) ----------------------------------------------------


def _conversation_with(store, *, user="yulyen", persona="LEAH", texts=()):
    cid = store.start(user=user, persona=persona, model="m1", app="web")
    for role, text in texts:
        store.append(cid, role, text)
    return cid


def test_search_finds_a_word_from_an_earlier_answer(store):
    _conversation_with(
        store,
        texts=[
            ("user", "Was ist Kiwix?"),
            ("assistant", "Kiwix serviert Wikipedia offline aus einer ZIM-Datei."),
        ],
    )

    hits = store.search("ZIM")

    assert [h.role for h in hits] == ["assistant"]
    assert hits[0].persona == "LEAH"
    assert "ZIM" in hits[0].snippet


def test_search_is_bound_to_the_user_like_load_and_delete(store):
    _conversation_with(store, user="yulyen", texts=[("user", "Kiwix und ZIM")])
    _conversation_with(store, user="fremd", texts=[("user", "Kiwix und ZIM")])

    assert len(store.search("Kiwix")) == 2
    assert len(store.search("Kiwix", user="yulyen")) == 1
    assert store.search("Kiwix", user="niemand") == []


def test_several_words_are_an_and_not_a_phrase(store):
    _conversation_with(store, texts=[("assistant", "Kiwix serviert eine ZIM-Datei")])

    assert store.search("Kiwix ZIM"), "beide Wörter kommen vor"
    assert store.search("Kiwix Piper") == [], "Piper kommt nicht vor"


def test_a_query_with_fts_syntax_finds_nothing_instead_of_throwing(store):
    """Die Eingabe ist Text, nicht Syntax.

    Roh durchgereicht wirft FTS5 bei `"`, `*` oder einem nackten `AND` einen
    OperationalError — der Nutzer bekäme einen Fehler statt „nichts gefunden".
    """
    _conversation_with(store, texts=[("user", "Kiwix")])

    for query in ['"', "*", "AND", "NEAR(", "Kiwix OR", "^"]:
        assert store.search(query) == [], query
    assert store.search("Kiwix"), "die normale Suche funktioniert weiterhin"


def test_an_empty_query_returns_nothing(store):
    _conversation_with(store, texts=[("user", "Kiwix")])

    assert store.search("") == []
    assert store.search("   ") == []


def test_the_index_follows_a_rewritten_conversation(store):
    """`sync` ersetzt den ganzen Verlauf — der Index muss mitkommen.

    Sonst findet die Suche Text, den der Nutzer längst verworfen hat
    („Nochmal 🔄" ersetzt die letzte Antwort), und die Trefferliste zeigt etwas,
    das im Gespräch nicht mehr steht.
    """
    cid = _conversation_with(store, texts=[("assistant", "Antwort mit Rhabarber")])
    assert store.search("Rhabarber")

    store.sync(cid, [{"role": "assistant", "content": "Antwort mit Stachelbeere"}])

    assert store.search("Rhabarber") == []
    assert store.search("Stachelbeere")


def test_deleting_a_conversation_removes_it_from_the_index(store):
    """Der Kaskaden-Delete muss den FTS-Trigger auslösen.

    Gemessen statt angenommen: SQLite feuert die Trigger der Kindtabelle auch
    bei `ON DELETE CASCADE` — hier festgenagelt, weil ein Index, der gelöschte
    Gespräche behält, sonst still weiterwächst.
    """
    cid = _conversation_with(store, texts=[("assistant", "Rhabarberbarbara")])
    assert store.search("Rhabarberbarbara")

    store.delete(cid)

    assert store.search("Rhabarberbarbara") == []


def test_conversations_from_before_the_index_are_searchable(tmp_path, monkeypatch):
    """Der Backfill im Migrationsschritt — ohne ihn ist die Vergangenheit blind.

    Nachgestellt wird eine Datei, die nur Schritt 1 gesehen hat: genau der
    Zustand jeder bestehenden Installation vor diesem Update.
    """
    path = tmp_path / "conversations.sqlite3"
    monkeypatch.setattr("yulyen_ai.storage.store._MIGRATIONS", _MIGRATIONS[:1])
    alt = SqliteStore(path)
    _conversation_with(alt, texts=[("assistant", "Kiwix serviert ZIM")])
    alt.close()
    monkeypatch.undo()

    neu = SqliteStore(path)

    assert neu.search("ZIM"), "das alte Gespräch ist nach der Migration unsichtbar"


def test_without_fts5_the_store_still_records_and_search_stays_quiet(
    tmp_path, monkeypatch
):
    """Ein SQLite ohne FTS5 darf nicht die ganze Ablage kosten.

    `_migrate` wirft sonst, `build_store` fängt jede sqlite3.Error mit einem
    NullStore ab — und die App liefe weiter, ohne noch irgendetwas
    aufzuzeichnen. Der Nutzer verlöre seinen Verlauf und bekäme dafür eine
    Logzeile: genau die stille Sorte, die #72 so teuer gemacht hat.
    """
    kaputt = "CREATE VIRTUAL TABLE messages_fts USING fts5_gibt_es_nicht(content);"
    monkeypatch.setattr(
        "yulyen_ai.storage.store._MIGRATIONS", _MIGRATIONS[:1] + (kaputt,)
    )

    store = SqliteStore(tmp_path / "conversations.sqlite3")
    cid = _conversation_with(store, texts=[("user", "Kiwix")])

    assert store.records
    assert store.load(cid) is not None, "die Ablage arbeitet normal weiter"
    assert store.search("Kiwix") == [], "die Suche schweigt, statt zu werfen"
    with sqlite3.connect(str(tmp_path / "conversations.sqlite3")) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 1


def test_the_null_store_finds_nothing(tmp_path):
    assert NullStore().search("Kiwix") == []
