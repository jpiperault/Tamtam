# Tamtam

Gestionnaire de réseaux sociaux pour faire connaître des apps, des sites et des produits : un post écrit une fois,
publié sur **Instagram, Facebook, X, TikTok, Threads, Bluesky, LinkedIn et YouTube**, chacun dans son format, avec des liens suivis pour savoir quel
réseau ramène des visites.

- **Projets** : un projet par app ou site, avec ses propres comptes sociaux.
- **Connexion des comptes** depuis l'interface (OAuth officiel de chaque réseau, jetons chiffrés en base).
- **Rédaction** : texte commun + adaptation par réseau, compteurs, aperçus, médias (images converties en JPEG,
  vidéos MP4/MOV), publication immédiate ou programmée.
- **Suivi** : état réseau par réseau, raison des échecs, nouvel essai automatique des erreurs passagères.
- **Liens suivis** `/l/<code>` avec paramètres UTM par réseau, statistiques de clics (sur Facebook : option par
  post, lien direct par défaut).
- **Rédaction avec Claude** : texte commun et version par réseau proposés à partir d'une consigne et de la
  présentation du projet (clé API saisie dans Administration).
- **Campagne de lancement** : Claude rédige une série de posts à relire puis programmer ; **créneaux de
  publication** par projet ; **recyclage** des posts qui ont marché ; **recadrage** des images par réseau.
- **Statistiques des réseaux** (vues, J'aime, commentaires, partages par post) et **bilan hebdomadaire** rédigé
  par Claude.
- **Boîte de réception** des commentaires avec réponses proposées par Claude, **validation à deux** (un membre
  propose, un administrateur valide).
- **Lien en bio** (page publique par projet, visites et clics par réseau) et **état des connexions** (diagnostic des
  permissions de chaque compte).
- **Nouvelles versions** : à chaque release GitHub ou mise à jour sur l'App Store, Claude prépare un brouillon
  d'annonce à partir des notes de version ; **meilleurs moments pour publier** calculés d'après vos chiffres.
- **Visuels d'annonce** générés à partir de modèles (carré, portrait, story, paysage), **traduction** par Claude
  pour les comptes dans une autre langue, **bibliothèque** de hashtags, signatures et textes par projet.
- **Plusieurs posts en parallèle** : brouillons enregistrés automatiquement, textes de Claude et vidéos en
  arrière-plan, page « En préparation ».
- **Un post par langue** : versions liées, traduites par Claude, avec leurs propres comptes, heures et médias.
- **Vidéos promo** verticales, carrées ou en paysage, fabriquées à partir de captures et de vidéos du jeu ou de
  l'appli : 3 scénarios écrits par Claude (ou types), modifiables scène par scène (15 types de scènes, dont liste,
  mosaïque, avant/après, défilement, avis et chiffres saisis par vous), 11 thèmes personnalisables avec aperçu
  immédiat, « Mon thème » et thème par défaut du projet, votre police et votre logo, avec une musique choisie dans
  votre bibliothèque (vos morceaux, ou des morceaux composés par Claude) et des changements de scène sur le tempo.
- **Vidéo longue → plusieurs posts** : une ou plusieurs vidéos de quelques minutes (5 au plus) découpées
  automatiquement en vidéos courtes (meilleurs moments choisis par Claude), chacune avec son post et sa musique, programmés à un rythme choisi.
- **Calendrier** de la semaine, **médiathèque**, **utilisateurs** (administrateurs et membres).
- **Mode simulation** pour tout essayer sans application développeur.

Maquette d'origine : [docs/maquette.html](docs/maquette.html). Guide d'utilisation : [docs/guide.md](docs/guide.md)
(aussi affiché dans la page Aide). Déploiement : [DEPLOY.md](DEPLOY.md). Historique : [docs/journal.md](docs/journal.md).

## Technique

FastAPI + PostgreSQL + React/Vite, un seul conteneur (même recette que Cockpit SE et Sillage).

```
server/tamtam/          API, publication en tâche de fond (worker.py), médias (media.py)
server/tamtam/platforms connecteurs : meta.py (Facebook + Instagram), x.py, tiktok.py
server/tamtam/migrations schéma SQL (appliqué au démarrage)
server/tamtam/video     vidéos promo : scénarios, Claude, file d'attente (runner.py) et rendu séparé (job.py)
server/tamtam/fonts     polices des visuels et des vidéos : Inter et themes/ (SIL Open Font License, licences jointes)
web/src                 interface React
```

## Essai local (mode simulation)

```bash
mkdir -p .data && chown 10001:10001 .data
docker compose -f docker-compose.local.yml up -d --build
```

Interface sur http://127.0.0.1:8092 (admin@example.test / dev-admin-password), avec deux projets d'exemple et des
comptes de démonstration. Depuis un autre poste : tunnel SSH `ssh -L 8092:127.0.0.1:8092 <serveur>`.

La connexion de vrais comptes demande une adresse publique en HTTPS (les réseaux renvoient vers
`PUBLIC_URL/api/v1/connect/<réseau>/callback` et viennent chercher les médias sur `PUBLIC_URL/m/…`) : à faire sur
Hangar.

## Tests

```bash
cd server && TEST_DATABASE_URL=postgresql://user:mdp@hote:5432/tamtam_test python -m pytest -q tests
```

La base doit se terminer par `_test` (elle est vidée). Les tests tournent en mode simulation : aucun réseau
social n'est contacté. Les appels réels aux API Meta, X et TikTok n'ont pas de test automatique.
