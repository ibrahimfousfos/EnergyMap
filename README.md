# EnergyMap

**M2 MoSEF · Ingénierie du code**

**Où, quand et dans quelle mesure la production électrique locale ne couvre-t-elle pas la consommation ?**

EnergyMap aide un chargé d’études d’une collectivité ou d’un bureau d’études à repérer les régions et les créneaux à examiner en priorité. Il peut comparer les volumes d’énergie en déficit, distinguer un épisode isolé d’un écart récurrent et vérifier si un excédent journalier masque des heures de déficit. Le résultat sert à cibler une étude de flexibilité de la demande.

Le tableau de bord s’ouvre sur le dernier jour mesuré dans les 12 régions de France continentale. Le calendrier permet de remonter au 1er janvier 2013 ou de revenir à « Aujourd’hui ». L’analyse repose sur les mesures électriques publiées par RTE, sans prévision ni simulation.

![Tableau de bord des équilibres électriques des 12 régions le 18 juin 2025](docs/tableau.png)

## Lancer l’application sous Linux

Il faut Git, Docker Engine avec Docker Compose v2 ou ultérieur, un accès au dépôt privé et le port 8501 libre. Le premier lancement utilise Internet pour construire l’image, récupérer les contours et télécharger les données. Python et ses dépendances sont inclus dans le conteneur.

```bash
git clone https://github.com/ibrahimfousfos/EnergyMap.git
cd EnergyMap
docker compose up --build
```

