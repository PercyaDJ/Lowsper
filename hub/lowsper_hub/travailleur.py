"""Travailleur : exécute les tâches longues. Deux fils, pour qu'une transcription d'une heure ne retarde
pas l'écriture d'une fiche validée. Un arrêt brutal ne perd rien : la tâche est reprise à la fin du bail."""

import hashlib
import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import Any

from .acces import base, envois, espaces, propositions, reunions, savoir, taches
from .acces.contexte import Contexte, Introuvable, Invalide
from .agents import chaine
from .agents.client import ClientIA, depuis_config
from .config import Config
from .execution import sorties
from .ingestion import audio, importer
from .savoir import faits
from .savoir.fichiers import Coffre, Fiche, changer_statut, modifie_a_la_main
from .transcription import moteur as transcription
from .transcription import voix

journal = logging.getLogger("lowsper_hub")
LOURDES = ("transcrire", "analyser", "reporting")
LEGERES = ("executer", "documents", "fiches", "statut", "corriger", "retirer", "importer")
PERIODE_S = 30.0


def _lues(c: sqlite3.Connection, ctx: Contexte, rid: str) -> list[reunions.Replique]:
    return [reunions.Replique(x["debut"], x["cle"], x["texte"], x["fin"]) for x in reunions.repliques(c, ctx, rid)]


def _seule(f: Fiche | None, texte: str, rid: str, charge: dict[str, Any]) -> bool:
    """Ce fichier vient-il de cette seule réunion, sans retouche ? Son chemin a pu servir à une autre depuis."""
    if f is None:
        return hashlib.sha256(texte.encode()).hexdigest() == charge.get("brouillon")
    sources = f.meta.get("sources")
    citees = set(map(str, sources)) if isinstance(sources, list) else set()
    sienne = f.meta.get("id") == charge.get("id") or f.meta.get("reunion_id") == rid or citees == {rid}
    return sienne and citees <= {rid} and not modifie_a_la_main(texte)


