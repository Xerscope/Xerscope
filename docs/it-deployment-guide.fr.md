# Guide de déploiement pour la DSI

English: [IT deployment guide](it-deployment-guide.md)

Ce guide décrit comment xerscope est livré, ce qu'il attend d'un hôte et ce qu'il laisse à
l'organisme qui l'héberge. Il s'adresse à la direction des systèmes d'information (DSI) et au
responsable de la sécurité des systèmes d'information (RSSI) d'un organisme qui traite des
informations sensibles et prévoit d'héberger xerscope pour une équipe de planificateurs.

## Objet, public et statut

xerscope lit les exports hebdomadaires de plannings Primavera P6 (`.xer`) et en tire des rapports.
Il est livré sous la forme d'un paquet Python, d'images de conteneur (l'application web et les cinq composants placés
devant elle dans l'option C) et de deux fichiers Compose.

Vous décidez de la sensibilité des données, de la zone, de l'homologation et du durcissement de
l'hôte. Le guide vous donne des faits que vous pouvez vérifier dans le dépôt. Il ne revendique ni
conformité, ni certification, ni homologation. Lorsqu'il cite un document de référence français, il
indique la position des fichiers livrés par rapport à ce document et s'en tient là.

Trois mentions de statut ont un sens fixe. *Non fourni* : le dépôt ne contient rien sur ce point.
*Non établi* : les fichiers ne permettent pas de trancher. *À la charge de l'exploitant* : la
décision ou le réglage vous revient.

### Options de déploiement et état de leurs tests

Le tableau 1 liste les quatre façons d'exécuter l'application web et ce que le projet teste pour
chacune.

**Tableau 1.** Options de déploiement et état de leurs tests

| Option | Description | Livrée | Testée par le projet |
|---|---|---|---|
| A | Le poste de travail d'un planificateur, `uv run xerscope app`, interface de bouclage uniquement | Oui : l'arborescence des sources et [`uv.lock`](../uv.lock) | La suite de tests s'exécute en intégration continue (CI) sur Python 3.11 et 3.14 à chaque poussée (push) sur `main` et à chaque demande de fusion (pull request). Le réglage `address = "localhost"` du paquet maintient l'application sur l'interface de bouclage |
| B | L'image locale avec [`compose.yaml`](../compose.yaml), publiée sur l'interface de bouclage de l'hôte, sans authentification | Oui | [`tests/test_docker.py`](../tests/test_docker.py) fige la publication sur l'interface de bouclage, l'utilisateur non root, la construction à partir du fichier de verrouillage et le contexte de construction. La tâche (job) de CI `container` construit l'image, la démarre, lit `/_stcore/health` sur le port 8501, lit un dossier monté et exécute chaque page dans l'image sur les fichiers de démonstration |
| C | La pile distante [`deploy/compose.yaml`](../deploy/compose.yaml) : Tailscale Funnel et Caddy sur deux nœuds, oauth2-proxy et son magasin de sessions, Pocket ID, l'application | Oui | `tests/test_docker.py` fige l'agencement. La tâche de CI `deploy` exécute la pile sans l'application et sans connexion à un tailnet, derrière un relais TCP, avec des certificats de Pebble, le serveur de test de Let's Encrypt, et vérifie ses réponses ([`tests.yml`](../.github/workflows/tests.yml)). Le workflow [`signed-in.yml`](../.github/workflows/signed-in.yml) connecte un lecteur avec une clé d'accès (passkey) sur la pile entière. Il démarre ensuite seuls les services de l'agencement sur deux machines et vérifie qu'ils n'ont aucune sortie ; aucun test du projet ne couvre votre pare-feu. Aucun test n'exerce Funnel, la politique du tailnet ou le certificat de Let's Encrypt lui-même |
| D | Un serveur interne derrière votre propre mandataire inverse et votre propre authentification, sans Tailscale | Non | Non |

Les procédures Docker de ce guide combinent les fichiers livrés avec des commandes Docker et Compose
standard. Le projet teste les propriétés nommées dans le tableau 1, non chaque procédure de bout en
bout.

### Versions

Le guide décrit le dépôt tel qu'il était le 24/12/2026 ; là où il diffère d'un fichier lié, le fichier fait foi.
La version du paquet est `1.0.0rc1`
([`pyproject.toml`](../pyproject.toml)), et [`CHANGELOG.md`](../CHANGELOG.md) (en anglais) liste son
contenu ; son tag git et son tag d'image s'écrivent `v1.0.0-rc.1` et `1.0.0-rc.1`. La ligne de commande n'a pas
d'option `--version` et l'application n'affiche sa version sur aucune page.

Le logiciel est propriétaire : [`LICENSE`](../LICENSE) (en anglais) indique qu'aucune licence n'est
accordée. Les polices embarquées sont sous licence SIL Open Font License 1.1
([`NOTICE`](../NOTICE), en anglais).

## Présentation du système

xerscope est un outil de lecture. Il analyse les exports que les planificateurs produisent chaque
semaine, recalcule le planning, exécute des contrôles de qualité et dessine des pages (Gantt, valeur
acquise, journal des modifications, tendance des jalons). Il n'écrit jamais dans un export et ne se
connecte jamais à une base de données P6.

### Composants, utilisateurs et données

L'application web est une application Streamlit démarrée par la commande `xerscope app`. Le même
paquet fournit une ligne de commande (`check`, `export`, `sample`, `lexicon` et huit autres
commandes). Les images Caddy, Tailscale, oauth2-proxy, Valkey et Pocket ID ne concernent que l'option C.

Deux catégories de personnes utilisent un déploiement. Les planificateurs ouvrent les pages dans un
navigateur. Un administrateur de l'hôte installe les fichiers, dépose les exports dans un dossier et
détient les secrets. Tout s'exécute sur votre hôte : les fichiers livrés ne donnent au fournisseur
aucun accès à un déploiement, et les statistiques d'utilisation sont désactivées dans les réglages
Streamlit du paquet (`gatherUsageStats = false`).

L'application lit des fichiers `.xer`, ainsi que des exports P6 XML lorsqu'ils contiennent une
Baseline (planning de référence). Elle lit aussi des standards écrits sous forme de fichiers `.toml`
et, sur deux pages, de petits rapports `.csv` exportés de P6. La page Site items lit un export de liste
Dalux (`.xlsx`) avec son fichier de colonnes (`.toml`), et la page Report une mise en page de rapport
(`.toml`). Un planning contient des noms
d'activité, des noms de WBS, des Activity Codes (codes d'activité), des valeurs de User Defined
Fields (champs définis par l'utilisateur), des ressources, des dates, des durées, des unités, des
coûts et de la logique.

Vous décidez du niveau de sensibilité de ces fichiers, et les informations classifiées sont hors du
périmètre de ce guide. Le dépôt ne contient aucun planning réel : la série de démonstration écrite
par `xerscope sample` est synthétique (huit fichiers, de `PRJ-ALPHA_2026-08-31.xer` à
`PRJ-ALPHA_2026-10-19.xer`).

### Ce qui est stocké, et où

La conception garde les données de planning en mémoire : un export qui n'est jamais copié ne peut
pas être oublié quelque part. Le tableau 2 donne le détail et les exceptions.

**Tableau 2.** Où les données sont stockées, et pour combien de temps

| Emplacement | Contenu | Durée de vie |
|---|---|---|
| Mémoire de session de l'application | Octets téléversés, fichiers analysés, résultats calculés (au plus 128 résultats en cache par session), tables de correspondance de l'outil d'anonymisation (au plus quatre jeux) | La session. xerscope ne fixe pas la durée pendant laquelle Streamlit conserve une session après le départ du navigateur |
| Mémoire du processus de l'application | Le lexique du champ **Ask the schedule** (Interroger le planning), lu une fois par processus ; dans l'option C, la liste des connexions vues et terminées (`sub` du lecteur, heures, navigateur) | Le processus |
| Répertoire temporaire | Un fichier téléversé de plus de 1 Mo passe par un fichier temporaire pendant son arrivée, sans nom sous Linux et supprimé une fois lu (gestionnaire de téléversement de Streamlit, d'après son code source). Dans les deux fichiers Compose, `/tmp` est un tmpfs, c'est-à-dire de la mémoire | Le téléversement |
| Dossier du lexique (option C) | `generated/variants.toml` et `generated/report.txt`, écrits par `lexicon-init` ; l'application n'y écrit rien | Remplacés à chaque exécution |
| Volumes `tailscale-state` et `tailscale-auth-state` (option C) | L'identité de chacun des deux nœuds Tailscale | Jusqu'à la suppression du volume |
| Volume `issuer-keys` (option C) | Les clés publiques de Pocket ID, avec lesquelles l'application vérifie les jetons d'identité | Réécrit à chaque démarrage de la pile |
| Dossier `pocket-id-data/` (option C) | Les comptes des lecteurs (nom, adresse électronique), la partie publique de leurs clés d'accès, le journal d'audit des connexions | Jusqu'à suppression ; le journal d'audit 90 jours |
| Dossiers `secrets/`, `pki/`, `readers/` (option C) | Trois valeurs secrètes ; l'autorité interne et les clés des liaisons ; la liste des identifiants de compte des lecteurs | Jusqu'à suppression |
| Dossier `caddy-data/` (option C) | Le certificat, la clé privée et le compte ACME de chaque nom public | Conservés d'un redémarrage à l'autre, jusqu'à la suppression du dossier |
| Journaux des conteneurs, et la machine des journaux si vous en mettez une en place (option C) | Voir [Journalisation](#journalisation) de ce guide | Fixée par le service Docker ; 90 jours sur la machine des journaux |
| Dossier des exports | Vos fichiers, montés en lecture seule (`:ro`) dans les deux fichiers Compose | Celle que vous décidez |

Les téléchargements sont construits en mémoire. xerscope n'utilise aucun cache de données de
Streamlit (`st.cache_data`, `st.cache_resource`). Un visiteur ne voit donc jamais, par le code de
l'application, les fichiers qu'un autre visiteur a chargés.

### Données personnelles dans un export

Un export peut identifier des personnes, ce qui compte pour votre registre des activités de
traitement. La CNIL définit la donnée personnelle comme « toute information se rapportant à une
personne physique identifiée ou identifiable. » Le tableau 3 liste ce que le code lit.

**Tableau 3.** Données personnelles dans un export

| Donnée du fichier | Affichée par l'application | Écrite dans un téléchargement non anonymisé |
|---|---|---|
| Ligne d'en-tête (`ERMHDR`) : identifiant de connexion et nom complet de l'utilisateur qui exporte, nom de la base de données | Non : seulement la version et le produit | Non |
| Ressources : `rsrc_name`, `rsrc_short_name` (une ressource peut être une personne nommée) | Oui : panneau d'activité, journal des modifications, libellés du champ **Ask the schedule** | Oui : `fact_assignment` contient `rsrc_id`, `rsrc_short_name`, `rsrc_name` |
| Noms d'activité, noms de WBS, valeurs d'Activity Codes, valeurs de User Defined Fields | Oui | Oui |
| Colonnes d'audit de P6 (`create_user`, `update_user`) | Non : aucun code ne les lit | Non |
| Export de liste Dalux : sujet de la réserve (texte libre), numéro, local, lot, statut, date de création ([`dalux/columns.toml`](../src/xerscope/dalux/columns.toml) ; la description n'est pas lue) | Oui, sur la page Site items | Numéro, local, lot, ouvert ou fermé et date de création ; pas de sujet |

Les pages affichent toujours les données des fichiers eux-mêmes. Le bouton bascule
**Anonymous exports** (Exports anonymes) de la barre latérale est activé par défaut et ne modifie
que les téléchargements. Lorsqu'il est activé, les Task ID (identifiants d'activité) et les codes de
WBS, de projet, de ressource, de rôle et d'OBS deviennent des codes `X<kind><hex>` dérivés par
HMAC-SHA256 avec une clé tirée pour la session. Les noms sont reconstruits à partir des nouveaux
codes, les coûts sont mis à 0, les textes autres que les mots de xerscope et de P6
sont vidés et les champs utilisateur de l'en-tête
deviennent `ANON`. Un fichier qui contient encore une valeur d'origine est refusé au lieu d'être
remis. Les dates, les durées, les unités et la logique restent inchangées ; les noms des unités de mesure deviennent
`Unit 1`, `Unit 2`.

N'importe quel visiteur peut désactiver le bouton bascule pour une session, et aucun réglage ne
l'impose. Lorsqu'il est désactivé, l'export des tables se nomme
`<project code>_xerscope_<format>.zip`. Dans l'option C, les traces des lecteurs sont en plusieurs
endroits : les journaux des deux Caddy (adresse IP), les comptes et le journal d'audit de Pocket ID
(adresse électronique, adresse IP, navigateur) et la liste des connexions de l'application
([security.md](security.md), en anglais).

Pour votre registre, deux points découlent des fichiers livrés. La finalité du traitement est
à la charge de l'exploitant : le logiciel lit les exports et dessine les rapports nommés dans la
présentation du système, et rien d'autre. Quant aux personnes qui peuvent voir les données
personnelles, toute personne qui peut ouvrir l'application voit les mêmes pages, car l'application
n'a pas de rôle. L'administrateur de l'hôte peut lire le dossier des exports, le dossier du lexique
et les journaux. Les fichiers livrés ne donnent aucun accès au fournisseur.

## Cadre réglementaire et éléments pour l'homologation

Le régime applicable à votre déploiement dépend de qui vous êtes et de ce que contiennent les
plannings. Le fournisseur n'affirme rien à ce sujet. Cette section consigne ce que disent les
documents de référence français, afin que vous puissiez situer xerscope dans votre propre analyse.
Pour les références complètes, consultez [Références](#références) de ce guide.

### Régimes laissés à votre appréciation

Le tableau 4 liste chaque régime avec ce qu'énoncent les documents cités.

**Tableau 4.** Régimes et ce qu'énoncent les documents cités

| Régime | Ce que disent les documents cités | Source |
|---|---|---|
| RGS | Le guide de l'homologation le cite parmi les réglementations qui rendent l'homologation obligatoire, pour les systèmes « traitant d'informations entre administrations ou entre administrations et administrés ». Le RGS n'est cité qu'à travers ce guide de l'homologation | Guide de l'homologation de l'ANSSI et de la DINUM, Version 2.2 – Mars 2026 |
| Décret sur le système d'information de l'État | Désigné comme « décret n°2022-513 du 8 avril 2022 relatif à la sécurité numérique du système d'information et de communication de l'Etat ». Cité uniquement à travers ce guide de l'homologation | Même guide, §2.4 |
| II 901 | « Tout SI sensible doit être homologué. Toutes les interconnexions de ce SI doivent également être homologuées. » Pour les informations Diffusion Restreinte, « l'application de l'II 901 est obligatoire. » ; pour les informations ordinaires, « ni l'IGI 1300 ni l'II 901 ne s'appliquent. » L'instruction n'est citée qu'à travers le guide ANSSI-PG-075 | ANSSI-PG-075, Version 1.2, 24/09/2021 |
| IGI 1300 | « La mention Diffusion Restreinte n'est pas un timbre de classification mais une mention de protection. » « La transmission d'informations Diffusion Restreinte est interdite sur le réseau Internet ou sur tout autre système d'information non homologué Diffusion Restreinte, sauf à faire l'objet de mesures de protection particulières ». La formulation de ces deux citations n'est pas établie : comparez-la à l'instruction avant de vous y fier | SGDSN, IGI 1300, fichier `igi-1300-20210809.pdf` |
| LPM, opérateurs d'importance vitale | « Ces obligations s'appliquent aux systèmes d'information d'importance vitale (SIIV) désignés par les OIV et comprennent la déclaration d'incidents, la mise en œuvre d'un socle de règles de sécurité ». Une plaquette de 2016 : elle ne prouve pas l'état actuel du code de la défense | Plaquette du SGDSN « La sécurité des activités d'importance vitale – Objectifs et enjeux » |
| NIS 2 | « La transposition de la directive NIS 2 en France est en cours. » Le référentiel ReCyF est un document de travail (« VERSION DE TRAVAIL ») | Page NIS 2 de l'ANSSI, telle que publiée le 26 novembre 2026. ReCyF, Version 2.5 du 17/03/2026 |
| SecNumCloud | « Ce document constitue le référentiel d'exigences applicables à un prestataire de services d'informatique en nuage (SecNumCloud), ci-après dénommé le « prestataire ». » Le fait qu'il concerne ou non un serveur situé dans vos locaux n'est pas établi | Référentiel SecNumCloud, Version 3.2 du 8 mars 2022 |
| RGPD | La sécurité « s'impose à tout responsable de traitement et sous-traitant à travers l'article 32 du Règlement général sur la protection des données (RGPD). » « Le registre est prévu par l'article 30 du RGPD. » | CNIL, guide de la sécurité (fiches datées du 14 mars 2024 ; la phrase sur l'article 32 figure sur <https://www.cnil.fr/fr/securite-avant-propos>) et page sur le registre (13 avril 2018) |

Ces pages ne disent pas si le fournisseur est un « sous-traitant » au sens du RGPD. La réponse
dépend du fait que le fournisseur traite ou non des données pour votre compte, et rien dans les
fichiers livrés ne donne au fournisseur un accès à vos données.

Les fichiers livrés visent un poste de travail (options A et B) et, pour l'option C, un hôte
Linux avec Docker Compose (`deploy/compose.yaml`). Si vous
choisissez plutôt une offre cloud, les questions que SecNumCloud soulève pour les systèmes sensibles
vous reviennent. Le guide de l'ANSSI sur l'hébergement dans le cloud note que la qualification « ne
préjuge en revanche pas du niveau de sécurité des services numériques des clients qui seront portés
par ces offres cloud. »

### Homologation

Le guide de l'homologation définit la décision d'homologation comme « un préalable à toute
utilisation d'un système d'information. » Il décrit trois niveaux (simplifié, intermédiaire,
renforcé), choisis d'après la criticité et l'exposition du système. Ces deux cotations, ainsi que le
niveau, relèvent de votre décision. L'échelle d'exposition compte lorsque vous comparez les
options : « faible : Le système d'information est ouvert uniquement sur des réseaux maîtrisés (par
exemple sur un intranet). » et « total : Le système d'information est directement ouvert sur
Internet ». L'option C publie une URL sur Internet.

Le guide ne nomme aucun dossier qu'un fournisseur d'application doit remettre. Le tableau 5 fait
correspondre les pièces du dossier d'homologation, avec les intitulés de ligne que le guide imprime,
aux sections de ce guide. La pièce exigée à chaque niveau n'est pas établie.

**Tableau 5.** Pièces du dossier d'homologation et sections de ce guide

| Pièce du dossier | Sections de ce guide | Non fourni |
|---|---|---|
| « Document d'accompagnement » | Présentation du système ; Matrice de flux ; Écarts connus et risques résiduels | Les volumes de vos propres données |
| « Dossier d'architecture technique » | Architecture ; Matrice de flux ; Comptes, authentification, sessions et secrets ; Durcissement des conteneurs | Voir le tableau 6 |
| « Matrice de conformité » | Durcissement des conteneurs au regard d'ANSSI-FT-082 | Tout autre socle de mesures, tel que les 42 mesures du guide d'hygiène |
| « Analyse de risque » | Écarts connus et risques résiduels, comme élément d'entrée | L'analyse elle-même |
| « Procédures d'exploitation » | Procédures | La gestion des utilisateurs et le traitement des incidents |
| « Plan de maintien en condition opérationnelle » | Procédures (contrôle de santé, sauvegarde) ; politiques de redémarrage dans Durcissement des conteneurs | Le plan lui-même |
| « Plan de maintien en condition de sécurité » | Origine et intégrité des images et des dépendances ; procédures de mise à jour et de retour arrière | Un canal de notification de la part du fournisseur |
| « Plan d'action » | Dernière colonne du tableau des écarts, comme élément d'entrée | Le plan lui-même |
| « Plan de résilience » | Procédure de sauvegarde et de restauration | Le plan lui-même. Le temps de reconstruction n'est pas établi |
| « Audits » | Tests et analyses nommés dans ce guide | Le dépôt ne contient aucun rapport d'audit ni de test d'intrusion |
| « « Historique » du système d'information » | `CHANGELOG.md` | Un historique des versions publiées : aucune version publiée n'existe |

La fiche de l'ANSSI « Les Essentiels – Architecture sécurisée de SI » liste les thèmes « à
développer dans un dossier d'architecture technique ». Le tableau 6 indique où ce guide traite
chaque thème.

**Tableau 6.** Thèmes du dossier d'architecture technique et endroits où ce guide les traite

| Thème, tel qu'imprimé | Où |
|---|---|
| « Contextes métier et réglementaire, nature et sensibilité des données et traitements » | Présentation du système ; cette section. Sensibilité : à la charge de l'exploitant |
| « Identification, authentification et gestion des droits d'accès » | Comptes, authentification, sessions et secrets |
| « Cloisonnement réseau, système et stockage » | Architecture ; Durcissement des conteneurs |
| « Chiffrement des données en transit et au repos » | En transit : Architecture (TLS). Au repos : non fourni, les fichiers livrés ne chiffrent rien |
| « Filtrage des flux » | Matrice de flux. Le filtrage lui-même : à la charge de l'exploitant |
| « Accès à distance (nomadisme numérique, tiers) » | Architecture, option C. Accès du fournisseur : aucun livré |
| « Administration (dont la gestion des comptes à privilèges et DevSecOps) » | Comptes ; Origine et intégrité |
| « Maintien en condition de sécurité (MCS) » | Origine et intégrité ; Procédures |
| « Interconnexions (dont celle à Internet) » | Matrice de flux |
| « Protection contre les codes malveillants » | Non fourni |
| « Sécurité physique, contrôle d'accès et vidéoprotection » | À la charge de l'exploitant |
| « Continuité et reprise d'activité (dont les sauvegardes) » | Procédures (sauvegarde et restauration) |
| « Supervision de sécurité (journalisation, détection, traitement des incidents) » | Journalisation. Détection et traitement des incidents : non fourni |

## Architecture

L'architecture découle d'un fait : l'application détient les plannings et n'a pas d'authentification
propre. Chaque option se définit donc par ce qui se trouve entre un navigateur et le port 8501.

### Composants et images

Le tableau 7 est l'inventaire des composants. Les condensés (digests) n'y sont pas recopiés, car Dependabot les fait
évoluer : les lignes `FROM` de chaque Dockerfile font référence.

**Tableau 7.** Composants et images

| Composant | Construit à partir de | Versions | S'exécute sous | Contenu |
|---|---|---|---|---|
| Image de l'application `ghcr.io/xerscope/xerscope` (étiquette locale `xerscope:latest`) | [`Dockerfile`](../Dockerfile) : construction sur `ghcr.io/astral-sh/uv`, exécution sur `gcr.io/distroless/cc-debian13:nonroot`, chacun épinglé par condensé | CPython 3.14 (mineure seulement) ; Streamlit, pandas, plotly et pyarrow comme verrouillés dans `uv.lock` | uid et gid 65532 | L'interpréteur, `/app/.venv`, un `/data` vide. Ni shell ni gestionnaire de paquets (d'après le `Dockerfile`) |
| Image Caddy `xerscope-caddy` (les deux nœuds) | [`deploy/caddy/Dockerfile`](../deploy/caddy/Dockerfile) | Caddy 2.11.9, le module `caddy-ratelimit` à un commit, un adaptateur de configuration du projet (aucun ticket de session TLS) | 65532 | Caddy et les deux modules |
| Image Tailscale `xerscope-tailscale` (les deux nœuds) | [`deploy/tailscale/Dockerfile`](../deploy/tailscale/Dockerfile) : la version recompilée avec un Go et un `golang.org/x/net` corrigés | Tailscale 1.106.6 | L'utilisateur de l'image de base (root), sans capability | Celui de Tailscale |
| Image oauth2-proxy `xerscope-oauth2-proxy` | [`deploy/oauth2-proxy/Dockerfile`](../deploy/oauth2-proxy/Dockerfile), de la même façon | 7.15.6 | 65532 | Un binaire |
| Magasin de sessions : l'image `valkey/valkey` du projet Valkey (Docker Hub), non construite ici | Épinglée par condensé dans `deploy/compose.yaml` | 9.2.2 | 65532 | Valkey, un magasin de clés et de valeurs (licence BSD) |
| Image Pocket ID `xerscope-pocket-id` | [`deploy/pocket-id/Dockerfile`](../deploy/pocket-id/Dockerfile) : la version recompilée, avec un correctif qui refuse PKCE `plain` et les jetons de rafraîchissement | 2.19.3 | 65532 | Pocket ID, le fournisseur d'identité |
| Polices | `src/xerscope/app/static/` | Hanken Grotesk, IBM Plex Sans et IBM Plex Mono, sous-ensembles latins | Servies par l'application | Quatre fichiers `.woff2` et leurs textes de licence |

Les images publiées sont construites pour une seule architecture, `linux/amd64`. Les périodes de support et les dates de
fin de vie des composants tiers ne sont pas fournies.

Le contenu côté navigateur est limité par construction. Les polices viennent de l'application, le JavaScript et la feuille
de style du Gantt sont des fichiers du paquet, et la politique que fixe le `Caddyfile` ne laisse le navigateur charger que
depuis le site.

### Réseaux et volumes

Dans l'option B, `compose.yaml` n'a pas de clé `networks:` : Compose crée un réseau de projet pour l'unique service, et la
seule publication est `"127.0.0.1:8501:8501"`.

Dans l'option C, `deploy/compose.yaml` n'a pas de clé `ports:` et déclare quatre réseaux. `egress` est un pont ordinaire,
pour les deux nœuds Tailscale (et chaque Caddy, qui partage l'espace de noms réseau de son nœud). `internal` n'a pas de
passerelle : le nœud de l'application, oauth2-proxy et l'application. `identity` n'en a pas non plus : le nœud
d'identité, oauth2-proxy, Pocket ID et `issuer-keys`. `sessions` n'en a pas : oauth2-proxy et son magasin de sessions. Le nœud d'identité ne partage jamais un réseau avec l'application.
`lexicon-init` a `network_mode: none`. Sur deux machines, [`deploy/compose.services.yaml`](../deploy/compose.services.yaml)
publie trois ports : `internal` et `identity` ont alors une passerelle, sans traduction d'adresse, et les conteneurs
n'interrogent aucun DNS extérieur. Le tableau 8 liste chaque montage des deux fichiers Compose ; les secrets de
`deploy/secrets/` s'y ajoutent, comme secrets Compose sous `/run/secrets`.

**Tableau 8.** Montages des deux fichiers Compose

| Fichier | Service | Montage | Mode |
|---|---|---|---|
| `compose.yaml` | `xerscope` | `./exports:/data` | Lecture seule |
| `deploy/compose.yaml` | `tailscale` | `tailscale-state:/var/lib/tailscale` (volume nommé) | Lecture-écriture |
| `deploy/compose.yaml` | `tailscale-auth` | `tailscale-auth-state:/var/lib/tailscale` (volume nommé) | Lecture-écriture |
| `deploy/compose.yaml` | `tailscale`, `tailscale-auth` | `./tailscale-serve.json:/config/serve.json` | Lecture seule |
| `deploy/compose.yaml` | `caddy` | `./Caddyfile:/etc/caddy/Caddyfile` | Lecture seule |
| `deploy/compose.yaml` | `caddy-auth` | `./Caddyfile.auth:/etc/caddy/Caddyfile` | Lecture seule |
| `deploy/compose.yaml` | `caddy` | `./caddy-data/app:/data` | Lecture-écriture |
| `deploy/compose.yaml` | `caddy-auth` | `./caddy-data/auth:/data` | Lecture-écriture |
| `deploy/compose.yaml` | `caddy`, `caddy-auth`, `oauth2-proxy`, `issuer-keys`, `sessions` | `./pki/ca.crt:/pki/ca.crt` | Lecture seule |
| `deploy/compose.yaml` | `sessions` | `./pki/sessions.crt:/pki/sessions.crt` | Lecture seule |
| `deploy/compose.yaml` | `sessions` | `./pki/sessions.key:/pki/sessions.key` | Lecture seule |
| `deploy/compose.yaml` | `xerscope` | `./pki/app.crt:/pki/app.crt` | Lecture seule |
| `deploy/compose.yaml` | `xerscope` | `./pki/app.key:/pki/app.key` | Lecture seule |
| `deploy/compose.yaml` | `oauth2-proxy` | `./pki/oauth2.crt:/pki/oauth2.crt` | Lecture seule |
| `deploy/compose.yaml` | `oauth2-proxy` | `./pki/oauth2.key:/pki/oauth2.key` | Lecture seule |
| `deploy/compose.yaml` | `pocket-id` | `./pki/idp.crt:/pki/idp.crt` | Lecture seule |
| `deploy/compose.yaml` | `pocket-id` | `./pki/idp.key:/pki/idp.key` | Lecture seule |
| `deploy/compose.yaml` | `xerscope`, `oauth2-proxy` | `./readers:/readers` | Lecture seule |
| `deploy/compose.yaml` | `pocket-id` | `${XERSCOPE_IDP_DATA:-./pocket-id-data}:/app/data` | Lecture-écriture |
| `deploy/compose.yaml` | `issuer-keys` | `./issuer_keys.py:/issuer_keys.py` | Lecture seule |
| `deploy/compose.yaml` | `issuer-keys` | `issuer-keys:/issuer` (volume nommé) | Lecture-écriture |
| `deploy/compose.yaml` | `xerscope` | `issuer-keys:/issuer` | Lecture seule |
| `deploy/compose.yaml` | `xerscope`, `lexicon-init` | `${XERSCOPE_EXPORTS:-../exports}:/data` | Lecture seule |
| `deploy/compose.yaml` | `xerscope`, `lexicon-init` | `${XERSCOPE_LEXICON_DIR:-./lexicon}:/lexicon` | Lecture seule |
| `deploy/compose.yaml` | `lexicon-init` | `${XERSCOPE_LEXICON_DIR:-./lexicon}/generated:/lexicon/generated` | Lecture-écriture |

### Option A : un poste de travail avec uv

Le planificateur exécute le paquet depuis une copie de travail du dépôt. Avec son hôte par défaut,
`xerscope app` se lie à `localhost` et n'émet aucune requête sortante au démarrage. Une négociation
WebSocket (handshake) dont l'`Origin` n'est ni l'hôte de la requête ni localhost amène Streamlit
à interroger `checkip.amazonaws.com` (port 80, puis 443), au plus une fois par démarrage de
l'application, pour comparer l'origine aux adresses de la machine. La requête ne transporte aucune donnée de planning, et la négociation est refusée.
Rien ne sépare l'application des autres processus du poste de travail. Le champ de dossier de la
fenêtre **Files** (Fichiers) lit n'importe quel dossier situé sous une
racine : `XERSCOPE_FOLDER_ROOT`, sinon le dossier que désigne `XERSCOPE_DATA`, sinon le
répertoire personnel. Un fichier de ce dossier qui est un lien vers un fichier hors de cette racine est refusé.
Cette option convient à un planificateur sur une machine et ne vous donne
aucune maîtrise centralisée.

### Option B : l'image locale sur l'interface de bouclage de l'hôte

La même application s'exécute dans un conteneur doté d'un système de fichiers racine en lecture
seule, sans aucune capability et avec un dossier des exports en lecture seule. Le port est publié
sur l'interface de bouclage de l'hôte : l'application est donc joignable depuis l'hôte lui-même et
de nulle part ailleurs. Il n'y a pas d'authentification. La mémoire et les processus sont limités
(tableau 19). Les données ne sont pas verrouillées : le champ de téléversement, le champ de dossier (limité à `/data`)
et la page Debug (Débogage) sont disponibles. Un commentaire de `compose.yaml` énonce le choix de
conception : « Exposing it (e.g. "8501:8501") is a deliberate choice; put authentication in front. »
(l'exposer, par exemple avec « 8501:8501 », est un choix délibéré. Placez une authentification
devant).

### Option C : la pile distante livrée

L'option C est un point d'entrée public sur Internet relayé par un service tiers, où chaque lecteur se connecte avec sa
propre clé d'accès ([ADR-0031](adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md), en anglais). Une requête vers
`https://xerscope.<tailnet>.ts.net/<XERSCOPE_PATH>/` atteint Tailscale Funnel, qui la relaie au conteneur `tailscale`.
tailscaled transmet le flux TCP sans l'ouvrir ([`deploy/tailscale-serve.json`](../deploy/tailscale-serve.json)) à Caddy
par l'interface de bouclage, derrière un en-tête de protocole PROXY : TLS se termine dans Caddy, qui obtient le certificat
du nom public auprès de Let's Encrypt et en garde la clé dans `caddy-data/`
([ADR-0046](adr/0046-the-visitors-tls-ends-in-caddy.md), en anglais). Caddy demande à oauth2-proxy si le visiteur a une
session ; sinon, le visiteur est envoyé à Pocket ID, qui a son propre nom public (`xerscope-auth.<tailnet>.ts.net`, un
second nœud et un second Caddy) et demande la clé d'accès avec son code ou sa biométrie. À partir de Caddy, chaque liaison
est en TLS avec les certificats de [`deploy/pki.sh`](../deploy/pki.sh).

Les deux noms publics ne répondent qu'en TLS 1.3, sans ticket de session, avec une clé ECDSA P-384 à partir de leur
prochaine délivrance. Un lecteur a besoin d'un navigateur à jour : au minimum Chrome 70, Edge 79, Firefox 63 ou Safari 14
(iOS 12.2) ([caniuse](https://caniuse.com/tls1-3)).

Le fait que Tailscale ne puisse pas lire le trafic repose sur la configuration. tailscaled s'exécute sur votre hôte,
détient la clé du nœud et reçoit tout le port 443 : un tailscaled modifié ou reconfiguré pourrait obtenir son propre
certificat pour le nom et y terminer TLS. Cela apparaîtrait dans les journaux publics de Certificate Transparency, que
lit la vérification quotidienne de [deploy.md](deploy.md) §12.

[`deploy/Caddyfile`](../deploy/Caddyfile) répond 404 à tout chemin hors du préfixe, avant toute connexion : les
analyseurs trouvent chaque nom `*.ts.net` dans les journaux de certificats. À l'intérieur, une limite de débit vient
d'abord, puis la connexion, puis l'application. Le nœud d'identité répond 404 sans son entrée secrète. Le service de
l'application est verrouillé (`XERSCOPE_DATA_LOCKED: "true"`) : pas de champ de dossier, pas de téléversement de `.xer`,
pas de page Debug sauf si vous la demandez. Pour la marche à suivre sur un hôte Linux, voir le
[guide de déploiement](deploy.md) (en anglais) ; pour qui peut faire quoi, les clés, les journaux et les limites,
[security.md](security.md) (en anglais).

Une organisation sensible doit confronter cette option à ses propres règles. Aucun texte de l'ANSSI ou de la CNIL cité
dans ce guide ne traite nommément des services tiers de tunnel ou de relais. Le tableau 9 associe chaque propriété de la
pile livrée qu'un évaluateur doit peser à la recommandation la plus proche des documents cités.

**Tableau 9.** Propriétés de l'option C et recommandations les plus proches

| Propriété de la pile livrée | Recommandation la plus proche | Énoncé |
|---|---|---|
| L'application est joignable depuis Internet | ANSSI-PA-054, R40 « Ne pas exposer d'applications métiers directement sur Internet » | « Celles-ci ne doivent être accessibles qu'une fois le poste nomade connecté au VPN de l'entité. » |
| Les appareils des visiteurs ne sont pas authentifiés : pas de certificat client | ANSSI-PA-054, R40- « Dégradé À défaut - Authentifier les postes nomades avec une fonction dédiée en cas d'exposition d'applications métiers sur Internet » | « avec un serveur intermédiaire reverse-proxy et une configuration stricte reposant sur mTLS (mutual TLS). » L'énoncé vient du paragraphe qui introduit R40- |
| Les requêtes entrantes arrivent par des connexions que les conteneurs Tailscale ouvrent vers l'extérieur, puisqu'aucun port n'est publié | ANSSI-PA-066, R4 « Rendre incontournable la passerelle Internet sécurisée » | « Tout système d'information nécessitant une interconnexion avec Internet doit être protégé par une passerelle Internet sécurisée » |
| Le relais est exploité par un tiers. Tel que livré, il transmet le TLS du visiteur sans l'ouvrir : il voit les noms, les adresses, les heures et les volumes. Un tailscaled modifié ou reconfiguré sur l'hôte pourrait obtenir son propre certificat et lire le trafic | ANSSI-PA-066, R15- « Évaluer rigoureusement les risques d'une offre non qualifiée par l'ANSSI pour les fonctions relais externalisées » | « l'analyse de risque doit être menée avec d'autant plus de rigueur et d'exhaustivité. » |
| Le mandataire inverse, l'application web et le démon du relais s'exécutent sur une seule machine physique, sur deux machines virtuelles aussi | ANSSI-PA-066, p. 17, R11, R12 et R13 | Voir [security.md](security.md), « One physical machine » (en anglais) |

Un lecteur peut désactiver **Anonymous exports** et télécharger des tables non anonymisées. Les hôtes et les ports dont
les conteneurs Tailscale ont besoin ne sont pas établis par les fichiers, et aucune variable de serveur mandataire n'est
définie.

### Option C sur deux machines virtuelles

La même pile peut fonctionner sur deux machines virtuelles séparées par un pare-feu
([ADR-0048](adr/0048-the-relay-and-the-services-on-two-machines.md), en anglais) : le relais, qu'Internet atteint (Tailscale
et Caddy, [`deploy/compose.relay.yaml`](../deploy/compose.relay.yaml)), et les services, avec les exports, les comptes et les
secrets ([`deploy/compose.services.yaml`](../deploy/compose.services.yaml)). `COMPOSE_FILE`, dans le `.env` de chaque machine,
choisit le fichier. Une seule machine reste le choix par défaut.

Qui prend le relais n'a alors ni secret des services, ni compte, ni fichier d'export. Il lit encore ce que lisent les
lecteurs connectés, peut utiliser un lien de connexion ou une session d'administrateur qui passe par lui, et atteint
directement l'application, oauth2-proxy et Pocket ID. Il reste un serveur, un hyperviseur et un pare-feu : l'écart avec R11,
R12 et R13 d'ANSSI-PA-066 demeure ([security.md](security.md), « One physical machine », en anglais).

Le pare-feu est le vôtre, et le projet ne peut pas le tester. Le [guide de déploiement](deploy.md) (en anglais), §13, donne
les zones, les flux, les vérifications à faire sur l'hôte réel, dont celle qui coupe la règle et constate que l'application
devient injoignable, et le passage d'une machine à deux, puis le retour.

### Option D : un serveur interne derrière votre propre mandataire inverse

L'option D n'est pas livrée et n'est pas testée. C'est votre propre intégration, et c'est vous qui
la testez. Le dépôt ne contient aucun fichier Compose pour elle, et `tests/test_docker.py` fige
l'agencement Funnel de `deploy/compose.yaml`.

Deux éléments livrés peuvent être réutilisés. L'image de l'application écoute sur `0.0.0.0:8501` dans son conteneur, et ce
qui l'atteint est décidé par le réseau qu'elle rejoint. La définition du service `xerscope` de
`deploy/compose.yaml` porte le verrouillage, les limites de téléversement, les limites de mémoire et de processus et le
réseau `internal` ; `lexicon-init` a des limites de mémoire et de processus et aucun réseau (`network_mode: none`).

Le service `xerscope` définit aussi `XERSCOPE_SIGN_IN: required` : il ne montre alors aucune page si le mandataire ne
transmet pas le jeton d'identité d'une connexion OpenID Connect que l'application peut vérifier (`XERSCOPE_ISSUER`,
`XERSCOPE_OIDC_CLIENT_ID`, les clés publiques d'`issuer-keys`, le fichier des lecteurs). Gardez pour cela oauth2-proxy et
son fournisseur, ou retirez ces lignes et laissez la connexion à votre seul mandataire : l'application n'a alors aucune
authentification propre. Les deux Caddyfile et les services Tailscale sont écrits pour Funnel : une autre entrée demande
sa propre configuration.

Quel que soit le mandataire inverse placé devant, l'application attend cinq choses de lui :

- WebSocket : la mise à niveau sur `/_stcore/stream` passe.
- En-tête `Host` : il parvient à l'application inchangé. Streamlit accepte le WebSocket quand l'hôte de l'en-tête
  `Origin` est égal au `Host` de la requête. Sinon il n'accepte que localhost, l'adresse du serveur, ses propres adresses
  IP ou `server.corsAllowedOrigins`, que rien ne définit. Quand `STREAMLIT_SERVER_ALLOWED_HOSTS` est définie, il refuse
  d'abord tout `Host` absent de cette liste : devant l'option A ou B, ajoutez-y le nom que saisissent vos lecteurs.
- Préfixe : l'application sert `/`. `STREAMLIT_SERVER_BASE_URL_PATH` n'est pas défini et un test l'interdit : un
  mandataire qui publie l'application sous un préfixe retire le préfixe et garde la barre oblique finale.
- TLS : dans l'option C, l'application sert elle-même TLS (`STREAMLIT_SERVER_SSL_CERT_FILE`) ; sans cela, Streamlit ne
  marque pas son cookie XSRF `Secure`, et c'est au mandataire de le faire.
- Authentification : sur une instance qui n'en a pas, `/_stcore/metrics` et `/_stcore/agent/openapi.json` répondent 200 à
  quiconque atteint le port.

## Matrice de flux

Tous les flux de chaque option sont listés ici, à l'exécution et lors de l'installation ou de la
mise à jour. Les ports sont des ports TCP. Un flux qu'aucun tableau ne liste n'est pas nécessaire
aux fichiers livrés. Deux types de flux sont implicites et ne sont pas listés : la résolution de
noms qui précède chaque destination nommée, et les hôtes vers lesquels un registre ou un index de
paquets redirige un téléchargement.

### Flux de l'option A

Le tableau 10 liste les flux d'une exécution sur un poste de travail.

**Tableau 10.** Flux de l'option A

| Quand | Source | Destination | Port, protocole | Ouvert par | Objet |
|---|---|---|---|---|---|
| Exécution | Navigateur sur le poste de travail | `127.0.0.1` | 8501 (`--port`), HTTP et WebSocket | Le planificateur | Pages, téléversements, téléchargements |
| Exécution | Application | `checkip.amazonaws.com` | 80 HTTP, puis 443 HTTPS | Streamlit | Uniquement lors d'une négociation WebSocket depuis une origine étrangère, au plus une fois par démarrage de l'application. Aucune donnée de planning |
| Installation, mise à jour | Poste de travail | Le dépôt des sources sur `github.com` | 443, HTTPS (git) | Administrateur | Arborescence des sources. Le fonctionnement d'un clonage anonyme n'est pas établi |
| Installation, mise à jour | Poste de travail | `pypi.org`, `files.pythonhosted.org` | 443, HTTPS | `uv sync --locked` | Les paquets verrouillés, vérifiés par rapport aux empreintes sha256 de `uv.lock` |
| Installation | Poste de travail | La source de téléchargement de uv pour un Python géré | Non établi | uv | Uniquement lorsqu'aucun Python adéquat n'est présent : comportement de uv |

### Flux de l'option B

Le tableau 11 liste les flux de l'image locale.

**Tableau 11.** Flux de l'option B

| Quand | Source | Destination | Port, protocole | Ouvert par | Objet |
|---|---|---|---|---|---|
| Exécution | Navigateur sur l'hôte | `127.0.0.1` de l'hôte, puis le conteneur | 8501, HTTP et WebSocket | Le planificateur | Pages, téléversements, téléchargements |
| Exécution | Contrôle de santé dans le conteneur | `127.0.0.1` du conteneur | 8501, HTTP | Docker, toutes les 30 s | `GET /_stcore/health` |
| Exécution, à chaque démarrage | Conteneur de l'application | `checkip.amazonaws.com` | 80 HTTP, puis 443 HTTPS | Streamlit | Streamlit recherche l'adresse publique pour afficher sa ligne `External URL`. Aucune donnée de planning. Un échec ne change rien |
| Construction | Hôte Docker | `ghcr.io`, `gcr.io` | 443, HTTPS | `docker compose up -d --build` | Les deux images de base |
| Construction | Conteneur de construction | L'archive Debian, sur les miroirs que configure l'image de base uv | Non établi | `apt-get download` | Les paquets de `OS_FIXES` |
| Construction | Conteneur de construction | La source de téléchargement de uv pour le CPython géré | Non établi | `uv python install` | CPython 3.14 |
| Construction | Conteneur de construction | `pypi.org`, `files.pythonhosted.org` | 443, HTTPS | `uv sync --locked` | Les paquets verrouillés |
| Construction | Hôte Docker | Docker Hub | 443, HTTPS | BuildKit | L'image frontale (frontend) désignée, par empreinte, à la ligne `# syntax` du Dockerfile |

### Flux de l'option C

Le tableau 12 liste les flux de la pile distante.

**Tableau 12.** Flux de l'option C

| Quand | Source | Destination | Port, protocole | Ouvert par | Objet |
|---|---|---|---|---|---|
| Exécution | Le navigateur d'un lecteur | Le point de terminaison public de Tailscale pour `xerscope.<tailnet>.ts.net` et `xerscope-auth.<tailnet>.ts.net` | 443, HTTPS (TLS 1.3) | Le lecteur | L'application et la connexion |
| Exécution | `tailscale`, `tailscale-auth` | Les services de Tailscale | Non établi par les fichiers | tailscaled, par `egress` | Plan de contrôle et relais |
| Exécution | Chaque tailscaled | Son Caddy, `127.0.0.1:8080` de l'espace de noms partagé | 8080, TCP (le TLS du lecteur, protocole PROXY) | tailscaled | Transmis depuis Funnel, sans être ouvert |
| Exécution | Les deux Caddy | Let's Encrypt : `acme-v02.api.letsencrypt.org`, `acme-staging-v02.api.letsencrypt.org` | 443, HTTPS | Caddy, par `egress` | Demandes et renouvellements de certificats ; l'hôte de test après une demande en échec |
| Exécution | `caddy` | `oauth2:4443` sur `internal` | 4443, HTTPS | Caddy | La session de chaque requête, les pages de connexion |
| Exécution | `oauth2-proxy` | `sessions:6379` sur `sessions` | 6379, TLS 1.3 | oauth2-proxy | Les sessions des lecteurs |
| Exécution | `caddy` | `app:8501` sur `internal` | 8501, HTTPS et WebSocket | Caddy | Les requêtes connectées |
| Exécution | `caddy-auth`, `oauth2-proxy`, `issuer-keys` | `idp:1411` sur `identity` | 1411, HTTPS | Chacun d'eux | Les pages de connexion, l'échange de code et la déconnexion, les clés publiques |
| Exécution | Contrôle de santé dans le conteneur de l'application | `localhost` du conteneur | 8501, HTTPS | Docker | `GET /_stcore/health` |
| Exécution, à chaque démarrage | Conteneur de l'application | `checkip.amazonaws.com` | 80, puis 443 | Streamlit | Tentée, et sans route : `internal` n'a pas de passerelle |
| Exécution, facultatif | L'hôte | Votre machine des journaux | 6514, RELP sur TLS | rsyslog | Chaque ligne de journal ([deploy.md](deploy.md) §12) |
| Exécution, une fois par jour, facultatif | L'hôte | `api.certspotter.com` | 443, HTTPS | La vérification des certificats | Les certificats enregistrés pour les deux noms publics |
| À la demande | `lexicon-init` | Aucune | Aucun | Aucun | `network_mode: none` |
| Installation, mise à jour | Hôte Docker | `ghcr.io`, ou Docker Hub pour sa copie | 443, HTTPS | `docker compose pull` | Les cinq images. Une connexion est nécessaire : les paquets sont privés |
| Installation, mise à jour | Hôte Docker | Docker Hub | 443, HTTPS | `docker compose pull` | L'image du magasin de sessions (Valkey), quel que soit le registre des cinq autres. Avec `XERSCOPE_SESSIONS_IMAGE` sur un miroir, le flux va vers ce miroir |
| Installation | Navigateur de l'administrateur | La console d'administration de Tailscale | 443, HTTPS | Administrateur | Politique du tailnet et deux clés d'authentification. Service tiers, non décrit par les fichiers |

Rien n'écoute sur l'hôte dans l'option C : le fichier n'a ni clé `ports:` ni réseau d'hôte.

Sur deux machines virtuelles, les flux du tableau 12 changent ainsi ([deploy.md](deploy.md) §13, en anglais) :

- Les appels à `app:8501`, `oauth2:4443` et, depuis `caddy-auth`, `idp:1411` vont du relais à la machine des services, qui
  publie ces trois ports sur sa propre adresse : TCP, HTTPS, depuis la seule adresse du relais.
- Les flux vers Tailscale, Let's Encrypt et `api.certspotter.com` partent du relais. La machine des services n'a besoin
  d'Internet que pour une mise à jour : une règle ouverte à la main, puis refermée.
- Les deux machines envoient leurs journaux et interrogent votre serveur de temps ; le relais interroge votre DNS, la machine
  des services pendant une mise à jour seulement.

### Flux de l'option D

L'option D n'a pas de matrice de flux livrée. Le côté de l'application est fixe : un flux entrant
vers le port 8501 (HTTP et WebSocket) depuis votre mandataire inverse, le contrôle de santé sur
l'interface de bouclage du conteneur, et la requête de démarrage vers `checkip.amazonaws.com`.

### Flux pouvant être bloqués et fonctionnement sans accès à Internet

À l'exécution, chaque flux sortant de l'application peut être bloqué, quelle que soit l'option. Une
requête vers `checkip.amazonaws.com` échoue sans conséquence : Streamlit ignore l'erreur. Dans
l'option C, la pile a besoin de deux sortes de flux sortants, tous deux par `egress` : ceux des
deux conteneurs Tailscale, que les fichiers ne listent pas, et le HTTPS sortant (443) de chaque Caddy vers
Let's Encrypt : `acme-v02.api.letsencrypt.org`, et `acme-staging-v02.api.letsencrypt.org`, que Caddy
essaie après une demande en échec. Sans ce flux, aucun certificat n'est délivré au premier démarrage,
et aucun n'est renouvelé ensuite.

L'application fonctionne sans accès à Internet une fois son image présente. La construction de
l'image nécessite Internet (tableau 11) : l'option B fonctionne donc hors ligne dès que
`xerscope:latest` existe sur l'hôte. L'option C telle que livrée ne fonctionne pas hors ligne : sa
seule entrée est Tailscale Funnel.

## Comptes, authentification, sessions et secrets

Cette section liste chaque compte, utilisateur système, secret et réglage des fichiers livrés.

### Comptes et utilisateurs système

Le tableau 13 liste les comptes. L'API d'administration de Caddy est désactivée (`admin off`) : l'administration, c'est
l'accès à l'hôte, c'est-à-dire au service Docker, aux fichiers du déploiement et au dossier des exports, et, dans l'option
C, le compte administrateur de Pocket ID. L'application n'a pas de rôle : chaque lecteur voit chaque export
([security.md](security.md), « Who may do what », en anglais).

**Tableau 13.** Comptes et utilisateurs système

| Compte | Où | Droits | Remarques |
|---|---|---|---|
| Lecteurs (option C) | Pocket ID, un compte chacun, inscrit par son `sub` dans `readers/emails.txt` | Toutes les pages de l'application | Une clé d'accès avec son code ou sa biométrie ; retirés un par un |
| Administrateur de Pocket ID (option C) | Pocket ID, le premier compte | Ajoute et retire les comptes, les clients et les clés d'API | Une clé d'accès ; derrière l'entrée secrète du nœud d'identité |
| Utilisateurs des conteneurs | `65532` pour l'application, les deux Caddy, oauth2-proxy, le magasin de sessions, Pocket ID et `issuer-keys` | L'application lit le dossier des exports ; `lexicon-init` écrit `generated/` | L'uid de l'application peut être changé (`XERSCOPE_UID`) |
| Utilisateur des conteneurs Tailscale | Pas de clé `user:` | L'utilisateur par défaut de l'image (root), sans capability | |
| Compte de l'hôte qui exécute Docker | Votre hôte | Ceux de Docker | À la charge de l'exploitant |
| Administrateur du tailnet | Console d'administration de Tailscale | Politique, clés, nœuds | Compte tiers, option C seulement |
| Compte du fournisseur | Aucun | Aucun | Le fournisseur n'a besoin d'aucun accès à distance et les fichiers livrés n'en ouvrent aucun |

### Authentification et sessions

Les options A et B n'ont pas d'authentification. Dans l'option C, un lecteur se connecte avec une clé d'accès : Pocket ID
exige le code ou la biométrie de l'appareil (deux facteurs), l'adresse électronique n'est jamais un facteur, les
inscriptions sont fermées. oauth2-proxy conduit la connexion OpenID Connect (flux par code, PKCE S256, nonce) et garde la
session dans un cookie `__Host-` ; Caddy l'interroge à chaque requête ; l'application vérifie elle-même la signature du
jeton d'identité et lit le fichier des lecteurs à chaque clic et à chaque requête HTTP.

- Une session dure 8 heures au plus, et se termine après 30 minutes sans action.
- **Sign out** (Se déconnecter) la termine, dans tous les onglets : l'application refuse dès lors une copie du cookie.
- Un lecteur voit ses connexions sur **My sessions** et, dans les 5 minutes qui suivent une connexion, en termine
  une ou toutes les autres. Retirer la ligne d'un lecteur
  le bloque aussitôt, pages ouvertes comprises.
- La session propre de Pocket ID se termine quand il renvoie le lecteur vers l'application.

Ce que cela ne ferme pas : une copie du cookie d'une session que personne ne déconnecte reste valable jusqu'à 30 minutes
d'inactivité ou 8 heures d'âge ; après une déconnexion tapée dans la barre d'adresse, seule une page que la copie avait
déjà ouverte continue, dans les mêmes limites ; une copie du cookie de Pocket ID vit ses 15 minutes
([ADR-0031](adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md)). Chaque Caddy laisse une
adresse faire 300 requêtes par minute (`ipv6_prefix 64`), avant tout travail de connexion, et Pocket ID 10 clés d'accès
refusées de suite, puis 1 toutes les 5 secondes. Aucun compte n'est jamais bloqué. Le tableau 14 liste les protections
côté navigateur et l'endroit où chacune est définie.

**Tableau 14.** Protections côté navigateur

| Protection | Valeur | Définie par |
|---|---|---|
| Protection XSRF | `enableXsrfProtection = true`, `enableCORS = true` | Réglages Streamlit du paquet, toutes les options |
| Cookie de session | `__Host-xerscope` : `Secure`, `HttpOnly`, `SameSite=Lax`. C'est le ticket d'une session que le serveur détient : la déconnexion met fin à toute copie | oauth2-proxy et son magasin de sessions, option C |
| Cookie XSRF `_streamlit_xsrf` | `Path=/`, `SameSite=Lax`, pas de `HttpOnly` (le script de la page le lit), `Secure` | Streamlit ; `deploy/Caddyfile`, option C |
| Contenu et encadrement | Une `Content-Security-Policy` qui ne laisse le navigateur charger que depuis le site, `frame-ancestors 'self'` | `deploy/Caddyfile` |
| Inter-sites | Une déconnexion lancée par un autre site et un WebSocket d'une autre origine reçoivent 403 | `deploy/Caddyfile` |
| HSTS | `Strict-Transport-Security "max-age=31536000; includeSubDomains"` | `deploy/Caddyfile`, `deploy/Caddyfile.auth` |
| Autres en-têtes | `Referrer-Policy no-referrer`, `X-Content-Type-Options nosniff`, `Permissions-Policy`, pas de `Server` | Les deux Caddyfile |
| Mise en cache | `Cache-Control no-store` sur `/`, `/index.html` et `/media/*` | `deploy/Caddyfile` |
| Export des tables | `disableDataExport = true`, `toolbarMode = "viewer"` | Réglages Streamlit du paquet |
| Détails des erreurs | `STREAMLIT_CLIENT_SHOW_ERROR_DETAILS: none` | `deploy/compose.yaml` |

Les en-têtes des Caddyfile n'existent pas dans les options A et B, où l'application répond directement et se nomme dans un
en-tête `server: uvicorn`.

### Secrets

Aucun authentifiant par défaut n'est livré. [`deploy/.env.example`](../deploy/.env.example) ne contient que des espaces
réservés, et Compose s'arrête lorsqu'une valeur obligatoire manque. Le tableau 15 liste les secrets ;
[security.md](security.md) donne pour chacun son renouvellement et quoi faire en cas de fuite.

**Tableau 15.** Secrets

| Secret | Où il se trouve | Remarques |
|---|---|---|
| `TS_AUTHKEY`, `TS_AUTHKEY_AUTH` | `deploy/.env` ; environnement des deux conteneurs Tailscale | À usage unique, lues au premier démarrage seulement ; supprimez-les ensuite |
| `cookie_secret` | `deploy/secrets/`, mode 600 | Signe le cookie de session d'oauth2-proxy |
| `sessions_client`, `sessions_acl` | `deploy/secrets/`, mode 600 | Le mot de passe du magasin de sessions (`sh sessions.sh`), et son empreinte avec les droits du compte |
| `idp_encryption_key` | `deploy/secrets/` | Les clés privées de Pocket ID au repos |
| `oidc_client_secret` | `deploy/secrets/` | D'oauth2-proxy vers Pocket ID |
| `pki/*.key` | `deploy/pki/` | TLS entre les conteneurs, 397 jours |
| Clés des certificats et comptes ACME des deux noms publics | `deploy/caddy-data/` | Créés par Caddy |
| Identités des nœuds | Volumes `tailscale-state`, `tailscale-auth-state` | Qui en détient une prend le nom |
| `XERSCOPE_PATH`, `XERSCOPE_AUTH_PATH` | `deploy/.env` ; environnement des deux Caddy | Préfixes d'URL secrets contre les analyseurs, non des facteurs |
| Clé d'anonymisation | Mémoire de session | Une par session |

`.gitignore` tient ces fichiers hors de git. Leur protection, ce sont les permissions du dossier. Le contexte de
construction de l'image de l'application se limite à `pyproject.toml`, `uv.lock`, `README.md` et `src/` : l'image ne
contient donc ni export ni secret.

### Réglages lus par l'application

Le tableau 16 liste les variables d'environnement que lit le code de l'application.

**Tableau 16.** Variables d'environnement lues par l'application

| Variable | Valeur par défaut | Effet |
|---|---|---|
| `XERSCOPE_DATA` | Non définie ; `/data` dans l'image | Dossier des fichiers `.xer`. Définie par `xerscope app --data` |
| `XERSCOPE_BASELINE` | Non définie | Un fichier de Baseline séparé. Définie par `--baseline`. Une ligne commentée dans les deux fichiers Compose |
| `XERSCOPE_STANDARDS` | Non définie ; `/data` dans l'option C | Dossier de vos propres standards (`*.toml`), lu à chaque affichage de page. Définie par `--standards` |
| `XERSCOPE_FOLDER_ROOT` | Non définie | Racine sous laquelle un dossier saisi est lu ; sinon `XERSCOPE_DATA`, sinon le répertoire personnel |
| `XERSCOPE_DATA_LOCKED` | Non définie ; `"false"` dans l'option B, `"true"` dans l'option C ; `xerscope app` la met à `true` si elle n'est pas définie et que `--host` n'est pas cet ordinateur | Avec toute valeur autre que vide, `0`, `false`, `no` ou `off` (quelle que soit la casse, sans les espaces) : pas de champ de dossier, pas de téléversement de `.xer` ni de Baseline, pas de page Debug |
| `XERSCOPE_SIGN_IN` | Non définie ; `required` dans l'option C | `required` : aucune page sans un lecteur nommé par le proxy de connexion. Toute autre valeur, ou un lecteur nommé alors qu'elle n'est pas définie : aucune page |
| `XERSCOPE_READERS` | Non définie ; `/readers/emails.txt` dans l'option C | Le fichier des lecteurs, un `sub` (l'identifiant du compte chez le fournisseur d'identité) par ligne, vérifié à chaque interaction et à chaque requête HTTP quand la connexion est exigée ([deploy.md](deploy.md) §3) |
| `XERSCOPE_ISSUER`, `XERSCOPE_OIDC_CLIENT_ID` | Non définies ; dans l'option C, `https://<XERSCOPE_AUTH_HOST>` et la valeur de `deploy/.env` | De qui l'application accepte les jetons d'identité, et pour quel client. Sans les deux, tout jeton est refusé |
| `XERSCOPE_ISSUER_KEYS` | Non définie ; `/issuer/jwks.json` dans l'option C | Fichier des clés publiques avec lesquelles le jeton d'identité est vérifié |
| `XERSCOPE_PATH` | Non définie ; la valeur de `deploy/.env` dans l'option C | Le préfixe secret de l'URL, à partir duquel l'application construit son lien **Sign out**. Avec la connexion, donnez un préfixe non vide : sans lui, le lien est faux |
| `XERSCOPE_STARTED` | Définie par `xerscope app` | Heure de démarrage de l'application. Une connexion plus ancienne est refusée |
| `XERSCOPE_DEBUG_PAGE` | Non définie | Avec `1`, `true` ou `yes` : la page Debug sur une instance verrouillée, « to whoever holds the URL » (pour quiconque détient l'URL). Son bloc sur l'environnement d'exécution reste masqué |
| `XERSCOPE_LOAD_WORKERS` | `2` ; `1` dans l'option C | Nombre de processus de lecture, jamais plus d'un par cœur |
| `XERSCOPE_LEXICON` | Non définie ; `/lexicon` dans l'option C | Dossier du lexique du champ **Ask the schedule**. Non définie : aucun dossier de lexique n'est lu |
| `XERSCOPE_SYNC_LOAD`, `XERSCOPE_STRICT_READINGS` | Non définies | Utilisées par les tests uniquement |

La commande `xerscope app` accepte aussi `--host` (par défaut `localhost` ; son aide indique que
`0.0.0.0` « exposes your schedules to the network », c'est-à-dire expose vos plannings au réseau) et
`--port` (par défaut 8501).

`STREAMLIT_SERVER_ALLOWED_HOSTS` liste les noms d'hôte sous lesquels Streamlit accepte le WebSocket d'une page, séparés
par des espaces, sans port. Elle empêche le DNS rebinding : une page web dont le nom est amené à désigner `127.0.0.1`
passerait sinon pour l'origine de l'application et pourrait lire les plannings. Avec `--host` à `localhost`, `127.0.0.1`
ou `::1`, `xerscope app` lui donne la valeur `localhost 127.0.0.1 ::1`, sauf si la variable est déjà définie. Votre
valeur remplace ces trois noms : gardez-y ceux qui servent encore. La variable l'emporte sur le fichier
`~/.streamlit/config.toml` : une liste `server.allowedHosts` écrite dans ce fichier ne compte plus, reportez ses noms
dans la variable. `compose.yaml` définit la même liste : si vous publiez le port de l'option B au-delà de l'interface de
bouclage, ajoutez les noms d'hôte ou l'adresse que saisissent vos lecteurs, sinon leurs pages ne se connectent jamais.
Avec toute autre valeur de `--host`, rien ne la définit et Streamlit accepte tous les noms, sauf si `config.toml`
contient une liste : donnez-lui ceux que saisissent vos lecteurs. Elle ne couvre pas les routes HTTP simples de
Streamlit, qui répondent sous n'importe quel nom.

Les réglages Streamlit du paquet ajoutent `maxUploadSize = 200` (Mo par fichier), que l'option C abaisse avec
`STREAMLIT_SERVER_MAX_UPLOAD_SIZE: "1"` et `STREAMLIT_SERVER_MAX_WIDGET_STATE_SIZE: "1"`. Une autre variable,
`XERSCOPE_MPXJ_CPM_JAR`, ne sert qu'à la commande `crosscheck`, qui ne peut pas s'exécuter dans l'image.

### Réglages de l'option C

Le tableau 17 liste les variables que `deploy/compose.yaml` lit dans `deploy/.env`.

**Tableau 17.** Variables que `deploy/compose.yaml` lit dans `deploy/.env`

| Variable | Valeur par défaut | Effet |
|---|---|---|
| `TS_AUTHKEY`, `TS_AUTHKEY_AUTH`, `XERSCOPE_PATH`, `XERSCOPE_AUTH_PATH` | Voir tableau 15 | Secrets |
| `XERSCOPE_HOST`, `XERSCOPE_AUTH_HOST` | Aucune : obligatoires | Les deux noms publics. Les clés d'accès sont liées au second : ne le renommez jamais |
| `XERSCOPE_OIDC_CLIENT_ID` | Aucune : obligatoire | Le client créé dans Pocket ID |
| `XERSCOPE_EXPORTS` | `../exports` | Dossier de l'hôte monté en lecture seule sur `/data` |
| `XERSCOPE_UID`, `XERSCOPE_GID` | `65532` | Compte des conteneurs `xerscope` et `lexicon-init` |
| `XERSCOPE_IMAGE`, `XERSCOPE_CADDY_IMAGE`, `XERSCOPE_TAILSCALE_IMAGE`, `XERSCOPE_OAUTH2_PROXY_IMAGE`, `XERSCOPE_POCKET_ID_IMAGE` | `ghcr.io/xerscope/...:latest` | Les cinq images |
| `XERSCOPE_SESSIONS_IMAGE` | `docker.io/valkey/valkey`, par condensé | Le magasin de sessions : à définir pour un miroir de la même image |
| `XERSCOPE_MEM_LIMIT` | `2g` | Limite de mémoire de `xerscope` et de `lexicon-init` |
| `XERSCOPE_LOAD_WORKERS` | `1` | Voir tableau 16 |
| `XERSCOPE_LEXICON_DIR` | `./lexicon` | Dossier de l'hôte monté sur `/lexicon`. Les montages sont inconditionnels |
| `XERSCOPE_IDP_DATA` | `./pocket-id-data` | Comptes et clés d'accès de Pocket ID |
| `XERSCOPE_DEBUG_PAGE` | Vide | Voir tableau 16 |
| `COMPOSE_FILE`, `XERSCOPE_SERVICES_ADDRESS`, `XERSCOPE_RELAY_ADDRESS` | Non définies : une seule machine | Sur deux machines : le fichier de cette machine, et les deux adresses ([deploy.md](deploy.md) §13) |

Un fichier de référence désigné par `XERSCOPE_BASELINE` (une ligne commentée de `deploy/compose.yaml`), les noms des nœuds
et la limite de débit (`events` dans les Caddyfile) ne sont pas accessibles depuis `.env`.

## Durcissement des conteneurs au regard d'ANSSI-FT-082

Cette section compare les deux fichiers Compose aux « Recommandations de sécurité relatives aux
déploiements de conteneur Docker » (ANSSI-FT-082, Version 1.0, 23/09/2020), recommandation par
recommandation. Le document indique que « ces recommandations n'ont pas de caractère normatif ». Il
a été rédigé pour Docker « 18.09.3 » et ne mentionne pas Docker Compose : les clés Compose nommées
ici sont les équivalents des options de `docker run` qu'il imprime.

### Recommandation par recommandation

Le tableau 18 donne la position de chaque fichier. Les titres sont ceux du document.

**Tableau 18.** Position des deux fichiers Compose au regard d'ANSSI-FT-082

| Recommandation | `compose.yaml` (option B) | `deploy/compose.yaml` (option C) |
|---|---|---|
| R1 « Isoler les systèmes sensibles de fichiers de l'hôte » | Appliquée : pas de clé `privileged:`. Le seul montage est `./exports:/data:ro` | Appliquée : pas de clé `privileged:`. Aucun montage de `/`, `/dev`, `/proc`, `/sys` ni du socket Docker (tableau 8) |
| R2 « Restreindre l'accès aux périphériques de l'hôte » | Sans objet : pas de clé `devices:` | Sans objet : pas de clé `devices:`. `TS_USERSPACE: "true"` ne nécessite aucun périphérique TUN |
| R3 « Interdire la connexion du conteneur au réseau bridge docker0 » | À la charge de l'exploitant (service Docker). Le service rejoint le réseau de projet que Compose crée | À la charge de l'exploitant. Chaque service nomme ses réseaux, `network_mode: service:...` ou `network_mode: none` |
| R4 « Isoler l'interface réseau de l'hôte » | Appliquée : pas de `network_mode: host` | Appliquée : pas de réseau d'hôte (figé par `tests/test_docker.py`) |
| R5 « Créer un réseau dédié pour chaque connexion » | Appliquée par le comportement par défaut de Compose : pas de clé `networks:`, un seul réseau de projet dessert donc l'unique service et son unique port publié | Partiellement appliquée : `egress`, `internal`, `identity` et `sessions` sont dédiés, mais chaque Caddy partage l'espace de noms réseau de son nœud Tailscale |
| R6 « Dédier des namespaces PID, IPC et UTS pour chaque conteneur » | Appliquée : pas de clé `pid:`, `ipc:` ni `uts:` | Appliquée : pas de clé `pid:`, `ipc:` ni `uts:` |
| R7 « Dédier un namespace USER ID pour chaque conteneur » | À la charge de l'exploitant (service Docker) | À la charge de l'exploitant. L'uid qui lit le dossier des exports change en cas de remappage |
| R7+ « Restreindre la création des Namespace USER ID à l'utilisateur root » | À la charge de l'exploitant (réglage du noyau) | À la charge de l'exploitant |
| R7- « Restreindre le partage du Namespace USER ID de l'hôte » | Sans objet : pas de clé `userns_mode:` | Sans objet : pas de clé `userns_mode:` |
| R8 « Interdire l'utilisation des capabilities » | Appliquée : `cap_drop: [ALL]` | Appliquée : `cap_drop: [ALL]` sur chaque service, rien n'est rajouté |
| R8- « Limiter l'utilisation des capabilities » | Sans objet | Sans objet |
| R9 « Dédier les Control groups pour chaque conteneur » | Appliquée : pas de clé `cgroup_parent:` | Appliquée : pas de clé `cgroup_parent:` |
| R10 « Limiter l'utilisation de la mémoire de l'hôte pour chaque conteneur » | Appliquée : `mem_limit: ${XERSCOPE_MEM_LIMIT:-2g}`, `memswap_limit` égal (pas de swap) | Appliquée : `mem_limit` sur chaque service, `memswap_limit` égal (pas de swap) |
| R11 « Limiter l'utilisation du CPU de l'hôte pour chaque conteneur » | Partiellement appliquée : `cpu_shares: 512`, un poids qui agit quand l'hôte manque de CPU. Pas de quota : Docker refuse de démarrer un conteneur qui en a un sur un noyau sans contrôle de bande passante CFS | Partiellement appliquée : `cpu_shares` sur chaque service, celui de l'application (512) sous ceux de la connexion (1024). Pas de quota, pour la même raison |
| R12 « Restreindre en lecture le système de fichiers racine de chaque conteneur » | Appliquée : `read_only: true` | Appliquée : `read_only: true` sur chaque service |
| R12- « Limiter l'écriture de l'espace de stockage de chaque conteneur » | Sans objet : R12 est appliquée | Sans objet |
| R12- - « Limiter l'écriture de l'espace de stockage de l'ensemble des conteneurs » | Sans objet | Sans objet |
| R13 « Créer un système de stockage pour les données non persistantes » | Appliquée : tmpfs sur `/tmp` (`mode=1777,size=256m`) et `/home/nonroot` (`mode=700,size=16m`), appartenant à 65532 | Appliquée : chaque tmpfs a une taille et un mode |
| R14 « Créer un système de stockage pour les données persistantes ou partagées » | Appliquée pour la partie en lecture seule : `./exports:/data:ro`. Aucun montage en écriture | Partiellement appliquée : les montages en lecture seule portent `:ro`. Ceux en écriture (les trois volumes, `caddy-data/`, `pocket-id-data/`, `generated/`) n'ont pas de limite de taille |
| R15 « Restreindre l'accès aux répertoires et aux fichiers sensibles » | Appliquée par la liste des montages. Permissions des fichiers : à la charge de l'exploitant | Appliquée par la liste des montages et par chaque compte. Permissions de `deploy/.env`, de `secrets/`, des exports et du dossier du lexique : à la charge de l'exploitant |
| R16 « Exporter les journaux avec Docker » | À la charge de l'exploitant (service Docker). Pas de clé `logging:` | À la charge de l'exploitant. Pas de clé `logging:` : le pilote de journalisation est celui du service Docker, réglé sur journald quand une machine des journaux est mise en place ([deploy.md](deploy.md) §12) |
| R16- « Exporter les journaux depuis l'intérieur du conteneur » | Non appliquée : pas d'exportateur dans l'image | Non appliquée : aucun exportateur dans les conteneurs |

Les deux fichiers Compose définissent aussi `security_opt: ["no-new-privileges:true"]` sur chaque
service, et l'image de l'application s'exécute sous un utilisateur non root. ANSSI-FT-082 ne
mentionne ni ces deux points, ni les limites de processus, ni les contrôles de santé, et il laisse
les images hors de son périmètre. Le tableau ne les évalue donc pas.

Le durcissement de `compose.yaml` et de `deploy/compose.yaml` s'applique aux conteneurs démarrés par
Compose. Un simple `docker run` de l'image n'en bénéficie pas.

### Limites de ressources et stockage par service

Le tableau 19 liste les limites que porte chaque service.

**Tableau 19.** Limites de ressources et stockage par service

| Service | Mémoire | Processus | CPU | tmpfs | Redémarrage | Contrôle de santé |
|---|---|---|---|---|---|---|
| `xerscope` (option B) | `${XERSCOPE_MEM_LIMIT:-2g}` | `pids_limit: 256` | `cpu_shares: 512` | `/tmp` (`size=256m`), `/home/nonroot` (`size=16m`) | `unless-stopped` | Celui de l'image |
| `xerscope` (option C) | `${XERSCOPE_MEM_LIMIT:-2g}` | `pids_limit: 256` | `cpu_shares: 512` | Les mêmes | `unless-stopped` | Le sien, en TLS |
| `tailscale`, `tailscale-auth` | `256m` | `128` | `1024` | `/tmp`, `/var/run/tailscale` | `unless-stopped` | Aucun |
| `caddy`, `caddy-auth` | `256m` | `128` | `1024` | `/tmp`, `/config`, `size=16m` chacun | `unless-stopped` | Aucun |
| `oauth2-proxy` | `128m` | `64` | `1024` | Aucun | `unless-stopped` | Aucun |
| `sessions` | `128m` | `32` | `1024` | `/data` (`size=1m`) | `unless-stopped` | Aucun |
| `pocket-id` | `256m` | `128` | `1024` | `/tmp` (`size=16m`) | `unless-stopped` | Aucun |
| `issuer-keys` | `128m` | `32` | `256` | Aucun | `on-failure:5` ; s'exécute une fois à chaque démarrage de la pile, pas au redémarrage de l'hôte | Désactivé |
| `lexicon-init` | `${XERSCOPE_MEM_LIMIT:-2g}` | `64` | `256` | Aucun | `"no"` | Désactivé |

Le contrôle de santé de l'image est
`HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3`, une requête vers
`http://127.0.0.1:8501/_stcore/health` effectuée avec le Python de l'image. `depends_on`
attend qu'un service soit démarré, non qu'il soit en bonne santé.

L'en-tête de `deploy/compose.yaml` indique que, sur un noyau dépourvu des cgroups de mémoire et de
processus, Docker abandonne la limite avec un avertissement et que la pile démarre quand même. Ses
commentaires donnent un seul chiffre de dimensionnement, environ 1 Go de mémoire pour un export de
40 Mo une fois analysé. Les tests du projet ne mesurent pas ce chiffre. Le nombre de sessions
simultanées qui tiennent sous la limite n'est pas établi. Chaque session détient ses propres
fichiers analysés. L'application est un seul conteneur, sans réplica : un redémarrage vide la
mémoire des sessions, et les planificateurs relisent leurs fichiers.

### Ce qui relève de l'hôte et du service Docker

ANSSI-FT-082 laisse deux sujets hors de son périmètre : « le Docker daemon et la gestion des images
Docker sont hors périmètre de l'étude. » Il nomme aussi des risques résiduels qu'aucun fichier
Compose ne supprime. Le premier tient aux droits du démon lui-même : « les processus Docker
Community Edition (CE) s'exécutent avec les droits de l'utilisateur root (UID=0). » Le second tient
à l'hôte : « Un durcissement du système et des services Docker conformément au guide «
Recommandations de configuration d'un système GNU/Linux » [1] publié par l'ANSSI doit être
réalisé ». Le guide cité, ANSSI-BP-028, définit quatre niveaux (minimal, intermédiaire, renforcé,
élevé), et le choix du niveau vous revient.

Les réglages suivants relèvent de l'hôte : le réseau bridge par défaut (R3), le remappage de
l'espace de noms utilisateur (R7, R7+), le pilote de journalisation (R16) et les modules de
sécurité. Aucun des deux fichiers Compose ne définit d'option seccomp, AppArmor ou SELinux : les
valeurs par défaut du service Docker s'appliquent donc. Les fichiers n'indiquent aucune version
minimale de Docker ou de Compose. Le `Dockerfile` nécessite BuildKit.

## Origine et intégrité des images et des dépendances

Cette section indique d'où vient chaque artefact et ce qui peut être vérifié. ANSSI-FT-082 ne couvre
pas les images. La règle la plus proche parmi les documents cités est générale : « Seuls les dépôts
internes à l'organisation ou officiels (de la distribution ou de d'un éditeur) doivent être
utilisés. » (ANSSI-BP-028, R59).

### Registres et étiquettes

Le workflow [`image.yml`](../.github/workflows/image.yml) publie cinq images sous `ghcr.io/xerscope/` : `xerscope`,
`xerscope-caddy`, `xerscope-tailscale`, `xerscope-oauth2-proxy` et `xerscope-pocket-id`. Il ne s'exécute que comme dernière
tâche (`publish`) du workflow `tests`, lors d'une poussée sur `main` ou de la poussée d'une
étiquette git `v*`. Il ne s'exécute que lorsque huit tâches ont réussi : `lint`, `oracle-report`,
`test`, `fitness`, `audit`, `crosscheck`, `container` et `deploy`. La tâche nomme l'environnement GitHub `publish` : un relecteur obligatoire défini sur
celui-ci, réglage que les fichiers ne montrent pas, fait attendre une approbation à chaque publication. Le tableau 20
liste les règles d'étiquetage.

**Tableau 20.** Règles d'étiquetage des images publiées

| Étiquette | Règle | Remarques |
|---|---|---|
| `latest` | `type=raw,value=latest,enable={{is_default_branch}}` | Évolue avec `main`, et passe à une étiquette de version `vX.Y.Z` (`latest=auto` de l'action : aucun `flavor` n'est défini), pas à une préversion comme `vX.Y.Z-rc.1`. Une version coupée sur un commit plus ancien la ramène en arrière jusqu'à la poussée suivante sur `main` |
| `X.Y.Z` | `type=semver,pattern={{version}}` sur une étiquette git `vX.Y.Z` | Aucune étiquette de ce type n'existe : aucune version publiée n'existe. La tâche s'arrête sur une étiquette dont le commit n'est pas sur `main` |
| `sha-<short>` | `type=sha` | Chaque construction |

Un paquet sur ghcr.io est privé lors de sa première publication, et l'analyse quotidienne du dépôt
lui-même s'authentifie pour récupérer les images. Le fournisseur garde les cinq paquets privés : un hôte les récupère après
`docker login ghcr.io` avec un jeton qui n'a que `read:packages` ([deploy.md](deploy.md) §2, en anglais). Une copie n'est envoyée sur Docker Hub que si le secret
`DOCKERHUB_TOKEN` et la variable `DOCKERHUB_IMAGE_OWNER` du workflow sont définis.

Dans `deploy/compose.yaml`, les références des cinq images sont des variables (tableau 17) : une référence à un registre
interne ne demande donc aucune modification du fichier. `deploy/.env.example` documente la forme épinglée
`tag@sha256:<digest>`. Pour les étapes, consultez [Importer les images dans un registre
interne](#importer-les-images-dans-un-registre-interne) de ce guide.

### Provenance, SBOM et attestation

L'étape de construction définit `provenance: mode=max` et `sbom: true`. Une seconde étape,
`actions/attest-build-provenance`, atteste le condensé poussé avec
`subject-name: ghcr.io/xerscope/<image>` et `push-to-registry: true`. Les images ne portent pas de
signature cosign : aucun workflow n'a d'étape cosign. Ce que liste le SBOM n'est pas établi.

Les commandes de vérification sont consignées dans le workflow et dans le guide de déploiement
distant. Aucune tâche du projet ne les exécute. La première vérifie l'attestation. Les deux autres
affichent la provenance et le SBOM :

```bash
gh attestation verify oci://ghcr.io/xerscope/IMAGE_NAME@sha256:IMAGE_DIGEST --repo Xerscope/Xerscope --signer-workflow Xerscope/Xerscope/.github/workflows/image.yml
docker buildx imagetools inspect ghcr.io/xerscope/IMAGE_NAME@sha256:IMAGE_DIGEST --format '{{json .Provenance}}'
docker buildx imagetools inspect ghcr.io/xerscope/IMAGE_NAME@sha256:IMAGE_DIGEST --format '{{json .SBOM}}'
```

`IMAGE_NAME` est l'un des cinq noms, et `IMAGE_DIGEST` est le condensé de l'image, soit
64 caractères hexadécimaux. Le fait que l'attestation se vérifie sur une copie de Docker Hub n'est
pas établi.

### Sources auxquelles une construction fait appel

Le tableau 21 liste les sources amont d'une construction à partir des sources et la façon dont
chacune est épinglée.

**Tableau 21.** Sources amont d'une construction

| Source | Usage | Épinglage |
|---|---|---|
| `ghcr.io/astral-sh/uv`, `gcr.io/distroless/cc-debian13` | Étapes de construction et d'exécution de l'image de l'application | Étiquette et condensé |
| Archive Debian | `OS_FIXES`, vide à cette date | `package=version` |
| Le CPython géré par uv | L'interpréteur | La version mineure seulement |
| PyPI | Les dépendances Python | Versions exactes et empreintes sha256 dans `uv.lock` ; `uv sync --locked` |
| Images de base `caddy`, `tailscale`, `golang`, `oauth2-proxy`, `pocket-id`, `vite-plus` | Les quatre autres images | Étiquette et condensé |
| Modules Go et pages de Pocket ID | Les versions compilées, `caddy-ratelimit` | Une version ou un commit chacun, vérifié contre la base de sommes de Go ou le fichier de verrouillage de la version ; chaque construction échoue si le binaire n'enregistre pas les versions attendues |

Le niveau de correctif de CPython n'est pas épinglé : deux constructions du même commit peuvent donc
différer, et la reproductibilité des images n'est pas établie. L'image locale est construite par
`build: .` dans `compose.yaml`, qui n'offre aucun réglage pour utiliser à la place une image
publiée.

### Analyses et mises à jour en CI

Le tableau 22 liste les contrôles qui s'exécutent dans la chaîne d'intégration continue du
fournisseur. Ils ne couvrent pas votre déploiement.

**Tableau 22.** Contrôles dans la chaîne d'intégration continue du fournisseur

| Contrôle | Périmètre | Quand | Bloquant |
|---|---|---|---|
| Trivy (`.github/trivy/scan.sh`) | Image de l'application construite à partir du commit | Tâche `container` | Un constat HIGH ou CRITICAL qui dispose d'un correctif fait échouer la tâche et bloque la publication. Un constat sans correctif est seulement listé |
| Trivy | Les quatre autres images et celle du magasin de sessions | Tâche `deploy`, à chaque événement | Même règle ; aucun fichier d'exceptions |
| Trivy | Les cinq images `latest` publiées et celle, épinglée, du magasin de sessions | [`scanner.yml`](../.github/workflows/scanner.yml), chaque jour | Ne conditionne pas une publication |
| `pip-audit@2.10.1` (OSV et PyPI), `bandit@1.9.4 -r src -ll` | Dépendances verrouillées, sources | Tâche `audit`, à chaque exécution de `tests` | Bloque la publication |
| CodeQL, requêtes `security-and-quality` | Sources Python | Poussée et demande de fusion vers `main`, le lundi à 05:17 UTC | Workflow distinct |
| Dependabot | Python, Actions, Docker, Compose | Hebdomadaire (quotidien pour l'image Trivy), délai de carence de sept jours | Propose des mises à jour |

Chaque action des workflows est épinglée par SHA de commit. Les versions compilées depuis les sources et le commit de
`caddy-ratelimit` sont mis à jour à la main. Rien, dans l'une ou l'autre pile, ne se met à jour tout seul.

### Engagements du fournisseur

[`SECURITY.md`](../SECURITY.md) (en anglais) énonce quatre choses. Les versions prises en charge sont
« the `main` branch and the latest published image » (la branche principale et la dernière image
publiée). Une vulnérabilité se signale par le signalement privé de vulnérabilités de GitHub, sur le
dépôt. L'auteur du signalement peut « Expect an acknowledgement within a week. » (attendre un accusé
de réception sous une semaine). Un tableau donne le délai de correction pour chaque gravité. Le
fichier ne définit ni canal annonçant un correctif, ni date de fin de support. Ces deux engagements
ne sont pas fournis, et le dépôt ne contient
aucun document pouvant être annexé à un contrat en tant que plan d'assurance sécurité.

## Procédures

Chaque procédure nomme son option. Exécutez les commandes Docker depuis le dossier qui contient le
fichier Compose. Pour la signification d'une variable, consultez [Réglages lus par
l'application](#réglages-lus-par-lapplication) et [Réglages de l'option C](#réglages-de-loption-c)
de ce guide.

### Installer et démarrer l'option A

Pour exécuter l'application sur un poste de travail, vous avez besoin de uv et d'une copie de
l'arborescence des sources.

1. À la racine de l'arborescence des sources, installez les dépendances verrouillées :

   ```bash
   uv sync --locked
   ```

2. Démarrez l'application sur votre dossier des exports :

   ```bash
   uv run xerscope app --data EXPORTS_FOLDER
   ```

   Remplacez `EXPORTS_FOLDER` par le dossier qui contient les fichiers `.xer`. Le terminal affiche
   `You can now view your Streamlit app in your browser.` et `URL: http://localhost:8501`.
3. Ouvrez `http://localhost:8501` dans un navigateur sur le même poste de travail. La barre latérale
   affiche **Files · none read** (Fichiers · aucun lu) jusqu'à ce qu'un planificateur choisisse les
   fichiers.

### Installer et démarrer l'option B

Pour exécuter l'image locale, vous avez besoin de Docker avec Compose et BuildKit, ainsi que d'un
accès à Internet pour la construction.

1. À la racine de l'arborescence des sources, créez le dossier des exports :

   ```bash
   mkdir -p exports
   ```

2. Copiez vos fichiers `.xer` dans `exports/`. Les fichiers doivent être lisibles par l'uid 65532.
3. Construisez l'image et démarrez le conteneur :

   ```bash
   docker compose up -d --build
   ```

   Compose construit `xerscope:latest` et démarre le service `xerscope`.
4. Ouvrez `http://localhost:8501` dans un navigateur sur l'hôte.

### Installer et démarrer l'option C

Pour exécuter la pile distante, vous avez besoin de Docker avec Compose, d'`openssl`, d'un tailnet dont la politique
accorde Funnel à `tag:xerscope`, de deux clés d'authentification portant cette étiquette et d'un `docker login ghcr.io` qui peut lire les cinq images (elles sont privées) et d'un accès à celle du magasin de sessions sur Docker Hub.
Suivez le [guide de déploiement](deploy.md) (en anglais), dans cet ordre : §4 (les fichiers sur l'hôte), §5 (le dossier
des exports et le compte de l'application), §3 (l'autorité interne avec
`sh pki.sh <app-uid>`, les dossiers `caddy-data/`, les fichiers de `secrets/` avec `sh sessions.sh`, le fichier des lecteurs, le dossier
de Pocket ID, les deux clés), §6 (`.env` et le premier démarrage), puis de nouveau §3 pour
la clé d'accès de l'administrateur, le client d'oauth2-proxy et les lecteurs. Ensuite :

1. Vérifiez que les réglages sont complets :

   ```bash
   docker compose config --quiet
   ```

2. Lisez l'état de Funnel sur les deux nœuds :

   ```bash
   docker compose exec tailscale tailscale funnel status
   docker compose exec tailscale-auth tailscale funnel status
   ```

3. Ouvrez `https://xerscope.<tailnet>.ts.net/<XERSCOPE_PATH>/`, avec la barre oblique finale. Le navigateur demande votre
   clé d'accès.
4. Mettez en place la machine des journaux et la vérification quotidienne des certificats ([deploy.md](deploy.md) §12), si
   vous les gardez.

### Arrêter l'application ou modifier un réglage

Pour arrêter l'option B ou C, exécutez `docker compose down`. Dans l'option C, les volumes subsistent : les deux nœuds
conservent donc leur identité ; chaque lecteur se reconnecte. Pour arrêter l'option A, appuyez sur `Ctrl+C` dans le terminal : Streamlit affiche
`Stopping...` ; sous Windows, Python affiche ensuite une trace d'appels (traceback) qui se termine par `KeyboardInterrupt`.

Pour modifier un réglage de l'option C, modifiez `deploy/.env`, puis exécutez de nouveau `docker compose up -d` : Compose
recrée les services dont la configuration a changé. Après le changement d'un fichier monté, d'un secret ou d'un
certificat, exécutez `docker compose up -d --force-recreate`. Après un changement de `XERSCOPE_PATH`, corrigez aussi
l'URL de rappel dans Pocket ID.

### Vérifier l'état de santé

Pour vérifier l'option A ou B, interrogez la route de santé depuis l'hôte :

```bash
curl -fsS http://127.0.0.1:8501/_stcore/health
```

La commande affiche `ok`. Dans l'option C, aucun port n'est publié : exécutez `docker compose ps -a` et
lisez l'état de santé du service `xerscope`. Les autres services n'ont pas de
contrôle de santé ; `issuer-keys` affiche `exited (0)`, son état normal.

### Mettre à jour et revenir en arrière

Rien ne se met à jour tout seul. Pour mettre à jour l'option A, mettez à jour l'arborescence des
sources, exécutez `uv sync --locked` et redémarrez l'application. Pour mettre à jour l'option B,
mettez à jour l'arborescence des sources et exécutez de nouveau `docker compose up -d --build`. Pour
mettre à jour l'option C, suivez ces étapes dans le dossier `deploy`.

1. Copiez les cinq lignes d'image de `.env` en lieu sûr. C'est votre chemin de retour.
2. Dans `.env`, fixez les cinq lignes sur la construction à exécuter, épinglée par condensé, sous la forme
   `ghcr.io/xerscope/xerscope:IMAGE_TAG@sha256:IMAGE_DIGEST`.
3. Copiez sur les vôtres les fichiers de `deploy/` qui ont changé (les fichiers Compose, les deux Caddyfile,
   `tailscale-serve.json`, `issuer_keys.py`, `pki.sh`, `sessions.sh`, `logs/`), et ajoutez à `.env` toute variable que `.env.example` a
   gagnée. Lisez [`CHANGELOG.md`](../CHANGELOG.md) (en anglais) pour ce qu'une mise à jour demande sur l'hôte : une pile
   sans magasin de sessions demande aussi `sh sessions.sh` et `sh pki.sh <app-uid>` ([deploy.md](deploy.md) §7).
4. Récupérez les images, puis recréez les conteneurs. Un simple `docker compose up -d` garde un conteneur dont seul un
   fichier monté a changé :

   ```bash
   docker compose pull
   docker compose up -d --force-recreate
   ```

Pour revenir en arrière, restaurez les lignes et les fichiers des étapes 1 et 3 et exécutez
`docker compose up -d --force-recreate`. Un changement de version majeure de Pocket ID demande de restaurer sa base d'avant la mise à jour.

### Importer les images dans un registre interne

Si votre hôte ne doit pas récupérer d'images depuis des registres publics, copiez les images depuis
une machine qui le peut. Il s'agit de commandes Docker standard.

1. Sur la machine qui dispose de l'accès, copiez l'image de l'application vers votre registre :

   ```bash
   docker pull ghcr.io/xerscope/xerscope@sha256:IMAGE_DIGEST
   docker tag ghcr.io/xerscope/xerscope@sha256:IMAGE_DIGEST REGISTRY_HOST/xerscope/xerscope:IMAGE_TAG
   docker push REGISTRY_HOST/xerscope/xerscope:IMAGE_TAG
   ```

   Remplacez les éléments suivants :

   - `IMAGE_DIGEST` : le condensé de l'image que vous avez vérifiée
   - `REGISTRY_HOST` : le nom d'hôte de votre registre
   - `IMAGE_TAG` : l'étiquette que vous donnez à la copie

2. Répétez l'étape 1 pour `xerscope-caddy`, `xerscope-tailscale`, `xerscope-oauth2-proxy`, `xerscope-pocket-id` et
   l'image du magasin de sessions.
3. Dans `deploy/.env`, fixez les six variables d'image (tableau 17) sur les références de votre registre.

Si l'hôte n'atteint aucun registre, écrivez chaque image dans un fichier avec `docker save`,
transportez le fichier et chargez-le avec `docker load`.

### Sauvegarder et restaurer

L'application ne conserve aucun planning : pour les options A et B, sauvegardez votre dossier d'exports. Pour l'option C,
suivez ces étapes, vers un support qui protège les secrets (chiffré) :

1. Copiez `deploy/.env`, ainsi que `compose.yaml`, les deux Caddyfile et `tailscale-serve.json` si vous les avez modifiés.
2. En root, en gardant propriétaires et modes (`cp -a`), copiez `secrets/`, `readers/`, `pocket-id-data/` (arrêtez
   d'abord `pocket-id`) et `caddy-data/`. `pki/` se refait avec `pki.sh`. Sans `pocket-id-data/`, chaque lecteur s'inscrit
   de nouveau ; sans `secrets/idp_encryption_key`, il est illisible ; sans `caddy-data/`, une restauration demande de
   nouveaux certificats, et Let's Encrypt en donne 5 par nom par période de 7 jours.
3. Copiez le dossier du lexique, et sauvegardez le dossier des exports avec vos propres outils. La machine des journaux a
   sa propre sauvegarde.

Pour restaurer, remettez fichiers et dossiers en place et exécutez `sh pki.sh <app-uid>`. Si un volume Tailscale est
perdu, ce nœud démarre comme un autre : dans la console, retirez l'ancien nœud d'abord, et fixez la clé
d'authentification du nœud sur une clé neuve. Tant que l'ancien nœud existe, le nouveau est nommé avec `-1` et garde ce
nom ([deploy.md](deploy.md) §11, en anglais). Démarrez ensuite la pile.

### Supprimer l'application

Pour supprimer l'option C et ses données, suivez ces étapes dans le dossier `deploy`, celui de chaque machine s'il y en a deux.

1. Arrêtez la pile et supprimez ses volumes :

   ```bash
   docker compose down --volumes
   ```

   Docker supprime les conteneurs, les quatre réseaux et les volumes `tailscale-state`, `tailscale-auth-state` et
   `issuer-keys`.
2. Supprimez `.env`, `secrets/`, `pki/`, `readers/` et `pocket-id-data/`, qui contiennent les secrets et les données des
   lecteurs.
3. Supprimez le dossier du lexique. Ses fichiers contiennent des mots tirés des exports. Un hôte qui a exécuté une version
   antérieure à l'[ADR-0042](adr/0042-ask-proposes-filters-the-reader-picks.md) peut aussi y garder `suggested/`, avec les
   mots sur lesquels les visiteurs ont cliqué.
4. Supprimez les six images de l'hôte avec `docker image rm`.
5. Dans la console d'administration de Tailscale, retirez les deux nœuds et révoquez les clés.
6. Supprimez ou archivez le dossier des exports selon vos propres règles.
7. En root, supprimez `caddy-data/`, qui contient les clés privées des deux noms publics, et chaque sauvegarde.
8. Sur l'hôte, supprimez `/etc/cron.d/xerscope-certificates`, `/usr/local/sbin/xerscope-certificates` et
   `/etc/rsyslog.d/90-xerscope-send.conf` avec ses certificats.
9. Supprimez la machine des journaux. Si vous la gardez, supprimez-y `/etc/cron.d/xerscope-silence`,
   `/usr/local/sbin/xerscope-silence` et `/etc/rsyslog.d/90-xerscope-receive.conf`, sans quoi elle envoie chaque jour un
   message disant que la vérification des certificats ne donne plus de nouvelles ; puis supprimez `/var/log/xerscope`
   selon vos propres règles.

Pour supprimer l'option B, exécutez `docker compose down`, supprimez l'image `xerscope:latest` et traitez le dossier
`exports`. Pour supprimer l'option A, supprimez l'arborescence des sources avec son dossier `.venv`.

## Journalisation

Cette section indique ce que chaque composant écrit. La machine des journaux garde les
lignes 90 jours, comme Pocket ID son journal d'audit ; rien ne fixe de durée pour les journaux sur l'hôte.

### Ce que chaque composant écrit

Le tableau 23 liste les sorties de journal par composant. Chaque conteneur écrit sur sa sortie
standard, et le service Docker conserve les lignes avec son pilote par défaut.

**Tableau 23.** Sorties de journal par composant

| Composant | Lignes | Champs et filtres |
|---|---|---|
| Application (code propre à xerscope) | Dans l'option C : une connexion vue pour la première fois, un refus et sa raison, les sessions terminées | Le `sub` du lecteur et l'heure de connexion ; aucun jeton |
| Application (Streamlit) | Bannière de démarrage (`You can now view your Streamlit app in your browser.` et les lignes d'URL), avertissements, traces d'appels des erreurs non interceptées | Le fait qu'une trace d'appels cite un nom de fichier ou une valeur n'est pas établi. Dans l'option C, les traces d'appels vont dans le journal et non sur la page |
| Les deux Caddy, journal d'accès | Une ligne par requête | Le chemin, le statut et l'adresse IP du visiteur sont conservés ; préfixes, codes, jetons, identifiant de session, codes de connexion à usage unique et noms de téléchargement sont masqués ou supprimés |
| Les deux Caddy, journaliseur par défaut | Erreurs du mandataire, demandes et échecs de certificats | Les mêmes masques |
| Pocket ID | Son journal d'audit (90 jours) ; les avertissements | Chaque connexion et changement de clé d'accès : adresse électronique, adresse IP, navigateur |
| oauth2-proxy | Chaque connexion, acceptée ou refusée ; les erreurs. Son journal des requêtes est désactivé | `sub`, nom d'utilisateur, adresse |
| Vérification des certificats (facultative) | Une ligne par jour | `ok`, `problem` ou `could not look` |
| tailscaled | Ses propres lignes | `TS_NO_LOGS_NO_SUPPORT: "true"` est défini pour qu'aucun journal de diagnostic ne soit envoyé à Tailscale. Contenu non établi |
| `lexicon-init` | Des décomptes, des noms de colonnes sources et le chemin du dossier dans un message d'erreur | Aucun nom d'export et aucun mot. `generated/report.txt` nomme les fichiers qu'il a ignorés |

La tâche de CI `deploy` échoue lorsqu'un préfixe secret, un code ou un état atteint le journal d'un conteneur.

### Ce qui n'est ni journalisé ni configuré

Aucun composant n'enregistre quels fichiers ou quelles pages un lecteur a ouverts, ni ce qu'il a téléchargé. Les options
A et B n'ont aucun journal d'accès.

Ni le `Dockerfile` ni les fichiers Compose ne définissent `TZ` ou des paramètres régionaux. La source de temps n'est pas
fournie : aucun fichier livré ne configure une horloge ni sa synchronisation, ce qui est à la charge de l'exploitant. La
procédure de [deploy.md](deploy.md) §12 envoie chaque ligne de l'hôte à une seconde machine, en TLS, que l'hôte ne peut ni
y lire ni y modifier, et envoie un courriel sur des connexions refusées répétées et sur un problème de certificat. Sans
elle, l'export et la conservation sont à la charge de l'exploitant.

## Écarts connus et risques résiduels

Les sections précédentes énoncent chaque limite là où elle s'applique. Le tableau 24 les rassemble,
car un dossier d'homologation a besoin des risques résiduels en un seul endroit. La dernière colonne
est un élément d'entrée pour votre plan d'action, non un engagement du fournisseur.

**Tableau 24.** Écarts connus et risques résiduels

| Écart | Conséquence | Ce que l'exploitant peut faire |
|---|---|---|
| L'option D n'est pas livrée et n'est pas testée : les tests du projet figent l'agencement Funnel et ne couvrent pas un fichier adapté | Un déploiement interne derrière votre mandataire est votre propre intégration | Construisez-la à partir des éléments réutilisables et testez-la |
| Pas de rôle : chaque lecteur de l'option C voit chaque export ; les options A et B n'ont pas d'authentification | Deux groupes aux plannings différents ne sont pas distingués dans une même pile | Exploitez deux piles ; authentifiez devant A et B |
| Une copie du cookie d'une session que personne ne déconnecte lit jusqu'à 30 minutes d'inactivité ou 8 heures, et une page qu'une copie avait ouverte avant une déconnexion tapée dans la barre d'adresse suit les mêmes limites ; une copie du cookie de Pocket ID vit 15 minutes | Qui copie un cookie sur l'appareil d'un lecteur lit jusque-là | Faites utiliser **Sign out**, qui met fin à toute copie ; retirez la ligne d'un lecteur pour couper aussitôt ; `docker compose restart sessions xerscope` met fin à toutes les sessions et ferme les pages déjà ouvertes |
| Aucune trace des fichiers et des pages ouverts ou téléchargés | Pas de piste de qui a lu quoi, au-delà des connexions | Journalisez au niveau d'un mandataire à vous si nécessaire |
| Aucun test du projet n'exerce Funnel, la politique du tailnet ou le vrai certificat de Let's Encrypt (la CI exerce la délivrance contre Pebble) | Le point d'entrée de l'option C n'est éprouvé que sur votre tailnet | Testez l'URL publiée après chaque modification de la pile |
| L'option C est un point d'entrée sur Internet relayé par un tiers | L'URL est joignable depuis n'importe quel réseau, et le relais échappe à votre maîtrise | Cotez l'exposition dans votre analyse de risque. Comparez avec un point d'entrée interne |
| Les hôtes et les ports sortants des conteneurs Tailscale ne sont pas établis. Aucune variable de serveur mandataire n'est définie | La matrice de flux de l'option C ne peut pas être close à partir des fichiers. Un filtrage sortant qui n'ouvre que les flux de Tailscale laisse la pile sans certificat | Obtenez-les dans la documentation de Tailscale et testez ; ouvrez aussi le flux de Caddy vers Let's Encrypt (tableau 12) |
| Le certificat de chaque nom public vient de Let's Encrypt ; le côté public ne parle que TLS 1.3, sans ticket de session, ce qui écarte un proxy qui inspecte le trafic en TLS 1.2. À partir de Caddy, TLS utilise l'autorité de certification interne de [`deploy/pki.sh`](../deploy/pki.sh), valable 397 jours | Le côté public suppose que Let's Encrypt atteigne le nom. Passé l'expiration dans la pile, chaque page répond 502 ; un renouvellement en échec à l'extérieur coupe le site | Relancez `pki.sh` avant l'expiration ([deploy.md](deploy.md) §7) ; mettez en place la vérification quotidienne (§12) |
| Entre Caddy et l'application, l'application répond aussi en TLS 1.2 (Streamlit n'a aucun réglage de version minimale) | Le serveur ne tient pas ce saut à TLS 1.3 ; les deux bouts le négocient | Acceptez-le : ce réseau réunit trois conteneurs et n'a aucune sortie |
| Une seule machine physique pour le relais, les mandataires inverses et les services (ANSSI-PA-066 p. 17, R11, R12, R13) | Qui prend l'hôte a tout | Placez le relais sur une machine virtuelle à lui ([deploy.md](deploy.md) §13) : l'écart se réduit, il ne se ferme pas. Voir [security.md](security.md), « One physical machine » (en anglais) |
| Un tailscaled compromis peut donner à Caddy une fausse adresse de visiteur ; aucune limite de connexions simultanées par adresse | Les limites de débit et les adresses journalisées peuvent être trompées ; un flot de connexions n'est pas borné par adresse | Cotez-le dans votre analyse de risque |
| Personne ne surveille la machine des journaux ; qui est root sur l'hôte peut forger le « ok » de la vérification des certificats | Une alerte peut être réduite au silence | Surveillez la machine des journaux avec vos propres outils |
| Chaque Caddy partage l'espace de noms réseau de son nœud Tailscale | Ces deux conteneurs ne sont pas séparés au niveau réseau | Acceptez-le, ou reprenez la conception dans l'option D |
| Les conteneurs Tailscale s'exécutent en root, sans capability | Une faille de tailscaled trouve root dans son conteneur | Appuyez-vous sur le durcissement de l'hôte |
| Les constats sans correctif sont listés, non bloquants | Une image peut être publiée avec des constats connus non corrigés | Analysez vous-même les images avant usage |
| Aucune version publiée n'existe. `latest` évolue avec `main`. Les paquets sont privés | Aucune version stable à nommer dans un contrat ou un dossier ; un hôte a besoin d'un accès en lecture aux paquets | Épinglez par condensé. Demandez au fournisseur une version publiée et étiquetée, et cet accès |
| Pas de signature d'image. Aucune tâche du projet n'exécute les commandes de vérification. Contenu du SBOM non établi | L'intégrité repose sur les condensés et sur l'attestation | Exécutez les commandes de vérification. Consignez les résultats |
| Une seule architecture, et aucune tâche du projet ne construit pour une autre. Reproductibilité non établie. Niveau de correctif de CPython non épinglé | Une reconstruction peut différer de l'image publiée | Construisez à partir des sources dans votre propre chaîne si vous l'exigez |
| Pas de quota de CPU, un poids seulement (`cpu_shares`) | Un conteneur peut utiliser le CPU que les autres laissent libre | Ajoutez `cpus:` dans votre copie du fichier Compose si le noyau l'accepte |
| Aucun test du projet ne mesure les chiffres de dimensionnement. Capacité par session non établie | La valeur par défaut `2g` peut être trop petite ou trop grande | Mesurez avec vos propres exports |
| L'option B n'est pas verrouillée. `/_stcore/metrics` répond sur une instance directe | Quiconque se trouve sur l'interface de bouclage de l'hôte lit tout | Réservez-la à un usage par une seule personne |
| **Anonymous exports** n'est pas imposé | Un lecteur peut télécharger des tables non anonymisées | Traitez les téléchargements comme aussi sensibles que les exports |
| Un téléversement de plus de 1 Mo passe par un fichier temporaire (gestionnaire de téléversement de Streamlit, d'après son code source) | Dans l'option A, le fichier transite par le répertoire temporaire du système | Préférez le dossier au téléversement |
| Streamlit interroge `checkip.amazonaws.com` au démarrage du conteneur, et lors d'une négociation WebSocket depuis une origine étrangère, au plus une fois par démarrage de l'application | Une tentative sortante à chaque démarrage dans les options B et D, et lors de la première négociation de ce type dans l'option A | Bloquez-la. L'application fonctionne sans elle |
| Les requêtes côté navigateur du JavaScript de Streamlit ne sont pas établies | Une requête externe depuis la page ne peut pas être exclue à partir des fichiers | Observez la page dans un navigateur derrière votre mandataire |
| Les traces d'appels de l'application peuvent citer des valeurs | Les journaux peuvent contenir davantage que ce que montrent les fichiers | Lisez un échantillon des journaux avant de les exporter |
| Pas de clé `logging:`, pas de `TZ`, aucune source de temps configurée | Les journaux sont datés par l'horloge de l'hôte | Configurez la synchronisation de l'horloge de l'hôte et de la machine des journaux |
| Aucun test du projet ne s'exécute avec `--userns-remap`. Aucune version minimale de Docker ou de Compose n'est indiquée | Le durcissement de l'hôte peut casser la pile | Testez sur votre hôte durci |
| Aucun test du projet n'exécute de bout en bout les procédures Docker de ce guide, ne démarre `lexicon-init` dans son conteneur ni ne démarre la pile sans le dossier `XERSCOPE_LEXICON_DIR` | Une étape peut se comporter différemment sur votre moteur | Faites un essai à blanc de chaque procédure sur un hôte de test |
| Le contenu de l'image de l'application (ni shell, ni gestionnaire de paquets, uid 65532) est énoncé d'après le `Dockerfile` | Ces propriétés reposent sur l'image de base | Inspectez l'image que vous récupérez ou construisez |
| Aucun test du projet ne restaure la pile | Une pile restaurée peut être un nouveau nœud | Faites un essai à blanc de restauration |
| Les conteneurs partagent le noyau de l'hôte. Aucun des deux fichiers Compose ne définit d'option seccomp, AppArmor ou SELinux, et le remappage de l'espace de noms utilisateur est à la charge de l'exploitant | L'isolation entre un conteneur et l'hôte repose sur le noyau et sur les valeurs par défaut du service Docker | Durcissez l'hôte et tenez son noyau à jour des correctifs |
| L'état de maintenance des composants tiers n'est pas fourni | Un composant peut atteindre sa fin de support sans avis du fournisseur | Suivez la politique de support de chaque éditeur |
| Engagements du fournisseur limités à `SECURITY.md`. La licence n'accorde rien | Pas de notification ni de date de fin de support ; les délais de correction de `SECURITY.md` ne sont pas un contrat | Fixez-les dans un contrat |

## Références

Le tableau 25 donne chaque document cité dans ce guide avec sa référence, sa version et sa date
telles qu'imprimées, ainsi que son adresse sur le site de l'éditeur au 26 novembre 2026.

**Tableau 25.** Documents cités

| Document | Référence | Version, date | Adresse |
|---|---|---|---|
| « Recommandations de sécurité relatives aux déploiements de conteneur Docker » | ANSSI-FT-082 | Version 1.0, 23/09/2020 | <https://messervices.cyber.gouv.fr/documents-guides/docker_fiche_technique.pdf> |
| « Guide d'hygiène informatique – Renforcer la sécurité de son système d'information en 42 mesures » | Aucune imprimée | Version 2.0 - Septembre 2017 | <https://messervices.cyber.gouv.fr/documents-guides/guide_hygiene_informatique_anssi.pdf> |
| « Recommandations relatives à l'authentification multifacteur et aux mots de passe » | ANSSI-PG-078 | Version 2.0, 08/10/2021 | <https://messervices.cyber.gouv.fr/documents-guides/anssi-guide-authentification_multifacteur_et_mots_de_passe.pdf> |
| « Recommandations de configuration d'un système GNU/Linux » | ANSSI-BP-028 | Version 2.0, 03/10/2022 | <https://messervices.cyber.gouv.fr/documents-guides/fr_np_linux_configuration-v2.0.pdf> |
| « Le guide de l'homologation de sécurité des systèmes d'information » (ANSSI, avec la DINUM) | Aucune imprimée | Version 2.2 – Mars 2026 | <https://messervices.cyber.gouv.fr/documents-guides/guide-homologation-securite-web-04-2025.pdf> |
| « Recommandations pour les architectures des systèmes d'information sensibles ou Diffusion Restreinte » | ANSSI-PG-075 | Version 1.2, 24/09/2021 | <https://messervices.cyber.gouv.fr/documents-guides/anssi-guide-recommandations_architectures_systemes_information_sensibles_ou_diffusion_restreinte-v1.2.pdf> |
| « Recommandations pour l'hébergement dans le cloud des systèmes d'information sensibles » | Aucune imprimée | Version 1.0 – Juillet 2024 | <https://messervices.cyber.gouv.fr/documents-guides/20240814_np_anssi_recommandations_hebergement_cloud_si_a5_v1g_fr.pdf> |
| « Prestataires de services d'informatique en nuage (SecNumCloud) – référentiel d'exigences » | Aucune imprimée | Version 3.2 du 8 mars 2022 | <https://cyber.gouv.fr/sites/default/files/document/secnumcloud-referentiel-exigences-v3.2.pdf> |
| « Recommandations relatives à l'interconnexion d'un système d'information à Internet » | ANSSI-PA-066 | Version 3.0, 19/06/2020 | <https://messervices.cyber.gouv.fr/documents-guides/anssi-guide-passerelle_internet_securisee-v3.pdf> |
| « Recommandations sur le nomadisme numérique » | ANSSI-PA-054 | Version 2.0, 13/11/2023 | <https://messervices.cyber.gouv.fr/documents-guides/guide_nomadisme_anssi_pa_054_v2.pdf> |
| « Les Essentiels – Architecture sécurisée de SI » | Aucune imprimée | V1.0 (08/25) | <https://messervices.cyber.gouv.fr/documents-guides/anssi_essentiels_architecture_securisee_v1.0.pdf> |
| « NIS 2 – Transposition nationale – Mesures de gestion des risques en matière de cybersécurité – ReCyF : Référentiel Cyber France (ReCyF) » | Aucune imprimée | Version 2.5 du 17/03/2026, document de travail | <https://messervices.cyber.gouv.fr/documents-ressources/20260317_NIS_V2_ReCyF_v2.5.pdf> |
| Page de l'ANSSI « Directive NIS 2 » | Aucune | Aucune date imprimée. Page au 26 novembre 2026 | <https://messervices.cyber.gouv.fr/nis2> |
| « Instruction générale interministérielle sur la protection du secret de la défense nationale » (SGDSN, IGI 1300) | Aucune imprimée sur la couverture | Fichier `igi-1300-20210809.pdf` | <https://www.sgdsn.gouv.fr/files/files/Nos_missions/igi-1300-20210809.pdf> |
| « La sécurité des activités d'importance vitale – Objectifs et enjeux » (SGDSN) | Aucune | Aucune date imprimée. PDF créé le 14/03/2016 | <https://www.sgdsn.gouv.fr/files/files/Nos_missions/plaquette-saiv.pdf> |
| « Guide de la sécurité des données personnelles » (CNIL) | Aucune | Fiches datées du 14 mars 2024 | <https://www.cnil.fr/fr/guide-de-la-securite-des-donnees-personnelles> ; la phrase sur l'article 32 figure sur <https://www.cnil.fr/fr/securite-avant-propos> |
| CNIL, « Donnée personnelle » et « Le registre des activités de traitement » | Aucune | Page sur le registre datée du 13 avril 2018 | <https://www.cnil.fr/fr/definition/donnee-personnelle>, <https://www.cnil.fr/fr/RGPD-le-registre-des-activites-de-traitement> |

### Documents cités à travers un autre document

Ce guide ne nomme les documents suivants qu'à travers un document du tableau 25 qui les cite, et il
ne rapporte rien de leur propre texte :

- l'II 901 (Instruction interministérielle n° 901/SGDSN/ANSSI du 28 janvier 2015) ;
- le Décret n° 2022-513 du 8 avril 2022 ;
- la Loi de programmation militaire et le code de la défense ;
- la loi de transposition de NIS 2 et ses décrets ;
- les documents du RGS v2.0 ;
- tout texte publié sur `legifrance.gouv.fr`.

Aucun document du tableau 25 ne définit le contenu d'un « dossier d'exploitation » ou d'un « dossier
d'installation », et aucun ne traite des images de conteneur, des registres ou des signatures
d'image.