Attendez le message de démarrage de Streamlit, puis ouvrez [EnergyMap sur localhost:8501](http://localhost:8501). Le premier chargement prend plusieurs minutes. Les journaux indiquent les années et les mois en cours de téléchargement ou de chargement. Prévoyez environ 1,5 Go d’espace libre pour le volume de données, y compris la copie temporaire de la base lors d’une mise à jour. Docker a également besoin d’espace pour l’image.

Utilisez `Ctrl+C` pour arrêter le serveur et `docker compose up` pour le relancer. Le volume nommé `donnees` conserve les CSV et la base DuckDB, y compris après `docker compose down`. Une installation qui contient déjà le jeu 2025 migre automatiquement au prochain `docker compose up --build`.

## Cas d’étude à reproduire en deux minutes

1. Dans **Tableau de bord**, saisissez le **18/06/2025**. Les 12 régions produisent ensemble 1 403,89 GWh et consomment 1 109,33 GWh. Six présentent un solde négatif. Les Hauts-de-France affichent un solde positif et un déficit cumulé non nul.
2. Sélectionnez **Hauts-de-France** dans « Région à examiner » puis **Ouvrir le diagnostic**. Avec 117 469,5 MWh produits pour 116 742,5 MWh consommés, la région affiche un excédent net de **727 MWh**. L’offre locale reste inférieure à la demande sur **22 demi-heures sur 48**, soit **11 h** cumulées.
3. Vérifiez le détail sur les graphiques. Les déficits totalisent **3 248,5 MWh** et les excédents **3 975,5 MWh**. La plus longue séquence déficitaire dure **9 h 30**, de 07:00 à 16:30. L’écart maximal atteint **661 MW à 13:30**.
4. Passez en **Mois**. En juin, à 13:00, la production est inférieure à la demande **23 jours sur 30**. Dans **Analyses → Heatmap → Solde électrique**, repérez les autres heures concernées.

Ces observations justifient d’examiner les usages de milieu de journée. Les données agrégées ne permettent pas de chiffrer les consommations réellement déplaçables. Un déficit local ne signifie ni coupure ni congestion du réseau. Les échanges physiques entre régions ne sont pas déduits des soldes.

![Diagnostic automatique, évolution du solde et histogramme des équilibres dans les Hauts-de-France](docs/diagnostic.png)

## Historique et journée en cours

L’application interroge le catalogue RTE pour connaître les périodes réellement accessibles. Elle combine deux sources.

| Source RTE | Mesures | Utilisation |
| --- | --- | --- |
| [Archives régionales éCO₂mix](https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-cons-def/) | Puissances au pas de 30 minutes, consolidées puis définitives | Historique depuis janvier 2013. Une archive remplace le provisoire pour le même code INSEE et le même instant. |
| [éCO₂mix régional temps réel](https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-tr/) | Puissances provisoires au pas de 15 minutes. RTE annonce une publication horaire. | Mois récents et journée en cours, jusqu'à la dernière paire exploitable de quarts d’heure. |

À chaque lancement, EnergyMap vérifie les publications récentes. Le serveur programme la vérification suivante **30 minutes après la fin de chaque tentative**, y compris après un lancement manuel. Il vérifie le catalogue historique une fois par jour à Paris. Les exports dont la version est déjà en cache et les bilans déjà préparés sont réutilisés.

Sous la navigation, le bandeau indique la dernière demi-heure disponible, la dernière synchronisation réussie et la prochaine vérification en heure de Paris. Une vérification peut réussir avant la publication de nouvelles mesures par RTE. L’onglet actif vérifie les changements toutes les 60 secondes. Quand seules les heures de synchronisation évoluent, le curseur de la carte conserve sa position.

Les créneaux futurs ou entièrement vides du flux provisoire sont ignorés. Si RTE n’a pas encore publié deux quarts d’heure exploitables pour aujourd’hui, la carte s’ouvre sur le dernier jour mesuré et indique la date disponible. En cas d’indisponibilité d’une source après l’installation, l’interface signale l’échec et présente les dernières données validées. Le volet « Qualité des données et méthode » indique le dernier quart d’heure renseigné.

## Explorer les cinq vues

- **Tableau de bord**. Sélectionnez une journée ou un mois. Les indicateurs nationaux, le classement régional et les points d’attention guident le choix d’une fiche. Le bilan national conserve les courbes de puissance, la pointe simultanée et le mix par filière. Le périmètre est celui des 12 régions des exports RTE, hors Corse et outre-mer.
- **Carte de France**. Choisissez une date et basculez entre « Électricité » et « Météo ». Le curseur avance par demi-heures pour l’électricité et par heures pour la météo. « Rejouer la journée » garde une échelle de couleurs fixe. « Déficit local » colore les manques de production en MW. Le total additionne les déficits des régions avant toute compensation géographique. Un clic sur la carte ou le classement ouvre la fiche.
- **Fiche région**. Le diagnostic, la chronologie des écarts et l’histogramme précèdent la courbe de consommation et les barres empilées par filière. En mode mensuel, les courbes de puissance présentent les moyennes par jour et la pointe reste calculée par demi-heure. En mode journalier, le graphique météo compare la ville et la région, heure par heure.
- **Comparateur**. « Régions » compare deux régions sur la même journée ou le même mois, jusqu’au même instant pour la période en cours. « Années » permet de choisir la France continentale ou une région, un indicateur et au moins deux années.
- **Analyses**. « Heatmap » présente la consommation ou le solde horaire, « Corrélations » relie météo et électricité, et « Autonomie » classe les 12 régions selon leur taux de couverture. Les trois vues partagent la sélection du mois.

En mode **Années**, le profil mensuel superpose les courbes de janvier à décembre. Le tableau calcule le bilan sur les seuls mois terminés dont l’indicateur est complet pour toutes les années sélectionnées. La liste de ces mois figure sous le graphique. Vous pouvez aussi sélectionner un mois précis. Les écarts sont calculés par rapport à la première année chronologique, en MWh et en pourcentage pour les énergies, en points de pourcentage pour le ratio solaire. Les graphiques expriment les énergies en GWh (1 GWh = 1 000 MWh).

Un **cercle creux** signale un mois terminé auquel il manque une ou deux demi-heures. Le graphique utilise les seules mesures disponibles et le survol donne leur nombre. Pour octobre 2025, cela représente 1 488 demi-heures sur 1 490 (99,87 %). En sélectionnant octobre, vous pouvez consulter les valeurs observées et leur couverture. Les mois partiels sont exclus du calcul des écarts. Le mois en cours et les mois auxquels il manque plus d’une heure restent vides.

Par exemple, dans « Années », choisissez l’Île-de-France, la consommation, juin et les années 2024 et 2025. Les relevés donnent 4 360 964,5 MWh puis 4 596 869 MWh, soit une hausse de 235 904,5 MWh.

Le pied de page donne la période couverte, les sources et le nombre de demi-heures régionales chargées. Le calendrier suit l’heure de Paris. La carte fonctionne sans service de tuiles externe. L’application sert aussi ses polices localement, [IBM Plex Sans](static/fonts/ibm-plex-sans-OFL.txt) et [Source Serif 4](static/fonts/source-serif-4-OFL.txt).

![Déficits de production locale à 14 h le 18 juin 2025](docs/carte.png)

## Comment lire les équilibres

Pour chaque demi-heure, le [module de calcul](energymap/balance.py) soustrait la consommation à la production des six filières. Ce solde signé `S` est une puissance moyenne en MW.

| Indicateur | Définition |
| --- | --- |
| Solde net | `0,5 × somme(S)` en MWh. Une région est déficitaire sur la période si ce total est strictement négatif. |
| Déficit cumulé | `0,5 × somme(max(−S, 0))` en MWh. Aucun excédent ne vient effacer une demi-heure déficitaire. |
| Excédent cumulé | `0,5 × somme(max(S, 0))` en MWh. Excédent cumulé moins déficit cumulé donne le solde net. |
| Temps en déficit | Nombre de demi-heures où `S < 0` multiplié par 0,5 h. Ces créneaux peuvent être discontinus. |
| Déficit maximal | Plus grand écart de puissance en défaveur de la production, en MW. La première occurrence est retenue. |
| Part renouvelable | Convention du tableau de bord, en pourcentage de la production totale. Le numérateur additionne hydraulique, éolien et solaire. Les bioénergies restent dans le dénominateur, sans hypothèse sur leur fraction renouvelable. |

Le **tableau de bord** utilise les demi-heures complètes dans les 12 régions pour chaque indicateur d’équilibre. Il indique le plus grand déficit cumulé et repère, parmi les régions de solde positif ou nul, celle qui a passé le plus de temps en déficit. En cas d’égalité, le plus grand déficit cumulé départage ces régions. Si aucune ne remplit ces conditions, le tableau indique combien de régions restent en déficit sur tous les créneaux observés.

Les écarts avec la veille ou le mois précédent utilisent les seuls horaires disponibles des deux côtés, à numéro de jour identique pour les mois. Ils excluent les heures ambiguës du changement d’heure et les dates sans équivalent. Les cartes affichent le nombre de créneaux appariés, les variations relatives des énergies, les écarts en points de pourcentage des taux et la variation du nombre de régions déficitaires. Les valeurs principales portent sur toute la période observée. La base de comparaison peut donc être plus courte.

Le **diagnostic automatique** examine les demi-heures complètes de la seule région sélectionnée. Une donnée absente interrompt un épisode. La durée continue est calculée en temps réel écoulé, même lors d’un changement d’heure. Le diagnostic mensuel retient l’horaire où le déficit apparaît le plus de jours distincts, à partir de deux jours. À égalité, il retient le plus fort déficit cumulé, puis l’horaire le plus tôt. Une demi-heure répétée en octobre compte deux fois pour l’énergie et au plus une fois par jour pour la fréquence.

L’**histogramme des équilibres** compte les demi-heures par classe de puissance, en MW. Les bornes des classes sont alignées sur zéro. Le rouge indique les soldes négatifs et le bleu les soldes positifs. Les équilibres exacts sont comptés séparément. La chronologie voisine montre les soldes par demi-heure ou, pour le mois, les déficits sous zéro et les excédents au-dessus, cumulés séparément par jour en MWh.

Une période partielle est signalée. Si les six filières et la consommation ne sont jamais renseignées ensemble, le diagnostic est indisponible. Les graphiques par série conservent les mesures exploitables et affichent un tiret pour tout cumul incomplet.

## Météo et électricité

Pour essayer, passez sur **Carte de France → Météo**, choisissez le **18 juin 2025**, puis « Rayonnement solaire ». Cliquez sur l’Île-de-France. La fiche superpose le rayonnement à Paris (axe droit) et la puissance solaire régionale (axe gauche). Cliquez sur les autres indicateurs pour changer de courbe.

![Rayonnement à Paris et production solaire en Île-de-France le 18 juin 2025](docs/meteo.png)

| Indicateur météo | Valeur horaire au chef-lieu | Résumé de la journée | Série électrique régionale |
| --- | --- | --- | --- |
| Température | À 2 m du sol, en °C | Minimum et maximum horaires | Consommation |
| Vent | À 10 m du sol, en km/h | Vitesse maximale parmi les valeurs horaires | Éolien |
| Rayonnement solaire | Flux moyen reçu sur un plan horizontal, en W/m² | Somme des flux moyens × 1 h, divisée par 1 000, en kWh/m² | Solaire |
| Précipitations | Cumul de l’heure, en mm | Cumul en mm | Consommation |

Chaque zone colorée représente la météo modélisée aux coordonnées de son **chef-lieu**. Le classement indique les villes. La moyenne des 12 villes donne le même poids à chacune et exige 12 valeurs. Ces points locaux ne mesurent ni la météo moyenne de toute une région ni le vent à hauteur des turbines. Les courbes permettent de comparer des variations sans établir de causalité.

Les données proviennent d’[Open-Meteo](https://open-meteo.com/), sous [licence CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.fr). EnergyMap utilise la [réanalyse ERA5](https://open-meteo.com/en/docs/historical-weather-api) à partir de sept jours de recul et les [modèles horaires](https://open-meteo.com/en/docs) pour les jours plus récents. La carte et la fiche s’arrêtent aux heures météo entièrement écoulées. L’électricité s’arrête aux dernières mesures RTE. L’[API gratuite](https://open-meteo.com/en/terms) convient à cet usage universitaire non commercial, sans clé.

Le [module météo](energymap/weather.py) demande les 12 villes ensemble, à l’ouverture d’une vue qui en a besoin. Il conserve les réponses validées par date ou plage de dates dans `data/weather/`, dans le même volume que les données RTE. Pour les corrélations, le mois est téléchargé en une ou deux requêtes selon les modèles nécessaires. Les archives sont réutilisées. Avec la vue ouverte, les données récentes sont revérifiées après 30 minutes. En cas d’échec, un message signale la réutilisation du cache ou l’absence de météo. Les calculs électriques restent indépendants.

Les horodatages UTC sont convertis en heure de Paris, y compris les journées de 23 ou 25 heures. À 14 h, les courbes indiquent la température et le vent de 14 h, le rayonnement et les précipitations de 14 h à 15 h, et la puissance moyenne des relevés de 14 h et 14 h 30. Open-Meteo fournit le rayonnement et les précipitations à la fin de l’intervalle. Si une demi-heure électrique manque, la courbe électrique est interrompue pour cette heure.

## Analyses

### Heatmap de consommation ou de solde

Dans **Analyses → Heatmap**, choisissez une région ou la France continentale, puis un mois. Les lignes représentent les jours et les colonnes les heures de Paris. Survolez une case pour lire la puissance moyenne en MW. La légende s’adapte aux extrêmes du territoire et du mois sélectionnés. En Île-de-France, en juin 2025, la pointe horaire atteint 8 492,5 MW le 30 à 13 h.

![Consommation horaire en Île-de-France en juin 2025](docs/heatmap.png)

Une heure exige les deux demi-heures de consommation, dans les 12 régions pour la France continentale. Les cellules blanches signalent les heures indisponibles ou à venir. Le passage à l’heure d’été laisse la case de 2 h vide. En automne, cette case est divisée en deux, dans l’ordre UTC+02 puis UTC+01. Une mesure absente reste vide. La pointe horaire peut différer de la pointe par demi-heure de la fiche.

Pour **Solde électrique**, les six filières doivent aussi être disponibles. L’échelle symétrique est centrée sur zéro. Une cellule rouge correspond à un solde horaire négatif, une bleue à un solde positif. Les demi-heures peuvent se compenser dans cette moyenne. Pour mesurer le déficit cumulé, consultez la fiche régionale.

![Solde électrique horaire des Hauts-de-France en juin 2025](docs/solde.png)

### Corrélations météo

Sélectionnez une carte de coefficient pour afficher les points et la droite de tendance. Chaque point représente une heure complète commune à la série électrique de la région et à la météo de son chef-lieu. Le calcul s’arrête aux heures RTE publiées. La jointure utilise les instants absolus. Les valeurs manquantes sont retirées uniquement pour la paire étudiée.

![Rayonnement à Paris et puissance solaire en Île-de-France en juin 2025](docs/correlations.png)

Le coefficient de Pearson est la covariance divisée par le produit des écarts-types. La droite est ajustée par moindres carrés sur les mêmes observations. L’interface exige au moins trois paires et deux séries non constantes. En juin 2025, le rayonnement à Paris et la production solaire en Île-de-France donnent **r = +0,93 sur 720 heures**. Les heures de nuit sont incluses. Une forte corrélation peut notamment refléter le cycle jour-nuit. Elle ne démontre pas à elle seule une causalité.

### Autonomie électrique

Le classement journalier ou mensuel utilise uniquement les demi-heures où les 12 régions disposent de la consommation et des six filières. Le nombre de créneaux communs est indiqué. Un avertissement signale les bilans partiels. La journée et le mois en cours s’arrêtent au dernier relevé RTE.

| Indicateur | Définition |
| --- | --- |
| Couverture | 100 × énergie produite / énergie consommée sur la période. Une consommation totale nulle rend le taux indisponible. Le taux national utilise les totaux des 12 régions. |
| Solde en GWh | Production moins consommation. Le solde ne mesure pas les flux physiques entre territoires. |
| Temps couvert | Pourcentage des demi-heures communes où la production régionale atteint ou dépasse la consommation régionale. |

Le **18 juin 2025** dans les Hauts-de-France, 117 469,5 MWh produits pour 116 742,5 MWh consommés donnent **100,6 % de couverture**. La demande est couverte pendant 26 demi-heures sur 48, soit **54,2 % du temps**. La carte électrique propose aussi « Autonomie électrique » pour voir le taux de chaque demi-heure. Le bleu indique une production au moins égale à la consommation, le rouge une production inférieure.

## Indicateurs et qualité

| Indicateur | Calcul |
| --- | --- |
| Puissance en MW | Valeur de la demi-heure pour les archives. Pour le provisoire, moyenne des deux puissances des quarts d’heure consécutifs de la même demi-heure. |
| Énergie en MWh | Somme des puissances moyennes en MW multipliées par 0,5 h. Une demi-heure à 100 MW fournit 50 MWh. |
| Production totale | Somme du nucléaire, de l’hydraulique, de l’éolien, du solaire, du thermique et des bioénergies. Le pompage, le stockage et les échanges sont exclus. |
| Solaire / consommation | `100 × énergie solaire / énergie consommée` sur les mêmes créneaux. Pour le total des 12 régions, on additionne les énergies avant de diviser. |
| Pointe de consommation | Maximum de la puissance consommée sur la période observée. La première occurrence est retenue en cas d’égalité. |

Une mesure vide ou marquée `ND` ou `-` reste manquante. Pour une demi-heure provisoire, chaque indicateur exige deux valeurs renseignées. Un trou sur la période rend indisponible le total de la seule série concernée. Le ratio exige un solaire complet et une consommation complète strictement positive. Un tiret signale une valeur indisponible et le gris signale l’absence de valeur sur la carte.

Exemple vérifiable dans l’archive du **18 juin 2025 en Île-de-France**. Les 48 relevés donnent 162 603 MWh consommés et 2 641,5 MWh solaires, soit **1,62 %**. La pointe atteint 8 052 MW à 13 h.

## Chaîne ELT

1. **Extraction**. Le [script Bash](scripts/extract.sh) appelle l’API Explore 2.1 avec `curl`. Au premier chargement, il vérifie le schéma et le filtre sur le 1er janvier 2025, qui doit compter 576 lignes (12 × 48). Le [catalogue](energymap/catalog.py) détermine les années d’archives et les mois provisoires disponibles. Le script télécharge chaque export CSV filtré sur `date_heure`, en fuseau `Europe/Paris`, borne de fin exclue. Les schémas et volumes sont contrôlés avant publication dans `data/raw/`. Les erreurs HTTP et les écarts de volume sont signalés dans les journaux.
2. **Chargement**. Le [chargeur Python](energymap/load.py) type les puissances, valide les codes, les dates, les doublons et le pas horaire. Il conserve les instants absolus en `TIMESTAMPTZ`. La vue DuckDB `releves` fournit une seule observation par région et instant en donnant priorité aux archives. La jointure cartographique utilise `properties.code = code_insee_region`. Les contours officiels sont fournis par Etalab, millésime 2025, à 1 000 m. [Contours administratifs sur data.gouv.fr](https://www.data.gouv.fr/datasets/contours-administratifs).
3. **Transformation**. Le [traitement SQL](energymap/transform.py) génère le calendrier réel des demi-heures. Une journée de Paris en compte 46, 48 ou 50. Les deux passages d’une même heure d’automne gardent leur décalage UTC. Les lignes du printemps portant une heure locale inexistante et doublonnant un instant valide sont isolées dans `ecarts_horaires`. Les autres collisions inattendues bloquent le chargement. Les tables `demi_heures`, `bilan_jour`, `bilan_mois` et `qualite` conservent les trous et permettent de contrôler la couverture.
4. **Exposition**. [Streamlit](app.py) lit les tables préparées en lecture seule. La carte et l’animation sont rendues localement dans le navigateur. Les courbes et comparaisons utilisent Plotly. Les bilans du jour et du mois en cours s’arrêtent au dernier créneau observé.

Pour l’année de référence 2025, le CSV compte **210 240 lignes**. La base retient **210 216 demi-heures régionales uniques**. Elle isole 24 lignes à l’heure de printemps et identifie 24 créneaux absents à l’heure d’automne. Le bilan d’octobre 2025 indique donc des données incomplètes.

## Synchronisation et vérifications

Pour rechercher immédiatement les nouveautés pendant que le serveur tourne, exécutez la commande suivante.

```bash
docker compose exec energymap python -m energymap.sync
```

Pour forcer un nouvel export des deux sources et recalculer tous les lots, exécutez la commande ci-dessous. Le verrou de synchronisation sérialise les écritures. La [nouvelle base](energymap/ingest.py) remplace l’ancienne après validation.

```bash
docker compose run --build --rm energymap ingest
```

Dès que l’application est accessible, vérifiez son état et exécutez les tests dans un autre terminal.

```bash
curl -fsS http://localhost:8501/_stcore/health
docker compose run --build --rm tests
```

Le contrôle HTTP renvoie `ok`. Les tests lisent le volume en lecture seule. Ils vérifient les conversions, les doublons, les heures d’été et d’hiver, le passage de deux quarts d’heure à une demi-heure, la priorité des archives et les bilans. Ils recalculent notamment les énergies nationales et les déficits du cas d’étude à partir des 576 lignes du 18 juin 2025. Les [tests du diagnostic](tests/test_balance.py) vérifient aussi les épisodes interrompus, les périodes appariées, les ratios indisponibles et les effectifs de l’histogramme. Les tests sur données réelles nécessitent un premier chargement.

## Déployer sur un serveur

La surcouche [compose.prod.yaml](compose.prod.yaml) ajoute [Caddy](https://caddyserver.com/) devant l’application. Caddy écoute sur les ports 80 et 443, obtient et renouvelle seul un certificat HTTPS Let’s Encrypt et relaie les requêtes vers Streamlit, WebSockets compris. L’application reste liée à `127.0.0.1:8501` et n’est jamais exposée directement. Les deux services redémarrent avec le serveur.

Sur une machine Linux avec Docker, un nom DNS pointant vers son adresse IP et les ports 80 et 443 ouverts :

```bash
git clone git@github.com:ibrahimfousfos/EnergyMap.git
cd EnergyMap
echo "ENERGYMAP_DOMAIN=energymap.example.org" > .env
docker compose -f compose.yaml -f compose.prod.yaml up -d --build
docker compose logs -f energymap
```

Le premier chargement des données prend plusieurs minutes. Caddy renvoie une erreur 502 tant que Streamlit n’a pas démarré. Prévoyez au moins 4 Go de mémoire vive.

Pour publier une nouvelle version, récupérez le code puis reconstruisez. Les données du volume `donnees` sont conservées.

```bash
git pull
docker compose -f compose.yaml -f compose.prod.yaml up -d --build
```

## Développement sans Docker

Sous Linux, avec Python 3.12, Bash et curl, les commandes suivantes utilisent le dossier `data/` du clone.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
bash scripts/start.sh
```

Dans un autre terminal avec l’environnement activé, lancez `python -m pytest -q` et `ruff check .`. Sur une application démarrée, le parcours facultatif [Playwright](tests/browser.py) contrôle les cinq vues, les polices, l’animation, les changements d’heure et l’affichage du classement d’autonomie sur mobile.

```bash
python -m pip install playwright
python -m playwright install --with-deps chromium
python tests/browser.py
```

Les tests unitaires météo fonctionnent hors ligne. Pour vérifier aussi le parcours dans le navigateur avec les réponses réelles d’Open-Meteo, utilisez `ENERGYMAP_TEST_WEATHER=1 python tests/browser.py` sur l’application démarrée.
