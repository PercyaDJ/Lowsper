-- Texte d'origine d'une réplique corrigée par une personne, NULL si elle n'a pas été touchée
ALTER TABLE repliques ADD COLUMN origine TEXT;
-- Index des fiches : de quoi relier les réunions entre elles
ALTER TABLE fiches ADD COLUMN reunion_id TEXT NOT NULL DEFAULT '';
ALTER TABLE fiches ADD COLUMN rang INTEGER NOT NULL DEFAULT 0;
ALTER TABLE fiches ADD COLUMN reports INTEGER NOT NULL DEFAULT 0;
-- Fiches déjà indexées : relues au prochain passage, pour remplir ces colonnes
UPDATE fiches SET empreinte='';
-- Rapprochements qu'une personne a écartés : ils ne reviennent pas
CREATE TABLE rapprochements_ecartes (
  espace_id TEXT NOT NULL REFERENCES espaces(id) ON DELETE CASCADE,
  cle TEXT NOT NULL,
  PRIMARY KEY (espace_id, cle)
);
