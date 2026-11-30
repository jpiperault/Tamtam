-- 1.15 : préparation de plusieurs posts en parallèle.
-- Textes demandés à Claude en arrière-plan. La proposition attend ici : elle ne remplace jamais le texte toute seule.
CREATE TABLE IF NOT EXISTS post_tasks (
    id          BIGSERIAL PRIMARY KEY,
    post_id     BIGINT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    status      TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'error')),
    request     JSONB NOT NULL,
    result      JSONB,
    error       TEXT NOT NULL DEFAULT '',
    created_by  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Une seule demande ou proposition par post (donc par langue).
CREATE UNIQUE INDEX IF NOT EXISTS post_tasks_post ON post_tasks (post_id);

-- Post auquel ajouter la vidéo une fois fabriquée, et raison si elle n'a pas été ajoutée.
ALTER TABLE videos ADD COLUMN IF NOT EXISTS post_id BIGINT REFERENCES posts(id) ON DELETE SET NULL;
ALTER TABLE videos ADD COLUMN IF NOT EXISTS attach_note TEXT NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS videos_post ON videos (post_id) WHERE post_id IS NOT NULL;

-- Vidéos ajoutées par Tamtam à un post. before_at et after_at sont les dates de modification du post juste avant et
-- juste après : un écran de rédaction ouvert peut reprendre l'ajout sans perdre ce qui y est écrit.
CREATE TABLE IF NOT EXISTS post_attachments (
    id          BIGSERIAL PRIMARY KEY,
    post_id     BIGINT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    media_id    BIGINT NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    replaced_id BIGINT,                          -- ancien rendu de la même vidéo
    main        BOOLEAN NOT NULL,                -- faux : autre langue, qui suivait les médias de l'original
    credit      TEXT NOT NULL DEFAULT '',
    before_at   TIMESTAMPTZ NOT NULL,
    after_at    TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS post_attachments_post ON post_attachments (post_id, id);
