-- 1.13 : musiques des vidéos promo, communes à tous les projets. Le fichier est dans /data/music.
CREATE TABLE IF NOT EXISTS music (
    id          BIGSERIAL PRIMARY KEY,
    token       TEXT NOT NULL UNIQUE,
    title       TEXT NOT NULL,
    author      TEXT NOT NULL DEFAULT '',
    license     TEXT NOT NULL CHECK (license IN ('cc0', 'by', 'paid', 'own')),
    source_url  TEXT NOT NULL DEFAULT '',     -- page du morceau, pour retrouver la preuve de la licence
    mood        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    duration_s  REAL NOT NULL,
    size        BIGINT NOT NULL,
    created_by  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Musique choisie : {id, title, author, license, source_url, volume, start}. À part du scénario : l'appli Android
-- renvoie le scénario entier sans la connaître et l'effacerait.
ALTER TABLE videos ADD COLUMN IF NOT EXISTS music JSONB;
