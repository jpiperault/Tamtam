-- Avis et chiffres saisis par l'utilisateur : les seuls que les vidéos peuvent afficher.
ALTER TABLE projects ADD COLUMN IF NOT EXISTS reviews TEXT NOT NULL DEFAULT '';
ALTER TABLE projects ADD COLUMN IF NOT EXISTS figures TEXT NOT NULL DEFAULT '';
