-- Comptes ------------------------------------------------------------------------------------------
CREATE TABLE utilisateurs (
  id TEXT PRIMARY KEY,
  identifiant TEXT NOT NULL UNIQUE COLLATE NOCASE,
  nom TEXT NOT NULL,
  empreinte TEXT,                       -- Argon2id ; NULL tant que le compte n'est pas activé
  admin INTEGER NOT NULL DEFAULT 0,
  actif INTEGER NOT NULL DEFAULT 1,
  cree_le TEXT NOT NULL
);
-- Jetons à usage unique : premier administrateur (utilisateur NULL), activation, nouveau mot de passe
CREATE TABLE jetons_uniques (
  empreinte TEXT PRIMARY KEY,
  utilisateur_id TEXT REFERENCES utilisateurs(id) ON DELETE CASCADE,
  expire_le REAL NOT NULL
);
CREATE TABLE sessions (
  empreinte TEXT PRIMARY KEY,
  utilisateur_id TEXT NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
  csrf TEXT NOT NULL,
  cree_le REAL NOT NULL,
  vue_le REAL NOT NULL,
  expire_le REAL NOT NULL
);
CREATE TABLE tentatives (cle TEXT NOT NULL, quand REAL NOT NULL);
CREATE INDEX tentatives_cle ON tentatives(cle, quand);

-- Espaces et droits --------------------------------------------------------------------------------
CREATE TABLE espaces (
  id TEXT PRIMARY KEY,
  nom TEXT NOT NULL UNIQUE COLLATE NOCASE,
  dossier TEXT NOT NULL UNIQUE,         -- sous-dossier de savoir/, figé à la création
  dossier_notes TEXT,                   -- sous-dossier surveillé de notes/, NULL : aucun
  langue TEXT NOT NULL DEFAULT 'fr' CHECK (langue IN ('fr', 'en')),
  vocabulaire TEXT NOT NULL DEFAULT '', -- noms et sigles donnés à la transcription
  cree_le TEXT NOT NULL
);
CREATE TABLE membres (
  espace_id TEXT NOT NULL REFERENCES espaces(id) ON DELETE CASCADE,
  utilisateur_id TEXT NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('lecteur', 'membre', 'administrateur')),
  PRIMARY KEY (espace_id, utilisateur_id)
);
CREATE TABLE jetons_api (
  id TEXT PRIMARY KEY,
  empreinte TEXT NOT NULL UNIQUE,
  nom TEXT NOT NULL,
  utilisateur_id TEXT NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
  espace_id TEXT NOT NULL REFERENCES espaces(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('lecteur', 'membre')),
  cree_le TEXT NOT NULL,
  expire_le REAL NOT NULL,
  revoque INTEGER NOT NULL DEFAULT 0
);

-- Journal : ajout seul, chaîné par empreinte -------------------------------------------------------
CREATE TABLE journal (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quand TEXT NOT NULL,
  acteur TEXT NOT NULL,
  action TEXT NOT NULL,
  espace_id TEXT,
  objet TEXT,
  details TEXT NOT NULL,
  precedente TEXT NOT NULL,
  empreinte TEXT NOT NULL UNIQUE
);
CREATE INDEX journal_espace ON journal(espace_id, id);
CREATE TRIGGER journal_fige_maj BEFORE UPDATE ON journal
BEGIN SELECT RAISE(ABORT, 'journal en ajout seul'); END;
CREATE TRIGGER journal_fige_sup BEFORE DELETE ON journal
BEGIN SELECT RAISE(ABORT, 'journal en ajout seul'); END;

