-- 1.16 : apparence des vidéos promo. À part du scénario, comme la musique : l'appli Android renvoie le scénario entier
-- et l'effacerait. NULL = thème du scénario (punch, clair ou neon), sans autre réglage.
ALTER TABLE videos ADD COLUMN IF NOT EXISTS look JSONB;