class Travailleur:
    def __init__(
        self,
        cfg: Config,
        client: ClientIA | None = None,
        moteur: Callable[[], transcription.Moteur] | None = None,
        empreintes: voix.Empreintes | None = None,
    ) -> None:
        self.cfg = cfg
        self.client = client if client is not None else depuis_config(cfg)
        self._creer_moteur = moteur or (
            lambda: transcription.Whisper(cfg.modeles / f"whisper-{cfg.modele_whisper}", cfg.coeurs)
        )
        self._moteur: transcription.Moteur | None = None
        self._empreintes = empreintes
        self._surveillance = importer.Surveillance(cfg.notes)
        self.arret = threading.Event()

    # --- Boucles ---

    def lancer(self, vivant: Path | None = None) -> None:
        fils = [threading.Thread(target=self._boucle, args=(g,), daemon=True) for g in (LOURDES, LEGERES)]
        # La purge du son n'attend jamais la lecture d'un dossier de notes
        fils.append(threading.Thread(target=self._boucle_purge, daemon=True))
        for f in fils:
            f.start()
        c = base.connecter(self.cfg.base)
        while not self.arret.is_set():
            try:
                self.entretenir(c)
            except Exception as e:
                journal.error("entretien erreur=%s", type(e).__name__)
            if vivant and all(f.is_alive() for f in fils):
                vivant.touch()
            self.arret.wait(PERIODE_S)

    def _boucle_purge(self) -> None:
        c = base.connecter(self.cfg.base)
        while not self.arret.is_set():
            try:
                self.purger(c)
            except Exception as e:
                journal.error("purge erreur=%s ligne=%s", type(e).__name__, _ligne(e))
            self.arret.wait(PERIODE_S)

    def _boucle(self, genres: tuple[str, ...]) -> None:
        c = base.connecter(self.cfg.base)
        while not self.arret.is_set():
            try:
                fait = self.une_tache(c, genres)
            except sqlite3.OperationalError as e:
                journal.error("base occupée erreur=%s", type(e).__name__)
                fait = False
            if not fait:
                self.arret.wait(0.5)

    def tout(self, c: sqlite3.Connection, maximum: int = 10_000) -> int:
        """Vide la file, puis rend la main (tests, démonstration)."""
        n = 0
        while n < maximum and self.une_tache(c, LEGERES + LOURDES):
            n += 1
        return n

    def une_tache(self, c: sqlite3.Connection, genres: tuple[str, ...]) -> bool:
        t = taches.reserver(c, genres)
        if t is None:
            return False
        ctx = Contexte.systeme("travailleur", t.espace_id)
        debut = time.monotonic()
        try:
            if t.genre == "abandon":
                self._echec(c, ctx, t, "arrets_repetes")
                return True
            with self._bail(t.id):
                getattr(self, f"_{t.genre}")(c, ctx, t)
            taches.finir(c, t.id)
            journal.info("tâche finie genre=%s id=%d duree=%.1f", t.genre, t.id, time.monotonic() - debut)
        except Introuvable:
            # La réunion a été supprimée entre-temps
            taches.finir(c, t.id)
        except Invalide as e:
            taches.echouer(c, t, e.code, definitif=True)
            self._echec(c, ctx, t, e.code)
            journal.warning("tâche refusée genre=%s id=%d code=%s", t.genre, t.id, e.code)
        except Exception as e:
            # Le message d'une exception peut contenir du texte de réunion : seul son type est noté
            if c.in_transaction:
                c.execute("ROLLBACK")
            if taches.echouer(c, t, type(e).__name__, definitif=False):
                self._echec(c, ctx, t, "erreur_interne")
            journal.error(
                "tâche en erreur genre=%s id=%d erreur=%s ligne=%s", t.genre, t.id, type(e).__name__, _ligne(e)
            )
        return True

    @contextmanager
    def _bail(self, tache_id: int) -> Iterator[None]:
        fini = threading.Event()

        def prolonger() -> None:
            c = base.connecter(self.cfg.base)
            while not fini.wait(taches.BAIL / 3):
                taches.prolonger(c, tache_id)
            c.close()

        f = threading.Thread(target=prolonger, daemon=True)
        f.start()
        try:
            yield
        finally:
            fini.set()
            f.join()

    def _echec(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache, code: str) -> None:
        genre, objet = str(t.charge["genre"]) if t.genre == "abandon" else t.genre, t.objet
        if genre in ("transcrire", "analyser"):
            try:
                reunions.avancer(c, ctx, objet, "echec", erreur=code)
            except Introuvable:
                return
        elif genre == "executer":
            try:
                propositions.execution_echouee(c, ctx, objet, code)
            except Introuvable:
                return
        elif genre == "importer":
            envois.refuser(c, objet, code)
            (self.cfg.audio / objet).unlink(missing_ok=True)
        elif genre in ("corriger", "statut", "retirer"):
            coffre = self._coffre(c, ctx, t.espace_id)
            savoir.signaler(c, ctx, t.espace_id, objet, coffre, t.charge.get("avant", {}), code)

    def _coffre(self, c: sqlite3.Connection, ctx: Contexte, eid: str) -> Coffre:
        return Coffre(self.cfg.savoir, str(espaces.lire(c, ctx, eid)["dossier"]))

    # --- Tâches ---

    def _transcrire(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache) -> None:
        rid, envoi = t.objet, str(t.charge["envoi"])
        source, pcm = self.cfg.audio / envoi, self.cfg.audio / f"{envoi}.pcm"
        if reunions.lire(c, ctx, rid)["etat"] in ("analyse", "prete"):
            # Arrêt juste après la fin de la transcription : il ne restait que le son à effacer
            self._effacer_sons(c, ctx, rid)
            return
        if not source.is_file():
            raise Invalide("audio_expire")
        reunions.avancer(c, ctx, rid, "transcription")
        if not pcm.is_file():
            temporaire = self.cfg.audio / f"{envoi}.part"
            try:
                duree = audio.decoder(source, temporaire, self.cfg.audio_duree_min * 60)
                temporaire.replace(pcm)
            finally:
                temporaire.unlink(missing_ok=True)
            reunions.avancer(c, ctx, rid, "transcription", 0.02, duree=duree)
        if self._moteur is None:
            self._moteur = self._creer_moteur()

        def enregistrer(i: int, total: int, repliques: list[reunions.Replique], langue: str) -> None:
            if not source.is_file():
                raise Invalide("audio_expire")
            reunions.annoncer_troncons(c, ctx, rid, total)
            reunions.ajouter_troncon(c, ctx, rid, i, repliques)
            reunions.avancer(c, ctx, rid, "transcription", 0.95 * (i + 1) / total, langue=langue or None)

        langue = str(reunions.lire(c, ctx, rid)["langue"]) or None
        transcription.transcrire(
            self._moteur, pcm, langue, str(espaces.lire(c, ctx, t.espace_id)["vocabulaire"]),
            reunions.troncons_faits(c, ctx, rid), enregistrer,
        )  # fmt: skip
        phrases = _lues(c, ctx, rid)
        if not phrases:
            self._effacer_sons(c, ctx, rid)
            raise Invalide("audio_sans_parole")
        phrases = self._separer(pcm, phrases, str(espaces.lire(c, ctx, t.espace_id)["langue"]))
        with base.transaction(c):
            reunions.remplacer_repliques(c, ctx, rid, transcription.reunir(phrases))
            reunions.avancer(c, ctx, rid, "analyse", 1.0)
            taches.ajouter(c, "analyser", t.espace_id, rid)
        # Transcription enregistrée : le son n'a plus de raison d'exister
        self._effacer_sons(c, ctx, rid)

    def _separer(self, pcm: Path, phrases: list[reunions.Replique], langue: str) -> list[reunions.Replique]:
        """Sans modèle de voix, ou s'il échoue, le texte reste attribué aux « Participants » : rien n'est perdu."""
        dossier = self.cfg.modeles / "wespeaker"
        if not self.cfg.separer_voix or (self._empreintes is None and not dossier.is_dir()):
            return phrases
        try:
            if self._empreintes is None:
                self._empreintes = voix.WeSpeaker(dossier, self.cfg.coeurs)
            return transcription.separer(self._empreintes, pcm, phrases, "Speaker" if langue == "en" else "Intervenant")
        except Exception as e:
            journal.error("voix non séparées erreur=%s ligne=%s", type(e).__name__, _ligne(e))
            return phrases

    def _analyser(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache) -> None:
        reunions.avancer(c, ctx, t.objet, "analyse", 1.0)
        corrigee = any(x["origine"] for x in reunions.repliques(c, ctx, t.objet))
        if reunions.incomplete(c, ctx, t.objet) and not corrigee:
            # Son expiré en route : les phrases déjà lues n'ont pas été réunies en paragraphes
            reunions.remplacer_repliques(c, ctx, t.objet, transcription.reunir(_lues(c, ctx, t.objet)))
        relire = bool(t.charge.get("relire")) and self.client is not None
        try:
            chaine.analyser(c, ctx, self.cfg, self.client, t.objet, relire)
        finally:
            if relire and self.client:
                # Demandée pour cette réunion seulement : sa mémoire est rendue aussitôt
                self.client.liberer()
        manque = reunions.incomplete(c, ctx, t.objet)
        reunions.avancer(c, ctx, t.objet, "prete", 1.0, erreur="texte_incomplet" if manque else None)

    def _reporting(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache) -> None:
        coffre = self._coffre(c, ctx, t.espace_id)
        chaine.reporting(c, ctx, self.cfg, self.client, t.espace_id, t.objet, coffre)

    def _documents(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache) -> None:
        chaine.rediger(c, ctx, t.objet)

    def _fiches(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache) -> None:
        chaine.fiches(c, ctx, t.espace_id, self._coffre(c, ctx, t.espace_id))

    def _executer(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache) -> None:
        sorties.executer(c, ctx, t.objet, self._coffre(c, ctx, t.espace_id))

    def _statut(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache) -> None:
        coffre = self._coffre(c, ctx, t.espace_id)
        changer_statut(coffre, t.objet, str(t.charge["statut"]))
        if f := coffre.lire(t.objet):
            savoir.indexer(c, ctx, t.espace_id, f)

    def _corriger(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache) -> None:
        coffre, langue = self._coffre(c, ctx, t.espace_id), str(espaces.lire(c, ctx, t.espace_id)["langue"])
        pid, avant = t.charge.get("id"), coffre.lire(t.objet)
        if pid and avant and avant.meta.get("id") != pid:
            return  # Le chemin sert maintenant à une autre fiche
        faits.corriger(coffre, t.objet, langue, dict(t.charge["champs"]))
        if f := coffre.lire(t.objet):
            savoir.indexer(c, ctx, t.espace_id, f)
        taches.ajouter(c, "fiches", t.espace_id, t.espace_id)

    def _retirer(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache) -> None:
        """reunion : effacement demandé avec une réunion supprimée. Seul ce qu'elle a écrit, tel quel, est effacé."""
        coffre, rid = self._coffre(c, ctx, t.espace_id), t.charge.get("reunion")
        chemin, ident = t.objet, str(t.charge.get("id") or "")
        if ident and coffre.lire_texte(chemin) is None:
            # Renommée ou déplacée depuis la dernière lecture du dossier
            savoir.synchroniser(c, ctx, t.espace_id, coffre)
            chemin = savoir.chemin_de(c, ctx, t.espace_id, ident) or chemin
        texte, f = coffre.lire_texte(chemin), coffre.lire(chemin) if chemin.endswith(".md") else None
        if texte is not None and rid and not _seule(f, texte, str(rid), t.charge):
            return
        if texte is not None and not rid and not t.charge.get("retouchee") and modifie_a_la_main(texte):
            raise Invalide("fiche_retouchee")
        coffre.effacer(chemin)
        savoir.oublier(c, ctx, t.espace_id, chemin)
        savoir.retablir_remplacees(c, ctx, t.espace_id, chemin, coffre)
        pid = str(f.meta.get("id") or "") if f else ""
        propositions.retirer(c, ctx, t.espace_id, chemin, pid, str(t.charge.get("de") or rid or ""))
        taches.ajouter(c, "fiches", t.espace_id, t.espace_id)

    def _importer(self, c: sqlite3.Connection, ctx: Contexte, t: taches.Tache) -> None:
        """Note ou base Meetily déposée : importée, puis effacée (elle peut contenir des clés d'API)."""
        chemin = self.cfg.audio / t.objet
        if t.charge["type"] == "meetily":
            rid = importer.base_meetily(c, ctx, t.espace_id, chemin)[0][0]
        else:
            rid, _ = importer.note(c, ctx, t.espace_id, chemin, None, str(t.charge["nom"]))
        envois.rattacher(c, t.objet, rid)
        # Effacé ici ou dans _echec, jamais avant un nouvel essai
        chemin.unlink(missing_ok=True)

    # --- Entretien ---

    def entretenir(self, c: sqlite3.Connection) -> None:
        """La purge du son passe d'abord, et une étape en erreur n'arrête pas les autres."""
        etapes: list[Callable[[], object]] = [lambda: self.purger(c), lambda: self._surveillance.passer(c)]
        etapes += [partial(self._synchroniser, c, eid) for eid in espaces.identifiants(c)]
        for etape in etapes:
            try:
                etape()
            except Exception as e:
                journal.error("entretien erreur=%s ligne=%s", type(e).__name__, _ligne(e))

    def _synchroniser(self, c: sqlite3.Connection, eid: str) -> None:
        ctx = Contexte.systeme("travailleur", eid)
        savoir.synchroniser(c, ctx, eid, self._coffre(c, ctx, eid))

    def _effacer_sons(self, c: sqlite3.Connection, ctx: Contexte, rid: str) -> None:
        """Tous les envois de la réunion : un même son a pu être envoyé deux fois après un échec."""
        for envoi in envois.de_reunion(c, ctx, rid):
            self._effacer(envoi)

    def _effacer(self, envoi: str) -> None:
        for suffixe in (".pcm", ".part", ""):
            (self.cfg.audio / f"{envoi}{suffixe}").unlink(missing_ok=True)

    def purger(self, c: sqlite3.Connection) -> int:
        """Efface tout son plus vieux que le délai réglé, quel que soit l'état, et tout fichier inconnu."""
        n = 0
        for envoi, espace_id, rid in envois.expires(c, time.time() - self.cfg.audio_heures * 3600):
            presents = [p for s in ("", ".pcm", ".part") if (p := self.cfg.audio / f"{envoi}{s}").exists()]
            n += len(presents)
            self._effacer(envoi)
            envois.oublier(c, envoi)
            if rid and presents:
                ctx = Contexte.systeme("purge", espace_id)
                if reunions.lire(c, ctx, rid)["etat"] in ("attente", "transcription"):
                    reunions.avancer(c, ctx, rid, "echec", erreur="audio_expire")
        connus = envois.connus(c)
        for p in self.cfg.audio.iterdir():
            if p.is_file() and p.name.split(".")[0] not in connus and time.time() - p.stat().st_mtime > 60:
                p.unlink(missing_ok=True)
                n += 1
        if n:
            journal.info("son purgé fichiers=%d", n)
        return n


def _ligne(e: BaseException) -> str:
    """Endroit de l'erreur dans notre code, sans son message."""
    t, ici = e.__traceback__, "?"
    while t:
        nom = t.tb_frame.f_code.co_filename
        if "lowsper_hub" in nom:
            ici = f"{Path(nom).name}:{t.tb_lineno}"
        t = t.tb_next
    return ici
