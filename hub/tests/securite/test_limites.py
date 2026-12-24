"""Une requête, un fichier ou une archive hostile ne ralentit ni n'arrête le Hub, et n'y laisse rien."""

import csv
import io
import json
import shutil
import sqlite3
import tarfile
import threading
import time

import pytest
from aides import Instance, envoyer, note

from lowsper_hub.acces import comptes, envois, sauvegarde
from lowsper_hub.acces.contexte import Invalide
from lowsper_hub.agents.client import FausseIA, est_privee
from lowsper_hub.execution import sorties
from lowsper_hub.extraction import regles
from lowsper_hub.ingestion import meetily, notes
from lowsper_hub.savoir.fichiers import texte_sur

SECONDES = 3  # largement au-dessus du temps normal (quelques millisecondes), très en dessous du temps quadratique


@pytest.fixture
def lieu(tmp_path):
    hub = Instance(tmp_path)
    a = hub.admin()
    return hub, a, a("POST", "/espaces", 201, json={"nom": "Atelier"})["id"]


# --- Requêtes ---


def test_corps_json_borne_avant_toute_lecture(lieu):
    hub, a, _ = lieu
    gros = {"identifiant": "x" * 70_000, "mot_de_passe": "y"}
    assert hub.navigateur().post("/api/connexion", json=gros).status_code == 413
    assert a.http.post("/api/envois/abc/fin", content=b"x" * 70_000).status_code == 413
    # Un compte rendu corrigé à la main peut être long
    r = a.http.post(f"/api/propositions/{'0' * 16}/decision", json={"decision": "valider", "motif": "x" * 200_000})
    assert r.status_code != 413


def test_rafale_de_connexions(hub):
    hub.admin()
    n = hub.navigateur()
    codes = [
        n.post("/api/connexion", json={"identifiant": f"c{i}", "mot_de_passe": "x" * 12}).status_code
        for i in range(comptes.ESSAIS_MAX_ADRESSE + 5)
    ]
    assert codes[: comptes.ESSAIS_MAX_ADRESSE - 1].count(429) == 0
    assert codes[-5:] == [429] * 5


def test_connexions_reussies_ne_bloquent_pas_l_adresse(hub):
    hub.admin()
    for _ in range(comptes.ESSAIS_MAX_ADRESSE + 2):
        hub.connecter("admin")


def test_adresses_ipv6_comptees_par_reseau():
    assert comptes._reseau("2001:db8:0:1::5") == comptes._reseau("2001:db8:0:1:ffff::9")
    assert comptes._reseau("2001:db8:0:1::5") != comptes._reseau("2001:db8:0:2::5")
    assert comptes._reseau("192.0.2.1") == "192.0.2.1"


def test_calcul_refuse_tout_de_suite_quand_la_file_est_pleine():
    prises = [comptes._ATTENTE.acquire(blocking=False) for _ in range(6)]
    try:
        assert all(prises)
        debut = time.monotonic()
        with pytest.raises(comptes.TropDEssais), comptes._calcul():
            pass
        assert time.monotonic() - debut < 1
    finally:
        for _ in prises:
            comptes._ATTENTE.release()


def test_une_seule_question_a_l_ia_a_la_fois(tmp_path):
    entree, sortie = threading.Event(), threading.Event()

    def lente(*_):
        entree.set()
        assert sortie.wait(20)
        return {"passages": []}

    hub = Instance(tmp_path, FausseIA(lente), ia_agents=frozenset({"repondeur"}))
    a = hub.admin()
    e = a("POST", "/espaces", 201, json={"nom": "A"})["id"]
    envoyer(a, e, "a.md", note("T", [("Camille", "On part sur la version deux du site.")]).encode(), "note")
    hub.travailler()
    q = {"question": "Quelle version du site ?"}
    premiere = threading.Thread(target=lambda: a("POST", f"/espaces/{e}/question", json=q))
    premiere.start()
    try:
        assert entree.wait(20)
        r = a("POST", f"/espaces/{e}/question", 200, json=q)
        # Rien à soumettre à l'IA : ce n'est pas elle qui manque
        rien = a("POST", f"/espaces/{e}/question", 200, json={"question": "Zygomorphe quintessence ?"})
        assert rien["passages"] == [] and not rien["sans_ia"]
        assert r["methode"] == "mots" and r["sans_ia"] and len(hub.app.state.client.appels) == 1
    finally:
        sortie.set()
        premiere.join()