-- Réunions -----------------------------------------------------------------------------------------
CREATE TABLE reunions (
  id TEXT PRIMARY KEY,
  espace_id TEXT NOT NULL REFERENCES espaces(id) ON DELETE CASCADE,
  titre TEXT NOT NULL,
  date TEXT,                            -- AAAA-MM-JJ, NULL si inconnue
  heure TEXT,
  projet TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL CHECK (source IN ('audio', 'note', 'meetily')),
  cle_source TEXT NOT NULL,             -- identité stable de la source : pas de doublon
  empreinte_source TEXT NOT NULL,
  langue TEXT NOT NULL DEFAULT '',
  duree REAL,
  notes TEXT NOT NULL DEFAULT '',       -- notes tapées pendant la réunion
  etat TEXT NOT NULL CHECK (etat IN ('attente', 'transcription', 'analyse', 'prete', 'echec')),
  avancement REAL NOT NULL DEFAULT 0,
  troncons INTEGER NOT NULL DEFAULT 0,  -- morceaux de son déjà transcrits : reprise après arrêt
  troncons_total INTEGER NOT NULL DEFAULT 0,
  erreur TEXT,
  cree_par TEXT,
  cree_le TEXT NOT NULL,
  maj_le TEXT NOT NULL,
  UNIQUE (espace_id, cle_source)
);
-- Notes supprimées dans le Hub mais toujours dans le dossier surveillé : ne pas les réimporter.
-- Empreintes seulement : ni nom de fichier, ni texte.
CREATE TABLE notes_ecartees (
  espace_id TEXT NOT NULL REFERENCES espaces(id) ON DELETE CASCADE,
  empreinte TEXT NOT NULL,
  PRIMARY KEY (espace_id, empreinte)
);
CREATE INDEX reunions_espace ON reunions(espace_id, date);
CREATE TABLE repliques (
  reunion_id TEXT NOT NULL REFERENCES reunions(id) ON DELETE CASCADE,
  rang INTEGER NOT NULL,
  debut REAL NOT NULL,
  fin REAL,
  intervenant TEXT NOT NULL,
  texte TEXT NOT NULL,
  PRIMARY KEY (reunion_id, rang)
);
CREATE TABLE intervenants (
  reunion_id TEXT NOT NULL REFERENCES reunions(id) ON DELETE CASCADE,
  cle TEXT NOT NULL,
  nom TEXT NOT NULL,
  PRIMARY KEY (reunion_id, cle)
);
CREATE TABLE envois (
  id TEXT PRIMARY KEY,
  espace_id TEXT NOT NULL REFERENCES espaces(id) ON DELETE CASCADE,
  utilisateur_id TEXT,
  nom TEXT NOT NULL,
  genre TEXT NOT NULL CHECK (genre IN ('audio', 'note', 'meetily')),
  taille INTEGER NOT NULL,
  recu INTEGER NOT NULL DEFAULT 0,
  empreintes TEXT NOT NULL DEFAULT '',  -- empreintes des morceaux reçus, à la suite
  options TEXT NOT NULL,
  reunion_id TEXT,
  termine INTEGER NOT NULL DEFAULT 0,
  erreur TEXT,
  cree_le REAL NOT NULL
);

-- Tâches longues -----------------------------------------------------------------------------------
CREATE TABLE taches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  genre TEXT NOT NULL,
  espace_id TEXT NOT NULL REFERENCES espaces(id) ON DELETE CASCADE,
  objet TEXT NOT NULL,
  charge TEXT NOT NULL DEFAULT '{}',
  etat TEXT NOT NULL DEFAULT 'attente' CHECK (etat IN ('attente', 'en_cours', 'finie', 'echec')),
  essais INTEGER NOT NULL DEFAULT 0,
  pas_avant REAL NOT NULL DEFAULT 0,
  bail REAL NOT NULL DEFAULT 0,         -- au-delà, la tâche est reprise (travailleur arrêté)
  erreur TEXT,
  cree_le REAL NOT NULL
);
CREATE INDEX taches_attente ON taches(etat, pas_avant);

