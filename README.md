# Max Retail Reset

Assistant Windows qui **réinitialise les tablettes Samsung de démonstration achetées par le magasin** :
il réinstalle le **système officiel Samsung grand public** (région `XEF` France) pour **supprimer
définitivement le mode démo (Retail Mode)**, puis vous guide vers l'installation du module kiosque.

> ⚠️ À utiliser **uniquement sur des tablettes qui appartiennent au magasin**.
> **Tout le contenu de la tablette est effacé.**

---

## 1. Installation (un clic)

Sur le PC Windows 10/11, ouvrez ce lien :

### 👉 [Télécharger Max Retail Reset](https://github.com/macnotif-max/max-retail-reset/releases/latest/download/MaxRetailReset.exe)

`https://github.com/macnotif-max/max-retail-reset/releases/latest/download/MaxRetailReset.exe`

1. Ouvrez le fichier téléchargé **MaxRetailReset.exe** (double-clic).
2. Si Windows affiche « Windows a protégé votre ordinateur » : **Informations complémentaires → Exécuter quand même**.
   (Si le navigateur dit que le fichier « n'est pas couramment téléchargé » : **Conserver**.)
3. C'est tout : au premier lancement, le programme **s'installe tout seul** et crée un raccourci
   **« Max Retail Reset »** sur le Bureau. Ensuite, utilisez ce raccourci.

**Code administrateur** : au tout premier lancement, vous choisissez un code (4 à 8 chiffres).
Il est demandé pour **réinitialiser une tablette**, **mettre à jour le logiciel** et **changer le code**.
Une fois saisi, il reste valable jusqu'à la fermeture du logiciel. Le code n'est enregistré que sur
ce PC, sous forme chiffrée (jamais en clair, jamais sur GitHub).

**Menu d'accueil** :
1. Réinitialiser une tablette 🔒
2. Mettre à jour le logiciel 🔒
3. Voir le journal des tablettes
4. Essai sans tablette (simulation)
5. Changer le code administrateur 🔒
6. Quitter

**Mises à jour** : au démarrage, le logiciel prévient s'il existe une nouvelle version ;
on l'installe avec **« 2. Mettre à jour le logiciel »** (code administrateur).

**Code oublié ?** Supprimez le fichier `%LOCALAPPDATA%\MaxRetailReset\admin.json` : un nouveau code
sera demandé au lancement suivant.

<details>
<summary>Autre méthode : commande en une ligne (pour les habitués)</summary>

Touche **Windows**, tapez **cmd**, Entrée, collez :

```cmd
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/macnotif-max/max-retail-reset/main/install.ps1 | iex"
```
</details>

## 2. À préparer une seule fois par PC

| Quoi | Pourquoi | Comment |
|---|---|---|
| **Pilote USB Samsung** | Pour que Windows voie la tablette | L'assistant le détecte et ouvre la page officielle Samsung si besoin |
| **Odin** (outil Samsung) | Pour installer le système sur la tablette | Décompressez `Odin3_v3.xx.zip` dans le dossier que l'assistant vous ouvre |
| **Espace disque** | Firmware de 5 à 12 Go | Prévoir **25 Go libres** |
| **Câble USB d'origine** | Certains câbles ne font que charger | Port USB à l'arrière du PC, pas de hub |

## 3. Utilisation : l'assistant vous guide

Double-cliquez sur **Max Retail Reset** (Bureau), choisissez **1. Réinitialiser une tablette**.
Une étape à la fois :

1. **Vérifications** : la tablette est bien achetée, pas d'écran « Retail Mode Platform / Kinesis Key ».
2. **Numéro de série** et **modèle** (ex. `SM-X230`).
3. **Fichier firmware** : l'assistant ouvre un dossier, vous y déposez le firmware (`.zip`) du modèle,
   version **française (XEF)** la **plus récente**. Il est **entièrement vérifié** : bon modèle,
   fichiers intacts (MD5), CSC complet. Vérifié une fois, il est réutilisé pour les tablettes suivantes.
   *(Le téléchargement automatique depuis Samsung est en reconstruction : Samsung a changé son système.)*
4. **Brancher** la tablette au PC.
5. **Mode téléchargement** (à la main, aucun logiciel ne peut le faire) :
   tablette éteinte → maintenir **Volume HAUT + Volume BAS** → brancher le câble → **Volume HAUT** pour confirmer.
   L'assistant attend que le PC la détecte, puis vous fait vérifier « PRODUCT NAME » et « KG STATUS ».
6. **Confirmation** : il faut taper `EFFACER`.
7. **Installation** dans Odin, clic par clic (les chemins de fichiers sont copiés pour vous, il suffit de faire Ctrl+V).
8. **Redémarrage** : vérification que le mode démo a disparu, puis **suite** :
    ne pas se connecter au Wi-Fi, **taper 6 fois** sur l'écran de bienvenue, **scanner le QR** du module kiosque.

## 4. Journal des tablettes

Chaque tablette traitée est notée dans un fichier ouvrable avec Excel :
`%LOCALAPPDATA%\MaxRetailReset\journal_tablettes.csv`
(date, n° de série, modèle, région, firmware avant/après, résultat).

Pour l'ouvrir : menu d'accueil, **3. Voir le journal des tablettes**.

## 5. Cas particulier : tablette « enrôlée » chez Samsung

Si la tablette affiche un écran bleu **« Retail Mode Platform »** avec **Server Status vert** et une
**Kinesis Key**, ou **« KG STATE : Active/Locked »** en mode téléchargement, elle est gérée à distance
par Samsung : **réinstaller ne suffit pas** (le mode démo revient par le Wi-Fi). L'assistant s'arrête
et l'indique. **Seul Samsung peut la libérer** (demande avec le numéro de série).

## 6. Tablettes concernées

Samsung uniquement (tout modèle `SM-xxxx`). Prévu en priorité pour : SM-X520 (Tab S10 FE), SM-X230 (Tab A11+),
SM-X130 (Tab A11). Les tablettes Wi-Fi n'ont pas de fichier **CP** : c'est normal.
**Xiaomi / Redmi : non pris en charge.**

## 7. Sécurités intégrées

- Firmware **officiel Samsung** contrôlé (MD5) ; de plus la tablette n'accepte que des fichiers signés par Samsung (« SECURE DOWNLOAD : ENABLE »).
- **Refus** si le firmware ne correspond pas au modèle branché.
- **Refus** d'un firmware plus ancien que celui de la tablette (bootloader).
- **CSC complet** (efface tout), jamais `HOME_CSC`. **Re-Partition** toujours désactivé.
- Confirmation forte (`EFFACER`) avant toute action qui efface.

## 8. Essayer sans tablette

Le choix **4. Essai sans tablette** parcourt tout l'assistant sans tablette ni téléchargement,
et s'arrête avant l'installation.

---

### Pour les développeurs

- Code : Python 3.12 (`maxreset/`), tests : `pytest`.
- La CI (GitHub Actions) teste, compile `MaxRetailReset.exe` (PyInstaller) et publie une release
  `v<VERSION>.<n°>` à chaque modification sur `main`.
- Ce qui doit encore être validé sur une vraie tablette : voir [docs/VALIDATION.md](docs/VALIDATION.md).
