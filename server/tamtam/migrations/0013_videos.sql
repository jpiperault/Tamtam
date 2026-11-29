-- 1.11 : vidéos promo. Une ligne par scénario ; result_id = la vidéo fabriquée, rangée dans la médiathèque.
-- media : caractéristiques des médias choisis, par identifiant de scénario (« m12 » = média 12).
CREATE TABLE IF NOT EXISTS videos (
    id         BIGSERIAL PRIMARY KEY,
    project_id BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    scenario   JSONB NOT NULL,
    media      JSONB NOT NULL,
    logo_id    BIGINT REFERENCES media(id) ON DELETE SET NULL,
    source     TEXT NOT NULL DEFAULT '',
    notes      JSONB NOT NULL DEFAULT '[]',
    status     TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'queued', 'rendering', 'done', 'error')),
    progress   SMALLINT NOT NULL DEFAULT 0,
    error      TEXT NOT NULL DEFAULT '',
    result_id  BIGINT REFERENCES media(id) ON DELETE SET NULL,
    queued_at  TIMESTAMPTZ,
    created_by BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS videos_project ON videos (project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS videos_queue ON videos (queued_at) WHERE status = 'queued';
