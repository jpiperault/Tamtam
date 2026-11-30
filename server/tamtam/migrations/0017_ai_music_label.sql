-- 1.14.1 : média contenant une musique composée par une IA, pour l'indiquer sur TikTok. La trace reste si le scénario
-- est supprimé. Les vidéos « done » ont bien été fabriquées avec le morceau enregistré ; pour les autres, on ne sait pas.
ALTER TABLE media ADD COLUMN IF NOT EXISTS ai_music BOOLEAN NOT NULL DEFAULT false;
UPDATE media SET ai_music = true
WHERE id IN (SELECT result_id FROM videos WHERE status = 'done' AND music->>'license' = 'ai');
