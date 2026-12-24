"""Base Meetily fictive, construite avec le schéma relevé en version 0.5.1 (voir ingestion/meetily.py)."""

import sqlite3

import pytest
from aides import envoyer

from lowsper_hub.acces.contexte import Invalide
from lowsper_hub.ingestion.meetily import lire_base

SCHEMA = """
CREATE TABLE meetings (id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  folder_path TEXT);
CREATE TABLE transcripts (id TEXT PRIMARY KEY, meeting_id TEXT NOT NULL, transcript TEXT NOT NULL,
  timestamp TEXT NOT NULL, summary TEXT, action_items TEXT, key_points TEXT, audio_start_time REAL,
  audio_end_time REAL, duration REAL, speaker TEXT);
CREATE TABLE settings (id TEXT PRIMARY KEY, provider TEXT, groqApiKey TEXT);
CREATE TABLE meeting_notes (meeting_id TEXT PRIMARY KEY, notes_markdown TEXT, notes_json TEXT);
"""


def fabriquer(chemin, avant="", apres="", schema=SCHEMA):
    c = sqlite3.connect(chemin)
    c.executescript(schema + avant)
    if "meetings" in schema and "transcript TEXT" in schema:
        c.execute("INSERT INTO meetings VALUES ('meeting-1','Point fictif','2026-10-05T09:30:00Z','x',NULL)")
        for i, (t, qui) in enumerate(
            [("On part sur la version deux, c'est décidé.", "mic"), ("Je m'en occupe vendredi, sans faute.", "system")]
        ):
            c.execute(
                "INSERT INTO transcripts VALUES (?, 'meeting-1', ?, '09:30:00', NULL, NULL, NULL, ?, ?, 2, ?)",
                (f"t{i}", t, 60.0 - i * 5, 62.0 - i * 5, qui),
            )
        c.execute("INSERT INTO settings VALUES ('1', 'groq', 'cle-fictive-a-ne-jamais-lire')")
    c.executescript(apres)
    c.close()
    return chemin


def test_lecture(tmp_path):
    p = fabriquer(tmp_path / "m.sqlite")
    avant = p.read_bytes()
    (s,) = lire_base(p)
    assert (s.titre, s.date, s.heure, s.cle, s.langue) == (
        "Point fictif",
        "2026-10-05",
        "09:30",
        "meetily:meeting-1",
        "fr",
    )
    assert [(r.debut, r.intervenant) for r in s.repliques] == [(55.0, "Participants"), (60.0, "Vous")]
    assert p.read_bytes() == avant and [x.name for x in tmp_path.iterdir()] == ["m.sqlite"]


def test_schema_inconnu(tmp_path):
    p = fabriquer(tmp_path / "m.sqlite", schema="CREATE TABLE meetings (id TEXT, title TEXT);")
    with pytest.raises(Invalide) as e:
        lire_base(p)
    assert e.value.code == "meetily_schema_inconnu" and "created_at" in str(e.value)


def test_base_hostile(tmp_path):
    (tmp_path / "x.sqlite").write_bytes(b"pas une base")
    with pytest.raises(Invalide, match="meetily_pas_sqlite"):
        lire_base(tmp_path / "x.sqlite")
    (tmp_path / "y.sqlite").write_bytes(b"SQLite format 3\x00" + b"\xff" * 5000)
    with pytest.raises(Invalide, match="meetily_illisible"):
        lire_base(tmp_path / "y.sqlite")
    # Une vue nommée comme une table utile, qui irait lire les clés d'API
    vue = SCHEMA.replace("CREATE TABLE transcripts", "CREATE TABLE cachee") + (
        "CREATE VIEW transcripts AS SELECT id, 'meeting-1' meeting_id, groqApiKey transcript, '' timestamp"
        " FROM settings; INSERT INTO settings VALUES ('1','groq','cle');"
        "INSERT INTO meetings VALUES ('meeting-1','x','2026-10-05','x','');"
    )
    c = sqlite3.connect(tmp_path / "v.sqlite")
    c.executescript(vue)
    c.close()
    with pytest.raises(Invalide):
        lire_base(tmp_path / "v.sqlite")


def test_import_sans_doublon_et_base_supprimee(hub, tmp_path):
    a = hub.admin()
    eid = a("POST", "/espaces", 201, json={"nom": "Essai"})["id"]
    p = fabriquer(tmp_path / "m.sqlite")
    for _ in range(2):
        envoyer(a, eid, "meeting_minutes.sqlite", p.read_bytes(), "meetily")
        hub.travailler()
    (r,) = a("GET", f"/espaces/{eid}/reunions", 200)["reunions"]
    assert (r["source"], r["etat"]) == ("meetily", "prete")
    assert {x["type"] for x in a("GET", f"/espaces/{eid}/propositions", 200)} >= {"decision", "action"}
    assert list(hub.cfg.audio.iterdir()) == [], "la base contient des clés d'API : elle ne reste pas"
    assert "cle-fictive" not in "\n".join(hub.c.iterdump())