-- Propositions : le seul endroit où un agent peut écrire -------------------------------------------
CREATE TABLE propositions (
  id TEXT PRIMARY KEY,
  espace_id TEXT NOT NULL REFERENCES espaces(id) ON DELETE CASCADE,
  reunion_id TEXT REFERENCES reunions(id) ON DELETE CASCADE,
  type TEXT NOT NULL CHECK (type IN
    ('decision', 'action', 'risque', 'question', 'fiche', 'compte_rendu', 'email', 'reporting', 'conflit')),
  agent TEXT NOT NULL,
  origine TEXT NOT NULL,
  etat TEXT NOT NULL CHECK (etat IN ('proposee', 'controlee', 'validee', 'modifiee', 'rejetee', 'executee')),
  perimee INTEGER NOT NULL DEFAULT 0,   -- la source a changé et la citation n'y est plus
  cle TEXT NOT NULL,
  contenu TEXT NOT NULL,
  contenu_final TEXT,
  citation TEXT,
  rang INTEGER,
  controles TEXT NOT NULL DEFAULT '{}',
  motif TEXT,
  commentaire TEXT,
  decide_par TEXT,
  decide_le TEXT,
  cree_le TEXT NOT NULL,
  UNIQUE (espace_id, cle),
  CHECK (etat IN ('proposee', 'controlee') OR decide_par IS NOT NULL),
  CHECK (type NOT IN ('decision', 'action', 'risque', 'question') OR citation IS NOT NULL)
);
CREATE INDEX propositions_etat ON propositions(espace_id, etat);
CREATE INDEX propositions_reunion ON propositions(reunion_id);
CREATE TRIGGER proposition_naissance BEFORE INSERT ON propositions
WHEN NEW.etat NOT IN ('proposee', 'controlee')
BEGIN SELECT RAISE(ABORT, 'une proposition naît sans décision'); END;
CREATE TRIGGER proposition_execution BEFORE UPDATE OF etat ON propositions
WHEN NEW.etat = 'executee' AND OLD.etat NOT IN ('validee', 'modifiee')
BEGIN SELECT RAISE(ABORT, 'execution sans validation'); END;
CREATE TABLE objections (
  proposition_id TEXT NOT NULL REFERENCES propositions(id) ON DELETE CASCADE,
  code TEXT NOT NULL,
  gravite INTEGER NOT NULL CHECK (gravite BETWEEN 1 AND 3), -- 1 à savoir, 2 à vérifier, 3 grave
  origine TEXT NOT NULL,
  cible TEXT,
  PRIMARY KEY (proposition_id, code)
);
CREATE TABLE executions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  proposition_id TEXT NOT NULL REFERENCES propositions(id) ON DELETE CASCADE,
  sortie TEXT NOT NULL,
  chemin TEXT NOT NULL,
  quand TEXT NOT NULL
);
CREATE TRIGGER execution_validee BEFORE INSERT ON executions
WHEN (SELECT etat FROM propositions WHERE id = NEW.proposition_id) NOT IN ('validee', 'modifiee', 'executee')
BEGIN SELECT RAISE(ABORT, 'execution sans validation'); END;
CREATE TABLE appels_ia (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quand TEXT NOT NULL,
  espace_id TEXT NOT NULL REFERENCES espaces(id) ON DELETE CASCADE,
  reunion_id TEXT,
  agent TEXT NOT NULL,
  modele TEXT NOT NULL,
  consigne TEXT NOT NULL,
  duree_ms INTEGER NOT NULL,
  jetons_entree INTEGER,
  jetons_sortie INTEGER,
  resultat TEXT NOT NULL,
  controles TEXT NOT NULL
);

-- Savoir : index des fichiers Markdown, reconstructible --------------------------------------------
CREATE TABLE fiches (
  espace_id TEXT NOT NULL REFERENCES espaces(id) ON DELETE CASCADE,
  chemin TEXT NOT NULL,
  type TEXT NOT NULL,
  titre TEXT NOT NULL,
  statut TEXT NOT NULL DEFAULT '',
  responsable TEXT NOT NULL DEFAULT '',
  echeance TEXT NOT NULL DEFAULT '',
  projet TEXT NOT NULL DEFAULT '',
  date TEXT NOT NULL DEFAULT '',
  reunion TEXT NOT NULL DEFAULT '',
  empreinte TEXT NOT NULL,
  PRIMARY KEY (espace_id, chemin)
);
