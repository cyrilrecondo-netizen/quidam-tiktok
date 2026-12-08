# quidam-tiktok

Transforme automatiquement les articles de quidam-hebdo.com en vidéos verticales pour TikTok (@quidam.lactu).

Circuit : API WordPress du site → script construit par modèles → cartes 1080×1920 + voix off gratuite (Edge TTS) → vidéo MP4 + légende.
La publication (Buffer, offre gratuite) sera branchée après validation des vidéos test.

Les rubriques Faits divers et Justice sont exclues par défaut (`EXCLUDED_CATEGORY_SLUGS` dans `quidam_tiktok/source.py`).

Lancer un test : onglet Actions → « Vidéos test » → Run workflow.
