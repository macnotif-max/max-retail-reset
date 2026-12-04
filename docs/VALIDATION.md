# À valider avec une vraie tablette branchée

Tout ce qui suit est codé mais **n'a pas pu être testé sans le matériel** (ni les serveurs Samsung,
inaccessibles depuis l'environnement de développement). À vérifier lors du premier essai, idéalement
sur une tablette dont la perte temporaire n'est pas gênante.

| # | Point | Comment vérifier | Si ça ne marche pas |
|---|---|---|---|
| 1 | Détection du **pilote Samsung** (`pnputil`) | ✅ Validé | — |
| 2 | Détection **mode téléchargement** (port COM `04E8:685D`) | ✅ Validé sur SM-X230 (COM4) | — |
| 3 | Lecture automatique **modèle / série** (commande `DVIF`) | ❌ Pas de réponse sur SM-X230 | Saisie manuelle + vérification « PRODUCT NAME » |
| 4 | **Serveurs Samsung** | ❌ Constaté le 04/12/2026 : liste des versions fermée (403) et nouveau protocole de téléchargement | Remplacé par l'import d'un fichier firmware (étape 3) |
| 5 | **Déchiffrement** + contrôles CRC / MD5 | « Intégrité vérifiée » | Fichier supprimé, relancer |
| 6 | **Odin** : chemins collés, PASS | « PASS! » vert | Noter le log Odin |
| 7 | **Disparition du Retail Mode** après redémarrage | Écran « Bienvenue » normal | Tablette probablement enrôlée Samsung |
| 8 | Commande d'installation en une ligne | Raccourci sur le Bureau | Dépôt doit être **public** (voir README) |

## Prochaines améliorations prévues

- Reconstruire le téléchargement automatique avec le nouveau protocole Samsung.

- Flash **entièrement automatique** (sans Odin) une fois la détection validée.
- Lecture automatique de l'état Knox Guard (KG STATE) au lieu de la question.
- Vérification automatique de mise à jour au démarrage.
