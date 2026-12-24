-- Titre daté et unique d'une réunion, donné une fois : il nomme sa fiche et tous les liens vers elle.
ALTER TABLE reunions ADD COLUMN titre_unique TEXT NOT NULL DEFAULT '';
