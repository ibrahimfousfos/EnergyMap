# EnergyMap

**M2 MoSEF · Ingénierie du code**

EnergyMap permet de suivre la consommation et la production d’électricité des 12 régions de France continentale, demi-heure par demi-heure, du 1er janvier au 31 décembre 2025. L’application associe Python, DuckDB, Streamlit et Plotly.

## Lancer l’application sous Linux

Prévoyez Git, Docker Engine démarré avec le module Docker Compose v2 ou ultérieur, un navigateur récent et le port local 8501 libre. Le compte GitHub utilisé pour cloner doit avoir accès à ce dépôt privé. Le premier lancement nécessite une connexion Internet pour construire l’image et télécharger les données publiques. Python et les dépendances sont installés dans le conteneur.

```bash
git clone https://github.com/ibrahimfousfos/EnergyMap.git
cd EnergyMap
docker compose up --build
```

Attendez que Streamlit annonce son démarrage, puis ouvrez **[http://localhost:8501](http://localhost:8501)**. Le premier démarrage valide un échantillon, télécharge l’année et les contours, puis prépare la base. Les fichiers bruts et DuckDB occupent environ 58 Mio dans le volume Docker `donnees`. Le serveur est publié uniquement sur la machine locale.

Utilisez `Ctrl+C` pour arrêter l’application et `docker compose up` pour la relancer. La base déjà chargée est réutilisée. La commande `docker compose down` conserve le volume. L’option `-v` le supprimerait.

![Carte de la consommation régionale le 18 juin 2025 à 14 h, avec le classement des douze régions](docs/carte.png)

## Explorer les données

| Vue | Utilisation |
| --- | --- |
| **Carte de France** | Saisissez une date ou ouvrez le calendrier. Choisissez la consommation, une filière ou le ratio solaire. Le curseur et les flèches avancent par demi-heure. « Rejouer la journée » démarre à minuit, avec pause et reprise. Les couleurs gardent les mêmes bornes toute la journée. |
| **Fiche région** | Cliquez sur une région de la carte ou du classement, ou choisissez-la dans la liste. La fiche présente la consommation, la pointe, les productions empilées et les énergies du jour. |
| **Comparateur** | Choisissez deux régions différentes. Le sélecteur « Période » applique la même journée ou le même mois aux deux régions. Le graphique et le tableau détaillent les MWh par filière. La dernière ligne donne le ratio solaire. |

Les heures sont celles de Paris. Le pied de page indique les sources, la période couverte et le nombre de relevés exploitables. Le volet « Qualité des données et méthode » précise les écarts observés. La Corse et les régions ultramarines ne figurent pas dans le périmètre régional de cet export RTE.

## Définition des indicateurs

- **Puissance** en MW. Chaque valeur décrit la puissance moyenne sur une demi-heure. La pointe est le maximum de consommation du jour. En cas d’égalité, la première occurrence est retenue.
- **Énergie** en MWh. On calcule `Σ puissance en MW × 0,5 h`. Une puissance moyenne de 100 MW sur une demi-heure fournit 50 MWh.
- **Production totale**. Elle additionne le nucléaire, l’hydraulique, l’éolien, le solaire, le thermique et les bioénergies. Pompage, stockage et échanges physiques sont exclus. L’éolien total intègre déjà le terrestre et l’offshore.
- **Solaire / consommation** en %. Le calcul est `100 × Σ énergie solaire / Σ énergie consommée` sur les mêmes créneaux. Pour l’ensemble des régions, les productions et consommations sont additionnées avant la division. Le résultat peut dépasser 100 % si la production solaire locale dépasse la consommation.
- **Données incomplètes**. Un créneau absent ou une mesure vide rend indisponible le total correspondant. Les autres filières complètes restent calculables. Un dénominateur nul ou une énergie manquante rend le ratio indisponible. L’écran affiche un tiret et la carte utilise le gris.

Exemple vérifié sur le CSV du **18 juin 2025 en Île-de-France**. Les 48 relevés donnent 162 603 MWh consommés et 2 641,5 MWh solaires, soit **1,62 %**. La pointe atteint 8 052 MW à 13 h.

## Sources et chaîne ELT

- [RTE, éCO₂mix régional consolidé et définitif sur ODRÉ](https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-cons-def/) · [Métadonnées Explore 2.1](https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/eco2mix-regional-cons-def) · Licence Ouverte 2.0.
- [Contours administratifs officiels, data.gouv.fr](https://www.data.gouv.fr/datasets/contours-administratifs) · [GeoJSON régional 2025, généralisation à 1 000 m](https://etalab-datasets.geo.data.gouv.fr/contours-administratifs/2025/geojson/regions-1000m.geojson) · IGN ADMIN EXPRESS pour la métropole, jeu diffusé sous ODbL.

### 1. Extraction

[`scripts/extract.sh`](scripts/extract.sh) appelle `exports/csv` de l’API Explore 2.1 avec Bash et curl. Le champ `date` étant textuel, le filtre porte sur `date_heure`, avec les bornes de Paris et une fin exclue.

```sql
date_heure >= '2025-01-01T00:00:00+01:00' AND date_heure < '2026-01-01T00:00:00+01:00'
```

Le premier appel s’arrête au 2 janvier à minuit. [`probe.py`](energymap/probe.py) contrôle les colonnes et les 576 lignes du 1er janvier, soit 48 pour chacun des 12 codes INSEE. Le script récupère ensuite l’export annuel et le GeoJSON. Une erreur HTTP, un fichier vide ou un échantillon invalide interrompt le traitement. Les fichiers bruts restent dans `data/raw/`.

### 2. Chargement

[`load.py`](energymap/load.py) lit les champs du CSV comme chaînes, vérifie le schéma puis convertit les puissances, y compris `eolien`, publié en texte. Il contrôle les codes, les dates, le pas de temps, les doublons et les valeurs non numériques. Une cellule vide reste `NULL`.

Les contours sont reliés par `properties.code = code_insee_region`. La clé primaire de `releves` est `(code, instant)`. DuckDB stocke l’instant absolu en `TIMESTAMPTZ` et applique `Europe/Paris` pour la date civile et l’affichage.

### 3. Transformation et contrôles horaires

[`transform.py`](energymap/transform.py) génère un calendrier par pas de 30 minutes et le joint aux relevés. `demi_heures` conserve ainsi les créneaux absents. Les tables `bilan_jour` et `bilan_mois` sont calculées à partir des puissances et comptent les créneaux attendus, reçus et complets. La table `qualite` en donne le bilan annuel.

| Contrôle de l’export du 11 décembre 2026 | Résultat observé |
| --- | ---: |
| Lignes du CSV annuel | 210 240 |
| Régions / jours civils | 12 / 365 |
| Relevés uniques dans `releves` | 210 216 |
| Lignes conservées dans `ecarts_horaires` | 24 |
| Créneaux attendus sans mesure | 24 |
| Relevés retenus avec au moins une des sept mesures vide | 0 |
| Bilans régionaux journaliers / mensuels | 4 380 / 144 |

Le **30 mars**, la journée compte 46 demi-heures. RTE fournit aussi des lignes étiquetées 02 h et 02 h 30 dont les instants doublonnent 03 h et 03 h 30. Seules les lignes dont le libellé correspond à l’heure de Paris entrent dans les bilans. Les 24 autres sont conservées à part. Toute autre collision inattendue bloque le chargement.

Le **26 octobre**, la journée compte 50 demi-heures. Les deux passages de 02 h et 02 h 30 se distinguent par `UTC+02` et `UTC+01`. L’export fournit seulement le second passage. Les deux mesures manquantes par région restent vides. Les totaux du 26 octobre et du mois d’octobre sont donc indisponibles. Aucune valeur n’est imputée.

### 4. Exposition

[`app.py`](app.py) utilise les [requêtes en lecture seule](energymap/queries.py) sur `data/energymap.duckdb`. La carte vectorielle et son animation sont rendues dans le navigateur par un composant Streamlit local. Les courbes, barres empilées et comparaisons utilisent Plotly. Aucun service de tuiles ni jeton d’API n’est nécessaire.

## Actualiser les données

Pour refaire toute l’ingestion avec la même année et conserver le volume, exécutez à la racine du dépôt les commandes suivantes.

```bash
docker compose stop energymap
docker compose run --rm --build energymap ingest
docker compose up --build
```

[`ingest.py`](energymap/ingest.py) construit la nouvelle base dans un répertoire temporaire et remplace la précédente après succès. Si le téléchargement échoue, consultez la sortie de curl et vérifiez l’accès à ODRÉ et à data.gouv.fr. Au premier lancement, `docker compose logs energymap` affiche l’étape en cours et `docker compose ps` indique l’état de santé.

## Vérifier le projet

Une fois le premier démarrage terminé, ouvrez un autre terminal dans le dépôt.

```bash
curl -fsS http://localhost:8501/_stcore/health
docker compose run --build --rm tests
```

Le premier contrôle doit renvoyer `ok`. Le service de test lit le volume en lecture seule. Les tests couvrent le schéma, le typage, les doublons, les changements d’heure, les données absentes, la division par zéro et le ratio des totaux. Trois tests sur données réelles vérifient les volumes et recalculent indépendamment les énergies des sept séries et le ratio du 18 juin et de juin 2025 en Île-de-France. Sans fichiers ingérés, ces trois tests sont ignorés.

### Développement local sans Docker

Avec Python 3.12, `venv`, Bash et curl, exécutez les commandes ci-dessous. Le dossier `data/` local est indépendant du volume Docker.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
bash scripts/start.sh ingest
python -m pytest -q
ruff check .
bash scripts/start.sh
```

Pour rejouer uniquement le chargement et la transformation à partir des fichiers bruts locaux, exécutez `python -m energymap.ingest` après avoir arrêté le serveur local.

### Parcours navigateur facultatif

Sur une application déjà lancée, avec l’environnement virtuel actif, le [parcours Playwright](tests/browser.py) vérifie notamment la lecture complète, les deux changements d’heure, la fiche et le passage du jour au mois. Il utilise Chromium en mode sans interface graphique.

```bash
python -m pip install playwright
python -m playwright install --with-deps chromium
python tests/browser.py
```
