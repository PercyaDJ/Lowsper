-- Une correction que le travailleur n'a pas pu écrire dans le fichier se voit sur la fiche.
ALTER TABLE fiches ADD COLUMN erreur TEXT NOT NULL DEFAULT '';
