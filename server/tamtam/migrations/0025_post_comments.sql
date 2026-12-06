-- 1.27 : commentaires autorisés ou fermés, choisi pour chaque post (appliqué par les réseaux qui le permettent).
ALTER TABLE posts ADD COLUMN IF NOT EXISTS comments BOOLEAN NOT NULL DEFAULT true;
