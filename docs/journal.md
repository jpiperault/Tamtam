# Journal

## 1.29.0 — 11 décembre 2026

- **Valider les posts d'une série avant qu'ils partent** : nouvelle case à l'étape « Les posts », cochée d'office.
  Quand les vidéos sont prêtes, rien n'est programmé : chaque post s'affiche avec sa vidéo et son texte entier, avec
  **Valider** (ce post seul) et **Tout valider**. Un post non validé reste en brouillon.
- Technique : `schedule.approve` des séries (absent = programmation automatique comme avant) ;
  `POST /series/{id}/schedule` accepte `post_ids` ; `items[].post.body` (texte entier).

## 1.28.0 — 9 décembre 2026

- **Séries en plusieurs langues** : à l'étape « Découpage », **Publier aussi en** ajoute jusqu'à 4 langues (celles de
  Projets → Langues sont cochées d'office). Claude écrit dans la langue principale puis traduit le texte affiché,
  le bouton de fin et les posts : une vidéo et un post par extrait et par langue, reliés comme dans « Nouveau post ».
  Les comptes réglés sur une langue reçoivent ses posts, les autres ceux de la langue principale ; les versions d'un
  même extrait partent à la même heure.
- Technique : réglage `languages` des séries (absent = une seule langue, comme avant) ; `items[].language` dans la
  réponse d'une série.

## 1.27.0 — 6 décembre 2026

- **Commentaires autorisés ou fermés** : case **Autoriser les commentaires** dans « Nouveau post ». Fermés, ils le
  sont sur X et Threads (seules les personnes citées peuvent répondre), Bluesky (personne) et TikTok. Instagram,
  Facebook, LinkedIn et YouTube ne le permettent pas depuis Tamtam : la case le dit. Dans **Publications**, bouton
  **Fermer / Rouvrir les commentaires** pour les posts publiés sur Bluesky.
- **Séries : le texte ne cache plus le jeu.** Claude regarde où sont les textes du jeu (question, réponses, score,
  chrono) et place le texte de chaque extrait en haut, en bas ou dans une bande au-dessus de la vidéo, qui est alors
  un peu réduite. Il évite aussi un texte qui ferait doublon avec une question déjà à l'écran. Réglable à la main
  avec **Position du texte** quand on valide les extraits. Les vidéos promo peuvent aussi utiliser cette bande.
- Technique : champ `comments` des posts (absent = inchangé, oui pour un nouveau post) et
  `POST /posts/{id}/comments` `{enabled}` → post complet + `changed`, `unchanged`, `errors` par réseau. Extraits
  de série : champ `place` (`haut`, `bas`, `bande` ; absent = la position déjà enregistrée est gardée).

## 1.26.0 — 6 décembre 2026

- **Nom du projet par langue** : dans **Projets → Modifier**, un nom pour chaque langue où l'appli a un nom traduit.
  Claude l'utilise dans les posts, campagnes, traductions, réponses aux commentaires, vidéos promo et séries de
  cette langue, et l'écran de fin des vidéos l'affiche.
- **Série sur les créneaux du projet** : dans l'étape « Les posts » d'une vidéo longue, **Rythme → Créneaux du
  projet** donne à chaque post le prochain créneau libre, comme une campagne (choisi d'office si le projet a des
  créneaux). « Tous les N jours » reste possible.
- Technique : champ `names` du projet (`{"en": "Think You Know…?"}`), lu dans `GET /projects`, écrit par
  `PATCH /projects/{id}` (langue absente = inchangée, nom vide = langue retirée, 80 caractères au plus, langues de
  `GET /ai/languages`). Les vidéos gardent leur langue (`language`) pour l'écran de fin. `schedule.mode` des séries :
  `"days"` (par défaut, comme avant) ou `"slots"` (créneaux libres du projet ; 422 si le projet n'en a pas).

## 1.25.0 — 5 décembre 2026

- **Changer la date au doigt** : bouton à flèches sur chaque post du calendrier (toujours visible sur téléphone, au
  survol sur ordinateur) et bouton **Changer la date** dans Publications. Une fenêtre propose les heures, puis
  **Annuler** reste possible.
- **Vidéo promo** et **Musiques** dans le menu (et Vidéo promo dans le bouton Créer).
- **Heures proposées** sous « Programmer » : prochains créneaux libres du projet et meilleurs moments d'après les
  statistiques, en un clic.
- **Publications** : 50 posts à la fois avec **Afficher 50 posts de plus**. La liste se charge en quelques requêtes au
  lieu d'une série de requêtes par post (plus rapide avec beaucoup de posts).
- Technique : `offset` dans `GET /posts` (tri stable par date puis identifiant).

Vérifié : tests du serveur (dont un nouveau pour la pagination et le contenu identique à la lecture d'un post),
contrôles dans le navigateur : menu, page Musiques, Vidéo promo, heures proposées, « Afficher plus », changer la date
depuis Publications, au doigt dans le calendrier puis Annuler, téléphone sans débordement, aucune erreur.
**Pas encore vérifié** : sur un vrai téléphone et sur Hangar.

## 1.24.0 — 5 décembre 2026

Refonte, lots 2 et 3.

- **Nouveau post** : les boutons restent en bas de l'écran avec un rappel (comptes, moment de l'envoi, points à
  corriger). Le bouton Publier n'est plus grisé sans explication : un clic montre les points à corriger, sans rien
  envoyer. L'aperçu se choisit par onglets, un compte à la fois.
- **Vidéo longue** : la création d'une série se fait en 3 étapes (Vidéos, Découpage et apparence, Publication) avec un
  résumé à côté et la raison affichée quand on ne peut pas continuer.
- **Calendrier** : vues Semaine et Mois, glisser-déposer d'un post sur un autre jour (avec Annuler), créneaux libres
  du projet affichés et cliquables.
- **Publications** : recherche dans les textes, filtre par réseau, sélection de plusieurs posts pour les supprimer
  ou les réessayer, Annuler après une suppression, messages clairs quand la liste est vide.
- **Recherche rapide Ctrl K** : pages, projets, mode sombre et posts.
- **Mode sombre au choix** : Clair, Sombre ou Système dans le menu du compte.
- Technique : `q` (texte) et `platform` dans `GET /posts`, nouvelle route `PATCH /posts/{id}/schedule`
  (`scheduled_at` seulement, refuse un post publié et une date passée sauf pour un brouillon). `date` dans
  `#/nouveau?date=` accepte aussi une heure (`2026-12-08T18:30`).

Vérifié : tests du serveur (dont un nouveau pour la recherche et le changement de date), contrôles dans le navigateur
sur ordinateur et téléphone : thème, Ctrl K, points à corriger, recherche, sélection, Annuler puis suppression,
glisser-déposer et Annuler, vue mois, assistant en 3 étapes, aucun débordement ni erreur.
**Pas encore vérifié** : sur un vrai téléphone et sur Hangar ; le glisser-déposer au doigt n'existe pas (souris seulement).

## 1.23.0 — 5 décembre 2026

- **Refonte, lot 1** : une page **Accueil** remplace Publications comme première page. Elle montre ce qui est à
  traiter (échecs, posts à valider, commentaires), les posts des 3 prochains jours et les chiffres des 7 derniers
  jours, avec des raccourcis pour créer.
- **Menu rangé par usage** : Créer, Planifier, Échanger, Analyser, Réglages.
- **Barre du haut** : choix du projet (menu avec les initiales de chaque projet), bouton **Créer**, cloche des choses
  à traiter, menu du compte (profil, administration, aide, déconnexion).
- **Téléphone** : onglets en bas (Accueil, Calendrier, Créer, Boîte, Plus) au lieu du menu qui prenait le haut de
  l'écran.
- Publications a maintenant sa propre adresse `#/publications`. Les anciennes adresses `#/?status=…` (courriels
  déjà envoyés) y mènent toujours ; les nouveaux courriels utilisent la nouvelle.
- Correction : ouvrir Publications avec un autre filtre depuis la cloche ou un lien met bien le filtre à jour.

Vérifié : 117 tests, contrôles dans le navigateur sur ordinateur et écran de téléphone (menus, changement de projet,
post programmé visible dans « À venir », anciennes adresses, aucun débordement, aucune erreur).
**Pas encore vérifié** : sur un vrai téléphone et sur Hangar.

## 1.22.0 — 5 décembre 2026

- **Musique dans les vidéos d'une série**, comme pour une vidéo promo : chaque vidéo courte reçoit un morceau de la
  bibliothèque (un différent par vidéo quand c'est possible, selon le thème). Avant, seules les vidéos promo en
  avaient. Deux cases dans « L'apparence » : **Ajouter une musique** et **Garder le son des vidéos** (la musique
  baisse quand on entend le jeu). Bouton **Mes musiques** pour ajouter des morceaux sans quitter la page.
- Sur la page d'une série, **Musique** sous chaque vidéo prête (post encore en brouillon) : changer de morceau, de
  volume ou de début, ou l'enlever, puis **Refaire la vidéo**. La nouvelle vidéo remplace l'ancienne dans le post.
- Le crédit CC BY et la mention TikTok « musique IA » sont ajoutés comme pour une vidéo promo.
- Technique : `music` et `sound` dans `POST /projects/{id}/series` (vrais par défaut, y compris depuis l'appli
  Android), `music` dans chaque élément de `items`. Les séries créées avant gardent leurs vidéos sans musique.

Vérifié : 117 tests, 11 contrôles dans le navigateur : cases et bouton « Mes musiques », musique posée
automatiquement sur une vraie série, musique enlevée puis vidéo refaite (environ 4 min), téléphone, aucune erreur.
**Pas encore vérifié** : écoute du résultat sur Hangar avec tes vrais morceaux, appli Android.

## 1.21.0 — 5 décembre 2026

- **Plusieurs vidéos longues dans une même série** : ajoutez jusqu'à 5 vidéos (60 min en tout), envoyées ou prises
  dans la médiathèque. Claude les regarde toutes ensemble et choisit les meilleurs moments, d'où qu'ils viennent
  (2 à 12 extraits). Chaque extrait devient une vidéo courte avec son post, programmé automatiquement comme avant.
- Sur la page d'une série : une frise par vidéo, et pour chaque extrait la vidéo d'où il vient (modifiable avant la
  fabrication).
- Sans Claude, le repérage automatique partage les extraits entre les vidéos selon leur durée, et trouve aussi des
  extraits dans une vidéo sans changement de plan.
- Technique : migration 0023 (`video_series.media_ids`), `media_ids` dans `POST /projects/{id}/series` (`media_id`
  reste accepté), `videos` dans la réponse (`video` reste la première), `video` (place dans la liste, à partir de 0)
  dans chaque extrait. L'appli Android 0.10 continue de marcher avec une vidéo ; pour une série de plusieurs vidéos,
  `PUT /series/{id}/clips` sans `video` est refusé (409) pour ne pas mélanger les extraits.

Vérifié : 117 tests, 13 contrôles dans le navigateur avec deux vraies vidéos (10 min et 3 min) : envoi des deux,
analyse en 118 s, une frise par vidéo, extrait déplacé d'une vidéo à l'autre, 2 vidéos fabriquées (environ 5 min
chacune), téléphone, aucune erreur. **Pas encore vérifié** : choix des meilleurs moments par le vrai Claude sur
plusieurs vidéos, 5 vidéos de 10 min sur Hangar (temps d'analyse attendu : 8 à 10 min).

## 1.20.0 — 5 décembre 2026

- **Langue des textes d'une vidéo** : en créant une vidéo promo ou en découpant une vidéo longue, choisissez la
  langue des textes affichés (10 langues). **Anglais par défaut** si rien n'est choisi, y compris depuis l'appli
  Android tant qu'elle ne propose pas ce choix. Claude écrit les textes dans cette langue même si la présentation du
  projet est en français ; les avis et chiffres saisis restent tels quels.
- L'appel à l'action proposé suit la langue (« Download the app », « Descarga la app »…). Un texte que vous avez tapé
  n'est jamais remplacé.
- Technique : champ `language` facultatif (défaut `en`) dans `POST /projects/{id}/videos` et `POST
  /projects/{id}/series`, `ai.DEFAULT_CTA`, `ai.cta_for`.

Vérifié : 116 tests, 7 contrôles dans le navigateur (anglais par défaut, appel à l'action traduit, texte saisi gardé,
japonais, téléphone). **Pas encore vérifié** : textes écrits par le vrai Claude dans une autre langue, rendu d'une
vidéo en japonais ou en chinois.

## 1.19.1 — 5 décembre 2026

- **Posts d'une vidéo longue mieux écrits** : Claude suit maintenant les mêmes règles que pour un post classique
  (accroche, emojis, hashtags et longueur propres à chaque réseau, appel à l'action). Chaque post raconte son extrait
  et parle de l'appli ou du jeu, au lieu d'une seule ligne.
- **Choix du ton** (Selon le projet, Enthousiaste, Pro, Décontracté, Humour) au moment de découper la vidéo, comme
  pour les campagnes.
- Technique : règles de rédaction partagées (`ai.WRITING_RULES`), champ `tone` facultatif dans `POST
  /projects/{id}/series` (l'appli Android n'a rien à changer), réponse de Claude jusqu'à 64 000 jetons.

## 1.19.0 — 5 décembre 2026

- **Vidéo longue → plusieurs posts** (page « Vidéo longue ») : une vidéo de 1 à 20 minutes est découpée en 2 à 8
  vidéos courtes, chacune avec son post. Claude choisit les extraits à partir d'une quarantaine d'images, des
  changements de plan et du volume du son, et écrit le texte affiché et le texte de chaque post (adapté par réseau).
  Sans Claude, les passages les plus animés sont repérés automatiquement.
- **Tout en arrière-plan** : analyse, fabrication des vidéos l'une après l'autre, ajout de chaque vidéo à son post,
  puis **programmation automatique** (heure, rythme, date de départ) quand tout est prêt. Validation des extraits
  facultative, sur une frise.
- **Envoi par morceaux** des grosses vidéos (800 Mo par défaut, `LONG_UPLOAD_MB`), repris après une coupure.
- La scène « plein écran » peut durer jusqu'à 30 s (un extrait continu, sans transition au milieu).
- Technique : migration 0022 (`uploads`, `video_series`, `videos.series_id`, `videos.clip`, `posts.series_id`),
  `video/series.py` (analyse ffmpeg, choix des extraits, scénarios, dates), `api/series.py` (envoi, séries, file
  d'analyse). Les vidéos et posts d'une série sont des vidéos et posts normaux : l'appli Android les voit et les
  modifie comme les autres.

Vérifié : 114 tests (dont 6 pour les séries : analyse, extraits, dates, envoi par morceaux, série complète jusqu'à la
programmation, validation à la main), 8 contrôles dans le navigateur avec une vraie vidéo de 10 min : envoi par
morceaux, analyse en 104 s (118 Mo de mémoire), 2 vraies vidéos fabriquées et ajoutées à leur post, posts programmés
tout seuls à 18 h les deux jours suivants, page lisible sur téléphone. **Pas encore vérifié** : choix des extraits
par le vrai Claude, vraie vidéo de 500 Mo envoyée vers Hangar (limite de taille du proxy), vraie appli Android,
Safari et Firefox.

## 1.18.0 — 4 décembre 2026

- **Mon thème** : enregistrez les réglages d'une vidéo (thème, couleurs, police, fond, cadre, format, logo…) et
  réutilisez-les en un clic. Chaque projet a un **thème par défaut** pour les nouvelles vidéos (« Mon thème » compris).
- **Votre police** : envoyez une police TTF, OTF, WOFF ou WOFF2 (4 Mo au plus) en indiquant sa licence. Tamtam vérifie
  qu'elle se lit et qu'elle contient les lettres du français (accents, œ, €).
- **Votre logo pendant la vidéo**, en haut à gauche ou à droite, sur toutes les scènes sauf l'écran de fin. Le
  contenu descend pour lui laisser la place.
- **Formats carré (1080 × 1080) et paysage (1920 × 1080)** en plus du vertical. En paysage, le texte est à gauche et
  le média à droite.
- **Changements de scène sur le tempo** : le tempo des morceaux composés par Claude est enregistré, et la fin de
  chaque scène peut tomber sur un temps de la musique (case à cocher). Le scénario enregistré ne change pas.
- Technique : migration 0021 (`music.bpm`, `music_drafts.bpm`, `projects.font_token`, `font_ext`, `font_name`,
  `font_license`, `my_look`, `video_theme`), `video/fonts.py` (police lue par FreeType dans un processus limité en
  mémoire et en temps), `look` gagne `format`, `badge` et `beat`. Ces réglages sont hors du scénario : l'appli
  Android ne peut pas les effacer.

Vérifié : 108 tests, 20 contrôles dans le navigateur (dont une vraie vidéo carrée de 15 s avec une police envoyée et
le logo pendant la vidéo). Vidéos verticales inchangées : 924 photos des 33 scènes × 14 apparences identiques avant et
après. Carré et paysage : aucun texte hors du cadre ni sous le logo, même très long ; contraste d'au moins 3 pour les
8 208 textes mesurés (minimum 3,02), après avoir aminci ou déplacé les décors d'Arcade, Papier découpé, Sport et Néon
dans ces formats. Mémoire hors cache sur une vidéo de 15 s (Punch) : 668 Mo en 1.17.0, 632 Mo en 1.18.0, 672 Mo avec
police envoyée et logo, 551 Mo en carré, 638 Mo en paysage. **Pas encore vérifié** : vrai Claude, vraie appli
Android, Hangar, Safari et Firefox, tempo avec un vrai morceau composé.

## 1.17.0 — 2 décembre 2026

- **8 nouveaux types de scènes** : capture qui défile, mosaïque de 2 à 4 médias, avant/après avec un rideau, liste
  animée, compte à rebours, cercle ou flèche sur un détail, avis et chiffre.
- **Sous-titres mot par mot** pour les scènes avec un média, et **plusieurs mises en page** pour l'accroche, le média
  dans un cadre, le texte seul, la liste, l'avis, le chiffre et l'écran de fin (3 écrans de fin au choix).
- **Avis et chiffres saisis par vous** dans le projet : ce sont les seuls que les vidéos peuvent afficher. Ceux que
  Claude propose sont comparés à vos lignes et retirés s'ils n'y sont pas ; Claude ne met jamais d'étoiles.
- Claude varie les types de scènes et les mises en page. Les scénarios types utilisent vos avis et chiffres, et une
  mosaïque à partir de 3 images.
- Technique : migration 0020 (`projects.reviews`, `projects.figures`), `video/proofs.py`, nouveaux champs de scène
  avec une valeur par défaut (`layout`, `words`, `media3`, `media4`, `start3`, `start4`, `items`, `label`, `label2`,
  `mark`, `stars`). Les anciens scénarios ne changent pas. L'appli Android affiche les nouvelles scènes comme inconnues
  et les renvoie telles quelles.

Vérifié : 103 tests dans l'image finale, 11 contrôles dans le navigateur pour les nouvelles scènes (dont une vraie
vidéo de 15 s avec liste, flèche et défilement) et les 23 contrôles de la 1.16.0. Le moteur dessine chaque nouvelle
scène et chaque variante sans erreur avec les 11 thèmes. Contraste d'au moins 3 pour les 6 354 textes mesurés (11
thèmes, 6 couleurs, fonds et polices), minimum 3,11 ; textes très longs sans dépassement. Mémoire hors cache sur une
vidéo de 15 s : 644 Mo contre 621 Mo avec les anciennes scènes (Punch), 628 contre 615 Mo (Bande dessinée). **Pas
encore vérifié** : scénarios écrits par le vrai Claude avec les nouvelles scènes, vraie appli Android, Hangar, Safari
et Firefox.

## 1.16.0 — 30 novembre 2026

- **8 nouveaux thèmes de vidéo**, en plus de Punch, Clair et Néon : Bande dessinée, Magazine, Arcade pixel, Dégradé
  doux, Sport, Papier découpé, Cinéma et Minimal. Chacun a sa police, son décor, ses cadres et ses mouvements.
- **Réglages par vidéo** : deux couleurs, police, fond (dont une image), cadre, arrivée du texte, transition et rythme.
  Le moteur corrige les couleurs pour garder les textes lisibles.
- **Aperçu de chaque scène** dans le navigateur, sans attendre la fabrication, comparaison des thèmes et
  **Surprends-moi**.
- **Claude choisit un thème** pour chaque scénario, en tenant compte des thèmes récents. Deux scénarios proposés
  ensemble n'ont jamais le même, sauf si vous en imposez un.
- Technique : migration 0019 (`videos.look`, à part du scénario pour l'appli Android), `video/look.py`, `PUT
  /videos/{id}/look`, `GET /videos/{id}/frames/{key}`, `/scene` et `/fonts` (même moteur pour l'aperçu et la vidéo).
  8 polices ajoutées sans modification depuis les paquets @fontsource 5.3.0, sous licence SIL Open Font License.

Vérifié : 97 tests dans l'image finale et 23 contrôles dans le navigateur en mode simulation, dont une vraie vidéo
(thème Papier découpé). Contraste d'au moins 3 pour les 2 838 textes mesurés (thèmes, fonds et secondes couleurs), sauf
ceux à contour noir de Bande dessinée, vérifiés à l'œil. Textes très longs sans dépassement avec les 110 combinaisons
de thème et de police. Punch, Clair et Néon : 28 moments comparés à l'ancien moteur sur 3 rendus de chaque version, avec
au moins une image identique à chaque fois (Chromium ne dessine pas toujours exactement la même). Mémoire hors cache :
512 à 591 Mo pour 6 thèmes mesurés sur la même vidéo courte, contre 558 Mo pour Punch. Bande dessinée demande 19 % de
calcul de plus que Punch, comme Néon (mesuré sur les maquettes). **Pas encore vérifié** : choix des thèmes par le vrai
Claude, aperçu dans Safari et Firefox, vraie appli Android, Hangar, toutes les combinaisons de réglages.

## 1.15.0 — 30 novembre 2026

- **Plusieurs posts en parallèle** : chaque post est enregistré automatiquement en brouillon. Un bandeau dans l'écran
  de rédaction et la page **En préparation** permettent de passer de l'un à l'autre et de voir où en est chacun.
- **Textes de Claude en arrière-plan** (deux demandes à la fois, les autres attendent). La proposition est gardée avec
  son post et ne remplace jamais le texte sans accord.
- **Chaque vidéo s'ajoute à son post** dès qu'elle est prête, avec le crédit de la musique si la licence l'exige. Une
  seule vidéo est fabriquée à la fois ; 20 peuvent attendre, au lieu de 5.
- **Protections** : l'enregistrement automatique ne touche qu'aux brouillons. Le site n'écrase plus un post modifié
  ailleurs : il demande quoi faire. L'appli Android continue comme avant.
- Changement de projet pendant la rédaction : le texte reste dans son projet, au lieu de suivre dans l'autre.
- Technique : migration 0018 (`post_tasks`, `post_attachments`, `videos.post_id`), `attach.py`, `api/preparation.py`,
  `web/src/useAutosave.js`, champs facultatifs `auto` et `base_updated_at`. Les enregistrements et la reprise des
  vidéos ajoutées passent par une seule file. `/ai/draft` reste en place pour l'appli Android.

Vérifié : 94 tests (brouillon jamais déprogrammé ni écrasé, deux demandes à Claude à la fois, annulation, post supprimé,
redémarrage, vidéo ajoutée à chaque langue concernée, remplacée, refusée ou gardée si l'ajout échoue) et 37 contrôles
dans le navigateur en mode simulation. Deux vraies vidéos ont été fabriquées pour deux posts ; chacune a rejoint le
sien, dont un où le texte changeait sans arrêt (137 ajouts). Les 29 contrôles sans vidéo ont été relancés après une
dernière correction d'affichage. **Pas encore vérifié** : vrai Claude, vrais réseaux, vraie appli Android, Hangar,
coupure du réseau pendant l'écriture, traduction terminée après avoir quitté l'écran.

## 1.14.1 — 30 novembre 2026

- **Photos TikTok sans musique automatique** : jusqu'ici, Tamtam demandait toujours à TikTok d'en ajouter une, et elle
  peut être interdite pour une promotion. Une case, décochée au départ, permet de la demander.
- **Mention « Musique créée avec une IA » sur TikTok** quand la musique de la vidéo est composée par Claude. Elle est
  ajoutée à la publication, dans la langue du compte ou du post. Elle est visible dans l'aperçu, modifiable, et compte
  dans la longueur du texte. Les posts déjà programmés la reçoivent aussi.
- Chaque vidéo garde la trace de sa musique IA, même si on change de morceau, supprime le scénario ou réutilise la vidéo
  avec son son. Pour les vidéos fabriquées avec la 1.14.0, seule la dernière version encore liée à un scénario inchangé
  depuis est reconnue.
- Technique : migration 0017 (`media.ai_music`), réglages TikTok `music_note` et `auto_music`. Une modification depuis
  l'appli Android garde la mention choisie sur le site, mais décoche la musique automatique des photos.

Vérifié : 91 tests (texte publié avec un faux réseau, langue du compte, mention modifiée ou vidée, modification sans ces
réglages comme le fait l'appli Android, longueur, requête photo envoyée à un faux TikTok, trace gardée avec un rendu
simulé) ; parcours dans le navigateur en mode simulation (vidéo marquée à la main dans la base), affichage à la taille
d'un mobile. **Pas encore vérifié** : vrai TikTok, vraie appli Android, mention dans un post en plusieurs langues dans
le navigateur, reprise des vidéos faites avec la 1.14.0.

## 1.14.0 — 30 novembre 2026

- **Composer avec Claude** (« Créer une vidéo → Mes musiques ») : on décrit la musique, Claude écrit 3 partitions et le
  synthétiseur de Tamtam les joue. Chacun écoute ses propositions et garde celles qui lui plaisent. Elles rejoignent
  alors la bibliothèque commune, avec la mention « Composé par Claude ».
- Claude ne renvoie que des notes et des réglages, jamais de code. Tout est contrôlé et borné avant d'être joué, dans un
  processus séparé, peu prioritaire et sans secret. La composition continue si on ferme la fenêtre. Un redémarrage de
  Tamtam l'interrompt : il faut alors la relancer.
- **Nouveau synthétiseur** : 7 instruments pour la mélodie, 6 rythmes, 5 basses, écho, réverbération, variations
  d'intensité et fin nette. Moins de graves et plus d'aigus que les essais, pour les haut-parleurs de téléphone.
- Claude a pour consigne de n'imiter aucun morceau existant. Le guide explique les limites (qualité, ressemblance
  involontaire, droits sur la musique faite avec une IA).
- Technique : migration 0016 (table `music_drafts`, licence « ai »), `video/compose.py` (partition), `video/synth.py`
  (sons), NumPy ajouté. En mode simulation, des morceaux types remplacent la réponse de Claude.

Vérifié : 87 tests (partitions absurdes ou piégées refusées ou bornées, chaque instrument et chaque rythme joué sans
silence ni saturation, faux Claude, limite quotidienne, propositions privées, fichiers supprimés, mémoire insuffisante,
attente pendant une vidéo) ; parcours dans le navigateur en mode simulation, fenêtre fermée puis rouverte, vraie vidéo
fabriquée avec un morceau gardé, affichage à la taille d'un mobile. Niveau, équilibre graves/aigus et dissonances
mesurés sur les six morceaux types. **Pas encore vérifié** : composition par le vrai Claude (qualité, durée, coût),
réaction des réseaux. L'appli Android ne propose pas la composition.

## 1.13.0 — 29 novembre 2026

- **Musique dans les vidéos promo** : bibliothèque commune à tous les projets (« Mes musiques » dans « Créer une
  vidéo »), avec ambiance, licence, auteur et page de chaque morceau. Les fichiers sont convertis et mis à un volume
  proche. Seules les personnes connectées à Tamtam peuvent écouter les morceaux seuls.
- Claude choisit un morceau pour chaque scénario d'après son ambiance et sa description (il ne l'entend pas). Les
  scénarios types choisissent selon leur style. Le morceau, le volume et l'instant de départ se changent ensuite.
- Le morceau reprend en boucle si besoin, baisse quand on entend le jeu et se termine en douceur.
- **CC BY** : le crédit est ajouté au texte du post sur le site et affiché dans les remarques de la vidéo.
- Aucun morceau n'est fourni. Les sources envisagées ne convenaient pas : accès automatique interdit (OpenGameArt,
  partie audio d'Openverse), site fermé (FreePD) ou choix trop limité dans nos recherches (Wikimedia Commons).
- Technique : migration 0015 (table `music`, `videos.music`), fichiers dans `/data/music`. La musique est à part du
  scénario : l'appli Android ne l'efface pas en modifiant un scénario.

Vérifié : tests (formats convertis, fichiers piégés refusés, licences, choix avec un faux Claude, morceau protégé
pendant la fabrication, boucle, baisse pendant le jeu et fin en douceur mesurées) ; parcours dans le navigateur en
mode simulation, avec une vraie vidéo fabriquée, le crédit ajouté en deux langues et l'affichage à la taille d'un
mobile. Le son d'essai était une simple note. **Pas encore vérifié** : vrais morceaux, choix du vrai Claude, réaction
des réseaux à la musique, appli Android.

## 1.12.0 — 29 novembre 2026

- **Un post par langue** : « Nouveau post » a un onglet par langue. Chaque langue a son texte, ses comptes, son heure,
  ses médias et ses statistiques. Les versions sont liées et enregistrées ensemble (toutes ou aucune).
- **Langues par projet** (Projets → Langues) et « + Ajouter une langue » pour un seul post.
- **Traduction plus complète** : texte commun, textes adaptés à chaque réseau et titre YouTube. Une traduction
  est signalée « à revoir » si l'original change, sans être remplacée. « Rédiger avec Claude » écrit dans la langue
  de l'onglet.
- **Heures décalées** (2 h, 4 h… après l'original, réglable), récapitulatif, et alerte si deux langues partent presque
  en même temps sur un même compte.
- Publications et Calendrier indiquent la langue. Les onglets précisent le compte quand il y en a deux du même réseau.
- Technique : migration 0014 (`posts.language`, `group_id`, `source_hash`, `projects.languages`) et
  `POST /post-groups`. Chaque version reste un post normal : `PUT /posts/{id}`, utilisé par l'appli Android, garde la
  langue et le groupe et ne touche pas aux autres versions. Les posts existants ne changent pas.

Vérifié : tests d'API (publication par langue sur le même compte, tout ou rien, traduction à revoir, modification
comme le fait l'appli Android, validation à deux, créneaux, faux Claude) et parcours dans le navigateur en mode
simulation, sur ordinateur et à la taille d'un mobile. **Pas encore vérifié** : traduction par le vrai Claude,
publication sur de vrais réseaux, réglages TikTok et YouTube en plusieurs langues dans le navigateur, vraie appli
Android.

## 1.11.2 — 29 novembre 2026

- Correction : un média utilisé par un post **à valider**, **en échec** ou **partiellement publié** pouvait être
  supprimé (bouton de l'appli Android). Le post validé ou relancé pouvait alors partir sans son média. Tamtam refuse
  maintenant la suppression tant que le post n'est pas entièrement publié, et explique pourquoi.
- Correction : supprimer un média au moment où un post qui l'utilise est enregistré pouvait provoquer une erreur
  serveur. L'une des deux actions attend maintenant l'autre, puis elle est refusée avec un message clair.

Vérifié : bug reproduit par des tests avant la correction (à valider, en échec, partiellement publié), puis tests
réussis après, y compris la validation ou la relance avec le média et les deux actions simultanées.
**Pas encore vérifié** : le message affiché dans l'appli Android.

## 1.11.1 — 29 novembre 2026

- Première version publiée avec les vidéos promo : l'image 1.11.0 n'a pas été construite, car Playwright 1.60 ne
  prend pas en charge Ubuntu 26.04, le système des machines GitHub. Les tests tournent maintenant dans l'image Docker
  avant sa publication. L'application est identique, sauf son numéro de version.

## 1.11.0 — 29 novembre 2026

- **Vidéos promo** (« Créer une vidéo » dans Médias) : à partir de captures et de vidéos, Claude écrit 3 scénarios
  (ou 3 scénarios types sans Claude). Chaque scène se modifie : texte, durée, extrait, cadrage, son. Tamtam fabrique
  ensuite une vidéo 1080 × 1920 en arrière-plan ; elle va dans la médiathèque et s'ajoute au post en un clic.
- Le rendu tourne dans le même conteneur, dans un processus séparé et peu prioritaire. **RAM à passer à 2048 Mo dans
  Hangar, 1536 au minimum** (voir DEPLOY.md) ; l'image Docker passe à environ 1,3 Go.
- Correction : sur téléphone, « Nouveau post » débordait en largeur quand beaucoup de comptes étaient connectés.

Vérifié : vrai rendu dans l'image finale (bon extrait, son au bon moment, vidéo tournée par le téléphone, aucun
processus ni fichier laissé derrière), scénarios avec un faux Claude, manque de mémoire provoqué (Tamtam continue),
parcours complet dans le navigateur en mode simulation, affichage sur mobile. **Pas encore vérifié** : scénarios du
vrai Claude dans Tamtam, déploiement sur Hangar, publication d'une de ces vidéos sur un vrai réseau, lecture dans un
navigateur (le fichier H.264 a été contrôlé avec ffmpeg).

## 1.10.0 — 23 novembre 2026

- **Visuels d'annonce** (« Créer un visuel » dans Médias) : modèles Annonce, Clair et Citation ; formats carré,
  portrait 4:5, story 9:16 et paysage 16:9 ; titre, accroche, étiquette, capture d'écran, couleur du projet ; aperçu
  en direct ; enregistré en JPEG dans la médiathèque et ajouté au post. Police Inter incluse (licence SIL OFL).
- **Traduction par Claude** : langue de publication par compte (Comptes) ; dans « Nouveau post », un bouton traduit
  le texte commun pour chaque compte dans une autre langue, en respectant la longueur maximale du réseau.
- **Bibliothèque du projet** : groupes de hashtags, signatures et textes réutilisables, insérés en un clic dans le
  texte.

Vérifié : tests d'API (bibliothèque, langue des comptes, traduction simulée et avec un faux Claude, rendu de chaque
modèle dans chaque format, aperçu et enregistrement d'un visuel) ; dans le navigateur, langue d'un compte,
traduction, insertion depuis la bibliothèque, création d'un visuel avec capture, en mode simulation.
**Pas encore vérifié** : traduction par le vrai Claude.

## 1.9.0 — 23 novembre 2026

- **Nouvelles versions** (nouvelle page) : Tamtam suit la fiche App Store ou le dépôt GitHub d'une appli (jeton
  facultatif, chiffré, pour un dépôt privé) et vérifie toutes les heures. À chaque nouvelle version, Claude rédige un
  brouillon d'annonce à partir des notes de version, sur tous les comptes du projet, avec le lien de la fiche (App
  Store) ou du projet, et la première capture d'écran de la fiche. Rien n'est publié tout seul. Bouton pour créer
  tout de suite le brouillon de la version actuelle. Alerte Telegram « nouvelle version » (option). Google Play non
  pris en charge (pas d'interface publique fiable).
- **Meilleurs moments pour publier** (Statistiques) : jours et heures où les posts marchent le mieux, chaque post
  étant comparé à la moyenne de son réseau (vues et réactions), sur 90 jours, par réseau ou tous ensemble ; bouton
  « Ajouter aux créneaux ».
- Les brouillons créés automatiquement affichent d'où ils viennent et la remarque de Claude.

Vérifié : tests d'API (lecture GitHub et App Store simulée, point de départ sans brouillon, brouillon à la version
suivante, capture d'écran jointe, calcul des meilleurs moments) ; dans le navigateur, ajout d'une vraie fiche App
Store et d'un vrai dépôt GitHub public, brouillon (texte simulé) ouvert dans l'éditeur. **Pas encore vérifié** :
brouillon rédigé par le vrai Claude, dépôt privé avec jeton.

## 1.8.0 — 22 novembre 2026

- **État des connexions** (administrateurs) : vérification en direct de l'adresse publique (HTTPS, joignable), des
  applications des réseaux et de chaque compte (autorisation, expiration, permissions accordées comparées à celles
  qu'exigent les options choisies, avec la liste des manquantes).
- **Lien en bio** : page publique par projet (`/b/<adresse>`), boutons, image, accroche, dernier post publié ;
  une adresse par réseau (`?src=instagram`…) pour savoir d'où viennent les visites ; clics comptés et redirigés avec
  UTM ; statistiques visites / clics ; aperçu dans Tamtam.
- Les permissions accordées sont désormais gardées à la connexion (X, TikTok, LinkedIn, YouTube).

Vérifié : tests d'API (diagnostic, page publique, échappement, comptage par source, redirection UTM, adresse
déjà prise), écrans dans le navigateur et page publique sur mobile en mode simulation. **Pas encore vérifié** :
lecture réelle des permissions chez Meta et Google.

## 1.7.0 — 22 novembre 2026

- **Boîte de réception** (nouvelle page) : commentaires reçus sous les posts publiés sur Facebook, Instagram,
  Threads, Bluesky, YouTube et X, relevés toutes les 30 minutes ; réponse depuis Tamtam, proposée par Claude au
  besoin (avec une consigne facultative) ; « Marquer comme traité ». Permissions de lecture et de réponse à
  activer par réseau dans Administration (Bluesky : aucune). TikTok et LinkedIn ne le permettent pas.
- **Validation à deux** (option) : les posts des membres passent par l'état « À valider » ; un administrateur
  valide (le post part à l'heure prévue) ou refuse avec un commentaire (retour en brouillon).
- Alertes Telegram : post à valider, nouveau commentaire (option).
- Pages légales : commentaires reçus et données envoyées à Claude pour proposer une réponse.

Vérifié : tests d'API (relève sans doublon, proposition avec un faux Claude, réponse, permissions demandées,
lecture et réponse simulées sur Bluesky, Facebook, YouTube et X, validation à deux de bout en bout), écrans dans le
navigateur en mode simulation. **Pas encore vérifié** : relève et réponse réelles sur chaque réseau.

## 1.6.0 — 22 novembre 2026

- **Quatre nouveaux réseaux** :
  - **Threads** : texte, image, vidéo ou carrousel de 20 médias ; application Threads à part ; jeton de 60 jours
    renouvelé automatiquement.
  - **Bluesky** : connexion avec un mot de passe d'application (pas d'application développeur), liens et hashtags
    cliquables, 4 images ou une vidéo (service vidéo de Bluesky).
  - **LinkedIn** : profil personnel (Share on LinkedIn) et, en option, Pages d'entreprise (Community Management
    API) ; images, carrousel d'images, vidéo ; rappel une semaine avant l'expiration de l'autorisation (60 jours).
  - **YouTube Shorts** : envoi reprenable, réglages par post (titre, visibilité, déclaration « pour les enfants »).
- Statistiques lues sur Threads (option), Bluesky et YouTube. Claude connaît le style de chaque nouveau réseau
  (le titre YouTube sur la première ligne).
- La liste des réseaux n'est plus figée dans la base (ajout possible sans migration).

Vérifié : tests d'API (publication en démonstration sur les quatre réseaux, réglages YouTube, échanges simulés avec
les API Bluesky, LinkedIn, YouTube et Threads), écrans dans le navigateur en mode simulation. **Pas encore
vérifié** : connexion et publication réelles sur Threads, Bluesky, LinkedIn et YouTube.

## 1.5.0 — 22 novembre 2026

- **Chiffres des réseaux** dans Statistiques : vues, J'aime, commentaires, partages (et portée, enregistrements
  quand le réseau les donne), par réseau et post par post. Relus toutes les 6 heures pour les posts de moins de
  30 jours, bouton « Actualiser ».
- **Bilan rédigé par Claude** : à la demande (7 derniers jours) ou automatiquement chaque lundi matin (option dans
  Administration), avec comparaison à la semaine précédente, points forts, points à améliorer et idées. Envoyé par
  Telegram si les alertes sont configurées.
- Administration → **Statistiques des réseaux** : demander à la connexion les permissions de lecture des
  statistiques (Meta `read_insights` + `instagram_manage_insights`, TikTok `video.list`), désactivées par défaut
  pour ne pas casser la connexion des applications qui ne les ont pas.
- Pages légales mises à jour (statistiques lues, chiffres envoyés à Claude pour le bilan).

Vérifié : tests d'API (lecture des chiffres en simulation, bilan avec un faux Claude, permissions demandées à la
connexion, découpage des semaines), écrans dans le navigateur en mode simulation. **Pas encore vérifié** : lecture
réelle sur Facebook, Instagram, TikTok et X (formats de réponse tirés de la documentation officielle), vrai bilan
rédigé par Claude.

## 1.4.0 — 22 novembre 2026

- **Campagne de lancement** (nouvelle page) : Claude rédige une série de 2 à 10 posts à partir d'une seule consigne ;
  relecture et correction de chaque post, puis programmation sur les créneaux du projet ou à intervalle régulier.
  Les posts qui ne peuvent pas partir tels quels (média manquant, réglages TikTok) sont créés en brouillons datés.
- **Créneaux de publication** par projet (Projets → Créneaux) et option « Prochain créneau » dans Nouveau post.
- **Recadrage par réseau** : case « Adapter le cadrage » (Instagram 4:5, TikTok 9:16, X 16:9), aperçu fidèle ; une
  image qu'Instagram refuserait est toujours recadrée. Les fichiers recadrés sont gardés à côté de l'original et
  supprimés avec lui.
- **Recycler** un post publié (Publications, Statistiques) : nouveau post pré-rempli, Claude propose une nouvelle
  formulation. Le post garde la trace de l'original.
- Les réglages TikTok ne sont plus repris quand on duplique un post (TikTok interdit de les pré-remplir).

Vérifié : tests d'API (créneaux et file d'attente, recadrage, campagne avec un faux Claude, recyclage), écrans dans
le navigateur en mode simulation. **Pas encore vérifié** : une vraie campagne rédigée par Claude, un vrai post
Instagram recadré.

## 1.3.0 — 22 novembre 2026

- **TikTok, écran conforme à l'audit** : réglages choisis à chaque post (compte affiché, « Qui peut voir » sans
  valeur par défaut et limité aux options permises, commentaires / duo / collage décochés et grisés si le compte les
  désactive, divulgation du contenu « Votre marque » / « Contenu de marque » avec l'étiquette correspondante, phrase
  d'acceptation des règles de TikTok, durée maximale de vidéo vérifiée, message de traitement après l'envoi).
  Le réglage de visibilité par compte (page Comptes) est supprimé.
- **Pages légales publiques** (français et anglais) : `/confidentialite`, `/conditions`, `/privacy`, `/terms`, avec
  éditeur et contact saisis dans Administration ; liens sur la page de connexion.
- **Alertes Telegram** : post en échec, compte à reconnecter (vérification quotidienne des comptes), post publié en
  option ; configuration guidée dans Administration (bot, recherche des conversations, message de test).
- Durée des vidéos enregistrée à l'envoi. Bouton « Rédiger avec Claude » déplacé au-dessus des onglets de texte.

Vérifié : tests d'API (réglages TikTok, pages légales, alertes avec un faux Telegram), écran TikTok dans le
navigateur en mode simulation. **Pas encore vérifié** : un vrai envoi TikTok avec ces réglages, un vrai bot Telegram.

## 1.2.0 — 21 novembre 2026

- **Claude regarde les médias** du post avant de rédiger : les images, et pour une vidéo 4 images fixes réparties
  sur sa durée (extraites avec PyAV). Case « Montrer les médias à Claude », cochée par défaut ; 8 images au plus par
  demande ; un média illisible est signalé sans bloquer la rédaction.
- Consigne de Claude : coller à ce que montrent les médias, ne rien inventer de ce qui n'est pas visible.

Vérifié : test d'API avec un faux client Claude (une image + une vraie vidéo MP4 générée : 5 images envoyées,
JPEG de 1 568 px au plus ; vidéo illisible signalée). **Pas encore vérifié** : un vrai appel à Claude avec images.

## 1.1.1 — 21 novembre 2026

- Rédaction : le **lien à promouvoir** n'est plus prérempli avec l'adresse du projet ; il est facultatif, et un
  bouton « Ajouter l'adresse du projet » le remplit à la demande.

## 1.1.0 — 21 novembre 2026

- **Rédiger avec Claude** dans « Nouveau post » : à partir d'une consigne, d'un ton et de la présentation du
  projet, Claude propose un texte commun et une version adaptée à chaque réseau choisi (longueur, hashtags, lien en
  bio). On applique tout, ou seulement le texte commun ; rien n'est publié sans validation.
- Administration : carte **Claude** (clé API chiffrée, modèle, limite de rédactions par jour, test de la clé, usage
  du jour et du mois).
- Projets : la description devient la **présentation** (3 000 caractères), utilisée par Claude.
- Mode simulation sans clé : propositions factices pour essayer l'écran.

Vérifié : tests d'API avec un faux client Claude (format de la demande, limite quotidienne, erreurs de clé et
refus), écran essayé dans le navigateur en mode simulation. **Pas encore vérifié** : un vrai appel à Claude (pas de
clé Anthropic sur le serveur de développement).

## 1.0.3 — 21 novembre 2026

- Facebook : le lien court suivi (`/l/…`) devient une option par post, **décochée par défaut**. Sans elle, le post
  Facebook montre le lien direct vers votre page (avec ses paramètres UTM) et ses clics ne sont pas comptés dans
  Tamtam. X garde le lien court. Les posts déjà enregistrés passent au lien direct.

## 1.0.2 — 21 novembre 2026

- Aide : nouvelle section « Configurer Meta (Facebook et Instagram) pas à pas », écrite pendant la première vraie
  connexion : forme des comptes (Page, Instagram professionnel relié), création de l'app, autorisations, domaine,
  adresse de retour, et tableau des messages d'erreur de Facebook avec leur solution.
- Administration : étapes Meta corrigées (plateforme Site web, Entrée dans le champ des adresses de retour,
  autorisations exactes, app à part si l'app a déjà « Facebook Login »).
- Aide : les tableaux s'affichent enfin comme des tableaux (ils apparaissaient en texte brut avec des `|`).
- Retour de connexion : l'erreur renvoyée par le réseau est affichée même quand l'état de connexion manque, et la
  raison d'un retour refusé est écrite dans les journaux.

## 1.0.1 — 21 novembre 2026

- Correction : « Enregistrer » dans Administration → Applications des réseaux et l'enregistrement d'un post modifié
  échouaient (« Z.put is not a function »).
- Administration : étapes de création de l'application Meta mises à jour pour l'interface actuelle de Meta
  (cas d'utilisation au lieu des « types d'app » et « produits »).

## 1.0.0 — 21 novembre 2026

Première version, construite à partir de la maquette validée ([maquette.html](maquette.html)). Appelée « Relais »
pendant la construction, renommée **Tamtam** avant la mise en ligne.

- Projets, utilisateurs (administrateurs et membres), connexion par e-mail et mot de passe.
- Connexion des comptes depuis l'interface : Meta (Pages Facebook et comptes Instagram Professionnels reliés,
  choix des comptes au retour), X (OAuth 2.0 avec PKCE, jeton renouvelé automatiquement), TikTok (Login Kit,
  jeton renouvelé automatiquement, visibilité réglable).
- Identifiants des applications développeur saisis dans Administration, chiffrés avec `TOKEN_KEY`.
- Rédaction : texte commun et textes adaptés par réseau, compteurs, règles de chaque réseau vérifiées avant envoi,
  aperçus, médias (conversion JPEG, vidéos MP4/MOV), médiathèque, brouillons, publication immédiate ou programmée.
- Publication en tâche de fond, réseau par réseau, 3 essais pour les erreurs passagères, nouvel essai manuel.
- Liens suivis `/l/<code>` avec UTM par réseau ; statistiques de clics.
- Calendrier de la semaine.
- Mode simulation et données de démonstration pour essayer sans application développeur.

Vérifié : 16 tests d'API sur PostgreSQL (mode simulation), parcours complet dans un navigateur sans interface
(connexion d'un compte démo, envoi d'image, texte adapté pour X, publication sur 4 réseaux).
**Pas encore vérifié** : les appels réels aux API Meta, X et TikTok (il faut les applications développeur et
l'adresse publique sur Hangar).
