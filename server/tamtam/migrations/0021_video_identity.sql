-- 1.18 : identité des vidéos.
-- Tempo des morceaux composés par Claude (connu exactement) : les scènes peuvent changer sur les temps. NULL : inconnu.
ALTER TABLE music ADD COLUMN IF NOT EXISTS bpm REAL;
ALTER TABLE music_drafts ADD COLUMN IF NOT EXISTS bpm REAL;
-- Police du projet (fichier dans /data/fonts), avec la licence déclarée par la personne qui l'a envoyée.
ALTER TABLE projects ADD COLUMN IF NOT EXISTS font_token TEXT;
ALTER TABLE projects ADD COLUMN IF NOT EXISTS font_ext TEXT;
ALTER TABLE projects ADD COLUMN IF NOT EXISTS font_name TEXT NOT NULL DEFAULT '';
ALTER TABLE projects ADD COLUMN IF NOT EXISTS font_license TEXT NOT NULL DEFAULT '';
-- « Mon thème » : apparence enregistrée pour le projet. Thème des nouvelles vidéos : '' = trois thèmes différents,
-- un thème, ou 'mien' pour « Mon thème ».
ALTER TABLE projects ADD COLUMN IF NOT EXISTS my_look JSONB;
ALTER TABLE projects ADD COLUMN IF NOT EXISTS video_theme TEXT NOT NULL DEFAULT '';