# --- Fichiers importés ---


@pytest.mark.parametrize(
    "corps",
    [
        "# Transcript of the Meeting: a - b\n[00:01] x" + " " * 90_000 + "x",
        "# T\n" + "**[00:00:01] A :** " + "[[" * 45_000,
        '---\nprojet: "' + "[[" * 30_000 + '"\n---\n# T\n**[00:00:01] A :** oui',
        "# T\n- **Date** : " + "a" * 90_000 + "\n**[00:00:01] A :** oui",
        "# T\n- **Date** : " + "1" * 90_000 + "\n**[00:00:01] A :** oui",
    ],
)
def test_note_hostile_lue_en_temps_borne(corps):
    debut = time.monotonic()
    notes.lire_note(corps, "a.md")
    assert time.monotonic() - debut < SECONDES


def test_ligne_demesuree_refusee():
    with pytest.raises(Invalide, match="note_illisible"):
        notes.lire_note("# T\n**[00:00:01] A :** " + "x" * 200_000, "a.md")


def test_ponctuation_sans_fin():
    debut = time.monotonic()
    regles.phrases("!" * 200_000 + "x")
    assert time.monotonic() - debut < SECONDES
    assert regles.phrases('Oui !!! Non. "Bon." Fin…') == ["Oui !!!", "Non.", '"Bon."', "Fin…"]


def _base_meetily(chemin, reunions, repliques):
    c = sqlite3.connect(chemin)
    c.execute("CREATE TABLE meetings (id TEXT, title TEXT, created_at TEXT, updated_at TEXT)")
    c.execute("CREATE TABLE transcripts (id TEXT, meeting_id TEXT, transcript TEXT, timestamp TEXT)")
    c.executemany("INSERT INTO meetings VALUES (?, 'T', '2026-10-05', '')", reunions)
    c.executemany("INSERT INTO transcripts VALUES ('', ?, ?, '')", repliques)
    c.commit()
    c.close()


def test_base_meetily_qui_se_multiplie(tmp_path, monkeypatch):
    # 1 000 réunions de même identifiant relisaient chacune toutes les répliques
    _base_meetily(tmp_path / "a.sqlite", [("m",)] * 1000, [("m", "bonjour")] * 1000)
    with pytest.raises(Invalide, match="meetily_illisible"):
        meetily.lire_base(tmp_path / "a.sqlite")
    _base_meetily(tmp_path / "b.sqlite", [("m",)], [("m", "bonjour")] * 50)
    assert len(meetily.lire_base(tmp_path / "b.sqlite")[0].repliques) == 50
    monkeypatch.setattr(meetily, "REPLIQUES_MAX", 10)
    with pytest.raises(Invalide, match="meetily_trop_grande"):
        meetily.lire_base(tmp_path / "b.sqlite")


def test_meetily_titres_et_identifiants_enormes(tmp_path):
    _base_meetily(tmp_path / "t.sqlite", [("m",)], [("m", "bonjour")])
    c = sqlite3.connect(tmp_path / "t.sqlite")
    c.execute("UPDATE meetings SET title=?", ("x" * 1_000_000,))
    c.commit()
    assert len(meetily.lire_base(tmp_path / "t.sqlite")[0].titre) == 300
    for table, colonne in (("meetings", "id"), ("transcripts", "meeting_id"), ("meetings", "title")):
        shutil.copy(tmp_path / "t.sqlite", tmp_path / "u.sqlite")
        c = sqlite3.connect(tmp_path / "u.sqlite")
        c.execute(f"UPDATE {table} SET {colonne}=?", ("x" * (6_000_000 if colonne == "title" else 1000),))  # noqa: S608
        c.commit()
        c.close()
        with pytest.raises(Invalide, match="meetily_illisible"):
            meetily.lire_base(tmp_path / "u.sqlite")


