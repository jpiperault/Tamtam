-- 1.19 : une longue vidéo (5 à 20 min) découpée en plusieurs vidéos courtes, chacune avec son post.

-- Envoi par morceaux d'un gros fichier : reprend là où il s'est arrêté. Le fichier attend dans /data/uploads.
CREATE TABLE IF NOT EXISTS uploads (
    id          BIGSERIAL PRIMARY KEY,
    project_id  BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    token       TEXT NOT NULL UNIQUE,
    filename    TEXT NOT NULL DEFAULT '',
    size        BIGINT NOT NULL,
    received    BIGINT NOT NULL DEFAULT 0,
    created_by  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Une série : la longue vidéo, ses réglages, l'analyse, les extraits choisis.
-- status : queued (analyse en attente), analysing, review (extraits à valider), producing (vidéos en fabrication),
-- done, error.
CREATE TABLE IF NOT EXISTS video_series (
    id          BIGSERIAL PRIMARY KEY,
    project_id  BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    media_id    BIGINT REFERENCES media(id) ON DELETE SET NULL,
    title       TEXT NOT NULL DEFAULT '',
    settings    JSONB NOT NULL,
    status      TEXT NOT NULL DEFAULT 'queued'
                CHECK (status IN ('queued', 'analysing', 'review', 'producing', 'done', 'error')),
    progress    SMALLINT NOT NULL DEFAULT 0,
    error       TEXT NOT NULL DEFAULT '',
    note        TEXT NOT NULL DEFAULT '',
    source      TEXT NOT NULL DEFAULT '',
    analysis    JSONB,
    clips       JSONB NOT NULL DEFAULT '[]',
    schedule_note TEXT NOT NULL DEFAULT '',
    queued_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS video_series_project ON video_series (project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS video_series_queue ON video_series (queued_at) WHERE status = 'queued';

-- Extrait d'une série : la vidéo et le post qui en viennent. Les deux restent normaux (modifiables, supprimables).
ALTER TABLE videos ADD COLUMN IF NOT EXISTS series_id BIGINT REFERENCES video_series(id) ON DELETE SET NULL;
ALTER TABLE videos ADD COLUMN IF NOT EXISTS clip SMALLINT;
CREATE INDEX IF NOT EXISTS videos_series ON videos (series_id) WHERE series_id IS NOT NULL;
ALTER TABLE posts ADD COLUMN IF NOT EXISTS series_id BIGINT REFERENCES video_series(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS posts_series ON posts (series_id) WHERE series_id IS NOT NULL;
