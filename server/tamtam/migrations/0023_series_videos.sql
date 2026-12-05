-- 1.21 : une série peut partir de plusieurs vidéos longues (5 au plus). media_id reste la première, pour l'appli
-- Android qui ne connaît qu'une vidéo par série.
ALTER TABLE video_series ADD COLUMN IF NOT EXISTS media_ids BIGINT[] NOT NULL DEFAULT '{}';
UPDATE video_series SET media_ids = ARRAY[media_id] WHERE media_id IS NOT NULL AND media_ids = '{}';
