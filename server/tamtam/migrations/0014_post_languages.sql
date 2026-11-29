-- 1.12 : un post par langue. Les versions d'un même post partagent group_id ; chacune reste un post normal.
CREATE SEQUENCE IF NOT EXISTS post_groups_seq;
ALTER TABLE posts ADD COLUMN IF NOT EXISTS language TEXT NOT NULL DEFAULT '';   -- '' = langue non précisée
ALTER TABLE posts ADD COLUMN IF NOT EXISTS group_id BIGINT;
-- Empreinte des textes d'origine au moment de la traduction. NULL = version d'origine.
ALTER TABLE posts ADD COLUMN IF NOT EXISTS source_hash TEXT;
CREATE INDEX IF NOT EXISTS posts_group ON posts (group_id) WHERE group_id IS NOT NULL;
-- Langues proposées par défaut dans « Nouveau post » : la première est celle dans laquelle on écrit.
ALTER TABLE projects ADD COLUMN IF NOT EXISTS languages JSONB NOT NULL DEFAULT '[]';
