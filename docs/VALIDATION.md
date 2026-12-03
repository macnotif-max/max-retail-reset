# À valider avec une vraie tablette branchée

Tout ce qui suit est codé mais **n'a pas pu être testé sans le matériel** (ni les serveurs Samsung,
inaccessibles depuis l'environnement de développement). À vérifier lors du premier essai, idéalement
sur une tablette dont la perte temporaire n'est pas gênante.

| # | Point | Comment vérifier | Si ça ne marche pas |
|---|---|---|---|
| 1 | Détection du **pilote Samsung** (`pnputil`) | Message « Pilote USB Samsung présent » | Le flux continue quand même |
| 2 | Détection **mode téléchargement** (port COM `04E8:685D`) | L'assistant passe à l'étape 4 tout seul | Vérifier le Gestionnaire de périphériques |
| 3 | Lecture automatique **modèle / série** (commande `DVIF`) | Infos affichées à l'étape 4 | Repli automatique : saisie manuelle |
| 4 | **Serveurs Samsung** : version, autorisation avec n° de série | Le téléchargement démarre | Message d'erreur : noter le code (ex. 408) |
| 5 | **Déchiffrement** + contrôles CRC / MD5 | « Intégrité vérifiée » | Fichier supprimé, relancer |
| 6 | **Odin** : chemins collés, PASS | « PASS! » vert | Noter le log Odin |
| 7 | **Disparition du Retail Mode** après redémarrage | Écran « Bienvenue » normal | Tablette probablement enrôlée Samsung |
| 8 | Commande d'installation en une ligne | Raccourci sur le Bureau | Dépôt doit être **public** (voir README) |

## Prochaines améliorations prévues

- Flash **entièrement automatique** (sans Odin) une fois la détection validée.
- Lecture automatique de l'état Knox Guard (KG STATE) au lieu de la question.
- Vérification automatique de mise à jour au démarrage.
