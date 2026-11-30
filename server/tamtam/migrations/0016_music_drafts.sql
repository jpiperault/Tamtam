-- 1.14 : morceaux composés par Claude. Une proposition n'est vue que par la personne qui l'a demandée ; si elle la garde,
-- elle devient un morceau normal (licence « ai »). Les fichiers sont dans /data/music, comme les autres morceaux.
ALTER TABLE music DROP CONSTRAINT IF EXISTS music_license_check;
ALTER TABLE music ADD CONSTRAINT music_license_check CHECK (license IN ('cc0', 'by', 'paid', 'own', 'ai'));
CREATE TABLE IF NOT EXISTS music_drafts (
    id          BIGSERIAL PRIMARY KEY,
    token       TEXT NOT NULL UNIQUE,
    title       TEXT NOT NULL,
    mood        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    duration_s  REAL NOT NULL,
    size        BIGINT NOT NULL,
    created_by  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