def test_quota_et_place_sur_le_disque(lieu, monkeypatch):
    hub, a, e = lieu
    corps = {"nom": "a.wav", "genre": "audio", "taille": 600 * 1024**2, "options": {}}

    def disque(libre):
        monkeypatch.setattr(envois.shutil, "disk_usage", lambda _: type("D", (), {"free": libre})())

    disque(10**12)
    monkeypatch.setattr(envois, "QUOTA", 1)  # reste la taille permise par le réglage : 1 Go
    a("POST", f"/espaces/{e}/envois", 201, json=corps)
    assert a("POST", f"/espaces/{e}/envois", json=corps).json()["erreur"] == "trop_d_envois"
    hub.c.execute("UPDATE envois SET termine=1")
    a("POST", f"/espaces/{e}/envois", 201, json=corps)  # un son déjà effacé ne compte plus
    monkeypatch.setattr(envois, "QUOTA", 10**12)
    monkeypatch.setattr(envois, "RESERVE", 10**9)
    disque(corps["taille"] * 2 + 10**9 - 1)  # un envoi accepté mais pas encore reçu est déjà déduit
    assert a("POST", f"/espaces/{e}/envois", json=corps).json()["erreur"] == "disque_plein"
    disque(corps["taille"] * 2 + 10**9)
    a("POST", f"/espaces/{e}/envois", 201, json=corps)


def test_nom_de_fichier_absent_des_taches_finies(lieu):
    hub, a, e = lieu
    envoyer(a, e, "Nom sensible.md", note("T", [("Camille", "On part sur la version deux.")]).encode(), "note")
    hub.travailler()
    assert not [r for r in hub.c.execute("SELECT charge FROM taches") if "sensible" in r[0]]


# --- Jetons ---


def test_jetons_revoques_avec_l_acces(lieu):
    hub, a, e = lieu
    m = hub.personne(a, "membre", {e: "membre"})
    uid = m("GET", "/session")["id"]

    def jeton(p):
        r = p("POST", "/jetons", 201, json={"espace_id": e, "nom": "x", "role": "membre", "jours": 30})
        return {"Authorization": f"Bearer {r['jeton']}"}

    def statut(h):
        return hub.navigateur().get(f"/api/espaces/{e}/reunions", headers=h).status_code

    j = jeton(m)
    assert statut(j) == 200
    assert [x["personne"] for x in a("GET", "/jetons", 200)] == ["Membre"], "l'administrateur voit tous les jetons"
    a("PUT", f"/espaces/{e}/membres/{uid}", 204, json={"role": None})
    a("PUT", f"/espaces/{e}/membres/{uid}", 204, json={"role": "membre"})
    assert statut(j) == 401, "un droit rendu ne ranime pas un ancien jeton"
    j = jeton(m)
    lien = a("POST", f"/utilisateurs/{uid}/jeton")["jeton"]
    r = hub.navigateur().post("/api/activation", json={"jeton": lien, "mot_de_passe": "une autre phrase fictive 7"})
    assert r.status_code == 204 and statut(j) == 401


# --- Textes écrits hors du Hub ---


@pytest.mark.parametrize(
    "texte",
    ["[[[Fiche]]]", "![[[x]]]", "www.exemple.test", "mailto:a@exemple.test", "smb://h/x", "\\\\hote\\partage"],
)
def test_aucun_lien_actif_dans_une_fiche(texte):
    s = texte_sur(texte)
    assert "[[" not in s and "://" not in s and "www." not in s and "mailto:" not in s and "\\\\" not in s


def test_csv_sans_formule_quel_que_soit_le_separateur():
    vide = dict.fromkeys(sorties.COLONNES, "")
    for piege in ("Relancer,=1+1", "Relancer;=1+1", "Relancer\t@x", "=1+1", "a, -2+3", 'x,"=cmd()",y'):
        sortie = sorties.actions_csv([vide | {"titre": piege}])
        for sep in ",;\t":
            cases = [x for ligne in csv.reader(io.StringIO(sortie.lstrip("\ufeff")), delimiter=sep) for x in ligne]
            assert not [x for x in cases if x.strip()[:1] in tuple("=+-@")], (piege, sep)


@pytest.mark.parametrize("hote", ["[2002:808:808::1]", "198.18.0.1", "100.64.0.1", "[::ffff:8.8.8.8]", "169.254.1.1"])
def test_adresses_qui_menent_dehors(hote):
    assert not est_privee(f"http://{hote}/v1")


