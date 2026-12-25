-- Une correction que le travailleur n'a pas pu écrire dans le fichier se voit sur la fiche.
ALTER TABLE fiches ADD COLUMN erreur TEXT NOT NULL DEFAULT '';
-- La proposition d'où vient la fiche, lue dans son en-tête : la fiche reste reconnue si elle change de nom.
ALTER TABLE fiches ADD COLUMN ident TEXT NOT NULL DEFAULT '';
CREATE INDEX fiches_ident ON fiches (espace_id, ident);
