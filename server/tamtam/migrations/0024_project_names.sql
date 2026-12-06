-- 1.26 : nom du projet par langue (ex. {"en": "Think You Know…?"}) ; name reste le nom par défaut.
ALTER TABLE projects ADD COLUMN IF NOT EXISTS names JSONB NOT NULL DEFAULT '{}';
-- Langue des textes d'une vidéo, pour afficher le bon nom sur l'écran de fin ('' = nom par défaut).
ALTER TABLE videos ADD COLUMN IF NOT EXISTS language TEXT NOT NULL DEFAULT '';