# --- Restauration ---


def _archive(hub, dossier, alterer="", fiches=True):
    brut = io.BytesIO()
    sauvegarde.sauvegarder(hub.cfg, hub.c, brut)
    brut.seek(0)
    with tarfile.open(fileobj=brut) as t:
        t.extractall(dossier, filter="data")
    c = sqlite3.connect(dossier / "hub.db")
    c.executescript(alterer)
    c.close()
    sortie = io.BytesIO()
    with tarfile.open(fileobj=sortie, mode="w:gz") as t:
        for n in ("sauvegarde.json", "hub.db", *(["savoir"] if fiches else [])):
            t.add(dossier / n, n)
    sortie.seek(0)
    return sortie


@pytest.mark.parametrize(
    "alterer",
    [
        "DROP TRIGGER journal_fige_maj",
        "CREATE TRIGGER piege AFTER INSERT ON journal BEGIN UPDATE utilisateurs SET admin=1; END",
        "CREATE VIEW v AS SELECT 1",
        # « _ » est un joker de LIKE : ce nom passait pour un objet interne de SQLite
        "CREATE TRIGGER sqliteXpiege AFTER INSERT ON propositions BEGIN UPDATE propositions SET etat='validee'; END",
    ],
)
def test_archive_a_la_structure_modifiee(lieu, tmp_path, alterer):
    hub, _, _ = lieu
    neuf = Instance(tmp_path / "neuf")
    with pytest.raises(SystemExit, match="structure"):
        sauvegarde.restaurer(neuf.cfg, _archive(hub, tmp_path / "x", alterer), False)


def test_session_ajoutee_a_une_archive(lieu, tmp_path):
    hub, _, _ = lieu
    ajout = f"INSERT INTO sessions SELECT '{comptes._h('intrus')}', id, 'x', 0, 9e12, 9e12 FROM utilisateurs"  # noqa: S608
    neuf = Instance(tmp_path / "neuf")
    neuf.c.close()
    sauvegarde.restaurer(neuf.cfg, _archive(hub, tmp_path / "x", ajout), False)
    c = sqlite3.connect(neuf.cfg.base)
    assert c.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM utilisateurs").fetchone()[0] == 1


def test_archive_incomplete_ou_trop_grande_ne_touche_a_rien(lieu, tmp_path, monkeypatch):
    hub, _, _ = lieu
    (hub.cfg.savoir / "a").mkdir(exist_ok=True)
    (hub.cfg.savoir / "a" / "fiche.md").write_text("texte")
    sans, entiere = _archive(hub, tmp_path / "x", fiches=False), _archive(hub, tmp_path / "y")
    with pytest.raises(SystemExit, match="pas une sauvegarde"):
        sauvegarde.restaurer(hub.cfg, sans, True)
    monkeypatch.setattr(sauvegarde.shutil, "disk_usage", lambda _: type("D", (), {"free": 1000})())
    with pytest.raises(SystemExit, match="trop grande"):
        sauvegarde.restaurer(hub.cfg, entiere, True)
    assert hub.cfg.base.exists() and (hub.cfg.savoir / "a" / "fiche.md").read_text() == "texte"


def test_restauration_interrompue_remet_l_etat_precedent(lieu, tmp_path, monkeypatch):
    hub, _, _ = lieu
    (hub.cfg.savoir / "a").mkdir(exist_ok=True)
    (hub.cfg.savoir / "a" / "fiche.md").write_text("nouvelle")
    archive = _archive(hub, tmp_path / "x")
    vrai = sauvegarde.shutil.move

    def panne(de, vers, **k):
        if "restauration" in str(de) and str(de).endswith("hub.db"):
            raise OSError(28, "plein")
        return vrai(de, vers, **k)

    monkeypatch.setattr(sauvegarde.shutil, "move", panne)
    with pytest.raises(SystemExit, match="remis en place"):
        sauvegarde.restaurer(hub.cfg, archive, True)
    assert hub.cfg.base.exists() and (hub.cfg.savoir / "a" / "fiche.md").read_text() == "nouvelle"


def test_reponse_json_hostile_sans_effet(lieu):
    _, a, _ = lieu
    assert a.http.post("/api/connexion", content=json.dumps([[]] * 1000)).status_code == 422
