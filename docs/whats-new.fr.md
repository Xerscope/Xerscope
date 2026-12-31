# Ce que xerscope est devenu en 2026

English: [What xerscope became in 2026](whats-new.md)

xerscope lit les plannings que vous exportez de Primavera P6, un fichier par mise à jour hebdomadaire. Il les
recalcule, les contrôle, compare chaque mise à jour à la précédente et mesure l'avancement par rapport à une
Baseline. Vous l'utilisez dans un navigateur ou en ligne de commande, sur votre machine ou sur un serveur
auquel votre équipe se connecte.

Cette page s'adresse à une personne qui découvre xerscope. Elle dit ce que fait le produit au 24 décembre
2026, avant la version 1.0, et donne le lien des pull requests qui ont apporté chaque partie. Une *pull
request* est une modification du code, avec sa raison et ses vérifications. Une fois *fusionnée*, elle fait
partie du produit. L'historique technique complet est le [changelog](../CHANGELOG.md) (en anglais), et les
étapes à suivre sont dans le [guide utilisateur](user-guide.fr.md).

L'historique du code commence à son premier commit, le premier état enregistré, le 29 octobre 2026. Cette page
ne dit rien du travail d'avant ce jour. Aucune version n'a encore été publiée : jusqu'à la première, xerscope
est ce que contient sa branche `main`, la copie de référence du code.

## L'essayer sur le projet de démonstration

Il vous faut git, Python 3.11 ou plus récent, et [uv](https://docs.astral.sh/uv/) 0.13 ou plus récent, l'outil
qui installe et lance xerscope. Lisez d'abord la [licence](#licence) : utiliser le code demande un accord
écrit.

```bash
git clone https://github.com/Xerscope/xerscope && cd xerscope
uv sync --locked
uv run xerscope sample --out data/sample
uv run xerscope app --data data/sample
```

Ouvrez `http://localhost:8501` et cliquez sur **Files** dans la barre latérale. Dans la fenêtre qui s'ouvre,
cliquez sur **Select all**, puis sur **Done**. Choisissez la mise à jour du 31 août comme Baseline, puis
cliquez de nouveau sur **Done**. Le [guide utilisateur](user-guide.fr.md#premiers-pas) montre chaque étape.

Les exemples de cette page viennent de ce projet de démonstration, une série inventée de huit mises à jour
hebdomadaires, du 31 août au 19 octobre 2026. Ils lisent la dernière mise à jour par rapport à la première,
sauf si l'exemple dit autre chose.

## La période en chiffres

| Quoi | Premier commit, 29 octobre 2026 | 24 décembre 2026 |
|---|---|---|
| Lignes de Python du produit | 7 968 | 44 719 |
| Tests automatiques | 501 | 6 002 |
| Pages du menu | 9 | 14 |
| Commandes | 9 | 13 |
| Contrôles des quatre standards intégrés | 47 | 56 |
| Pull requests fusionnées dans `main` | 0 | 406 |
| Valeurs égales à celles de P6, sur 359 plannings de test | 63,4 % | 99,57 % |

La dernière colonne a été mesurée sur `main` au commit
[f76e1d2](https://github.com/Xerscope/Xerscope/commit/f76e1d2d919b92061c2b9896df359551e892f650), du 24
décembre à 14 h 56 UTC. Deux lignes demandent une précision :

- **Pull requests :** 406 est le compte de GitHub. L'historique contient aussi 23 pull requests des 29 et 30
  octobre, sous une numérotation plus ancienne. Elles ne sont pas comptées.
- **Valeurs égales à P6 :** 63,4 % est la première comparaison, enregistrée plus tard le 29 octobre, après une
  première correction du calcul. Le code de [ce
  commit](https://github.com/Xerscope/Xerscope/commit/69d6f9929757d14e0e260dbca7f42ec3b2fbd571), relancé le 24
  décembre, donne la même part. La partie [Peut-on se fier aux chiffres ?](#peut-on-se-fier-aux-chiffres-)
  explique cette ligne.

## Ce que faisait déjà le premier commit

Le premier commit était un outil qui fonctionne, pas un projet vide. Il savait déjà :

- lire des fichiers `.xer` hebdomadaires, le format d'export de P6, dans un dossier ou déposés dans le
  navigateur, et une Baseline ;
- passer les contrôles de P6 Check Schedule, de DCMA DECM, de DCMA 14-Point et d'Integrity, les contrôles
  propres à xerscope, ou de votre propre standard ;
- recalculer les dates et les comparer à celles enregistrées par P6 ;
- lister les changements entre deux mises à jour, et l'histoire d'une activité ;
- tracer la valeur acquise, la tendance des jalons, le pourcentage du plan réalisé et un Gantt ;
- exporter des tables pour Power BI, et s'exécuter sur une seule machine dans un conteneur, un paquet fermé
  qui contient le programme et tout ce qu'il lui faut.

La suite de cette page décrit ce que le produit fait maintenant, et ce qui a changé depuis.

## Les pages de l'application

Le menu de gauche a six entrées ([#409](https://github.com/Xerscope/Xerscope/pull/409),
[#419](https://github.com/Xerscope/Xerscope/pull/419)). Les pages d'une entrée sont des onglets.

| Menu | Pages | Ce que vous y lisez |
|---|---|---|
| Overview | Overview | quand le projet finit, les jours ouvrés perdus depuis la première mise à jour, ce qu'il faut regarder d'abord, le score de chaque standard |
| Schedule | Gantt & WBS, Tasks, Milestone trend | le planning en graphique, en liste, et les dates de ses jalons d'une mise à jour à l'autre |
| Changes | Changelog, Delay analysis | toutes les différences entre deux mises à jour, et ce qui a déplacé la date de fin |
| Progress | Earned value, PPC & progress, Site items | le travail fait par rapport au plan, les engagements de la semaine, les points ouverts d'une liste de chantier |
| Quality | Schedule health, Audit, Messages | les contrôles, qui chaque contrôle compte, et ce qu'a dit la lecture des fichiers |
| Reports | Export for Power BI, Debug | des tables pour Power BI, et ce que xerscope a lu et décidé |

Sur un serveur, les lecteurs choisissent parmi les fichiers du serveur : ils ne peuvent pas déposer de
planning, et la page Debug est masquée, sauf si l'administrateur l'affiche.

## Pour les planificateurs

### Lire les fichiers P6 et les Baselines

Une *mise à jour* est un export du planning. Sa Data Date, que l'application appelle *status date*, sépare le
travail fait du travail à venir. Une *Baseline* est le plan par rapport auquel vous mesurez une mise à jour.

- **Un fichier douteux est refusé ou signalé, jamais deviné.** Un fichier coupé, ou qui contient deux fois la
  même table, est refusé avec la raison ([#132](https://github.com/Xerscope/Xerscope/pull/132),
  [#133](https://github.com/Xerscope/Xerscope/pull/133)). Deux fichiers de même Data Date sont refusés jusqu'à
  ce que vous en choisissiez un ([#54](https://github.com/Xerscope/Xerscope/pull/54)). Les défauts plus petits
  sont signalés et le fichier est lu : par exemple, une cellule illisible est traitée comme vide, avec un
  avertissement ([#349](https://github.com/Xerscope/Xerscope/pull/349)). La page Messages liste les
  avertissements de toute la série ([#401](https://github.com/Xerscope/Xerscope/pull/401)).
- **Les Baselines viennent aussi de l'export XML de P6.** P6 Professional [n'écrit pas les
  Baselines](https://docs.oracle.com/cd/E80480_01/English/admin/p6_import_guide/190894.htm) (page d'Oracle, en
  anglais) dans les fichiers `.xer`. xerscope les lit dans un export XML et trouve celle que nomme chaque mise
  à jour ([#138](https://github.com/Xerscope/Xerscope/pull/138),
  [#264](https://github.com/Xerscope/Xerscope/pull/264)). Il lit un gros fichier XML à l'aide d'un index, sans
  le charger en entier ([#273](https://github.com/Xerscope/Xerscope/pull/273),
  [#280](https://github.com/Xerscope/Xerscope/pull/280)).
- **Vous choisissez la Baseline de la dernière mise à jour.** Rien n'est choisi à votre place
  ([#417](https://github.com/Xerscope/Xerscope/pull/417)), sauf si la personne qui lance l'application nomme
  un fichier de Baseline.
- **Une mise à jour plus ancienne garde sa propre Baseline :** celle que vous aviez choisie quand elle était
  la dernière, tant que dure votre session ([#451](https://github.com/Xerscope/Xerscope/pull/451)), ou celle
  que nomme son fichier. Sans l'une ni l'autre, ses chiffres restent vides.
- **Vous pouvez comparer les Baselines avant de choisir**
  ([#444](https://github.com/Xerscope/Xerscope/pull/444)).
- **Les activités renumérotées peuvent être suivies.** Si un Activity ID a changé depuis la Baseline, xerscope
  vous avertit. Une option, désactivée par défaut, relie l'activité par son identifiant interne dans P6
  ([#118](https://github.com/Xerscope/Xerscope/pull/118)).

*Exemple.* Copiez un fichier de démonstration, supprimez sa seconde moitié dans un éditeur de texte, puis
lancez `uv run xerscope check` sur la copie. xerscope répond « incomplete file, no %E end line (still being
copied, or cut short) », soit « fichier incomplet, sans ligne de fin %E (copie en cours, ou fichier coupé) »,
et n'en calcule rien.

*Exemple.* Dans la fenêtre de la Baseline, réglez **Earned value basis** sur **Budgeted · current dates** et
activez **Compare the baselines before choosing**. L'indice de performance des délais, SPI, de la dernière
mise à jour vaut 0,68 sur le plan du 31 août et 0,93 sur celui du 12 octobre. Le travail fait est le même :
seul le plan diffère.

### Recalcul comparé à P6

P6 calcule les dates d'un planning quand vous appuyez sur F9. Ce calcul est la méthode du chemin critique,
CPM. xerscope le refait à partir du fichier, avec son propre moteur, puis compare chaque date et chaque marge
à celles que P6 a enregistrées. La *marge* (Float) est le temps dont une activité peut glisser avant d'en
déplacer une autre. Un écart signifie que le fichier a changé après le dernier F9, ou que xerscope ne
reproduit pas l'une des règles de P6.

- **Les règles ont été corrigées sur des résultats de P6.** Le premier commit appliquait déjà les fins
  attendues, les dates imposées, les secondes contraintes et les calendriers des ressources. Des plannings
  calculés par P6 ont montré où il les appliquait mal ([#2](https://github.com/Xerscope/Xerscope/pull/2),
  [#303](https://github.com/Xerscope/Xerscope/pull/303),
  [#323](https://github.com/Xerscope/Xerscope/pull/323),
  [#327](https://github.com/Xerscope/Xerscope/pull/327),
  [#328](https://github.com/Xerscope/Xerscope/pull/328),
  [#329](https://github.com/Xerscope/Xerscope/pull/329)).
- **Vous voyez quelles relations sont directrices.** Une relation est *directrice* (Driving) quand elle fixe
  la date de l'activité qui suit ([#352](https://github.com/Xerscope/Xerscope/pull/352)).
- **Vous voyez où commence un écart.** La page Debug nomme les activités où le recalcul s'éloigne d'abord du
  fichier ([#326](https://github.com/Xerscope/Xerscope/pull/326)).
- **Le recalcul est plus rapide.** Sur un planning public de 4 217 activités, une modification a divisé par
  deux la durée d'un recalcul, d'environ 1,0 à 0,5 seconde sur la machine qui a servi à vérifier cette page
  ([#346](https://github.com/Xerscope/Xerscope/pull/346)).

*Exemple.* Lancez `uv run xerscope recalc data/sample/PRJ-ALPHA_2026-10-19.xer`. Les 22 activités ouvertes ont
les six mêmes valeurs dans le fichier et dans le recalcul : dates au plus tôt, dates au plus tard, marge
totale et marge libre. Cela montre comment lire le résultat. Cela ne prouve rien sur P6, car xerscope a écrit
lui-même les dates de la démonstration.

### Contrôles du planning

Un *standard* est une liste de contrôles, chacun avec une cible. Quatre sont intégrés : P6 Check Schedule,
l'évaluation 14-Point et les métriques DECM de la DCMA (l'agence américaine de gestion des contrats de
défense), et Integrity, les contrôles de xerscope sur la cohérence du fichier. Vous pouvez aussi écrire le
vôtre.

- **Vous voyez qui est compté.** Pour chaque contrôle, la page Audit montre l'ensemble de départ, chaque
  exclusion et les activités en défaut. Vous pouvez essayer un autre seuil et lire la règle
  ([#59](https://github.com/Xerscope/Xerscope/pull/59), [#68](https://github.com/Xerscope/Xerscope/pull/68)).
- **Vous pouvez comparer avec le rapport de P6.** Sur Schedule health, saisissez les comptes d'un rapport P6
  Check Schedule, et xerscope montre les contrôles qui diffèrent
  ([#62](https://github.com/Xerscope/Xerscope/pull/62)).
- **Integrity est passé de 3 à 8 contrôles** ([#64](https://github.com/Xerscope/Xerscope/pull/64)). Le premier
  recalcule le planning et compte les activités dont les dates ou la marge totale diffèrent du fichier.
  D'autres cherchent des boucles de relations, ou des dates réelles après la Data Date.
- **Le test du chemin critique** ajoute 600 jours ouvrés à une activité du chemin le plus long et regarde si
  la date de fin suit. Quand une marge ou un calendrier absorbe une partie du retard, le résultat le dit
  maintenant ([#199](https://github.com/Xerscope/Xerscope/pull/199)).
- **Chaque standard a un score :** la part de ses critères qui passent, parmi ceux qui donnent un succès ou un
  échec ([#112](https://github.com/Xerscope/Xerscope/pull/112),
  [#324](https://github.com/Xerscope/Xerscope/pull/324)).
- **Les contrôles DCMA ont été relus face au guide publié par la DCMA**, PAM 200.1, et plusieurs comptes ont
  été corrigés ([#107](https://github.com/Xerscope/Xerscope/pull/107),
  [#163](https://github.com/Xerscope/Xerscope/pull/163)).
- **Un standard d'entreprise peut aller plus loin**, avec davantage de règles
  ([#319](https://github.com/Xerscope/Xerscope/pull/319)). Sur un serveur, son fichier se range dans le même
  dossier que les exports ([#321](https://github.com/Xerscope/Xerscope/pull/321)).
- **Le temps perdu a un seul signe.** Une date qui recule se lit en jours ouvrés négatifs, comme dans P6
  ([#203](https://github.com/Xerscope/Xerscope/pull/203),
  [#207](https://github.com/Xerscope/Xerscope/pull/207),
  [#208](https://github.com/Xerscope/Xerscope/pull/208)).

*Exemple.* Lancez `uv run xerscope check data/sample/PRJ-ALPHA_2026-10-19.xer`. Le contrôle P6 « Negative
Float » (marge négative) trouve 13 activités sur 22. Sa cible est de moins de 1 % : il échoue.

### Valeur acquise et avancement

La *valeur acquise* traduit l'avancement en heures. La valeur planifiée, PV, est ce que la Baseline demandait
à la Data Date. La valeur acquise, EV, est ce que vaut le travail fait. Le SPI est EV divisé par PV : sous
1,00, il a été fait moins que prévu. La page trace aussi PV, EV et les heures réelles dans le temps (la courbe
en S), et donne les heures attendues à la fin (EAC) et le nombre d'activités terminées rapporté au nombre que
la Baseline prévoyait (BEI).

- **Le SPI des quatre dernières semaines** donne le rythme récent. Il compare les mises à jour entre elles et
  n'a pas besoin d'une Baseline séparée ([#310](https://github.com/Xerscope/Xerscope/pull/310),
  [#431](https://github.com/Xerscope/Xerscope/pull/431)).
- **Le retard se lit comme une date.** L'*Earned Schedule* trouve le jour où le plan demandait le travail fait
  aujourd'hui ([#308](https://github.com/Xerscope/Xerscope/pull/308)). Une seconde méthode le fait activité
  par activité, et nomme la plus en retard et la plus en avance
  ([#423](https://github.com/Xerscope/Xerscope/pull/423)).
- **Vous voyez quand le projet finit au rythme actuel**, à côté de la date de fin de P6
  ([#425](https://github.com/Xerscope/Xerscope/pull/425)), et le rythme qu'il faudrait pour tenir la fin
  prévue (TSPI, [#310](https://github.com/Xerscope/Xerscope/pull/310)).
- **Une nouvelle Baseline ne cache pas le passé.** xerscope montre ce que le nouveau plan a déplacé, et quelle
  partie du projet porte l'écart ([#425](https://github.com/Xerscope/Xerscope/pull/425)).
- **Le SPI et le SPI des quatre semaines ont une confiance :** la part des heures portées par des activités
  qui n'ont pas changé depuis le plan ([#439](https://github.com/Xerscope/Xerscope/pull/439)).
- **Le pourcentage du plan réalisé, PPC,** est la part des engagements de la semaine qui ont été tenus. Un
  *engagement* est un début ou une fin que la mise à jour de la semaine dernière prévoyait pour cette semaine.
  Le PPC est donné pour les débuts, pour les fins et pour les deux ensemble
  ([#161](https://github.com/Xerscope/Xerscope/pull/161)).
- **L'anticipation se mesure aussi** ([#336](https://github.com/Xerscope/Xerscope/pull/336)). xerscope regarde
  le plan de 1, 2, 4 ou 8 mises à jour plus tôt. Combien des engagements de la semaine contenait-il déjà ? Et
  combien des débuts et des fins qu'il avait placés dans la semaine ont eu lieu ?
- **Les jalons** sont suivis d'une mise à jour à l'autre sur un graphique, présent depuis le premier commit et
  tracé maintenant sur tout le projet ([#66](https://github.com/Xerscope/Xerscope/pull/66)). L'écart avec la
  Baseline, et avec la Baseline d'avant, est à côté ([#425](https://github.com/Xerscope/Xerscope/pull/425)).

*Exemple.* Au 19 octobre, le plan du 31 août demandait 2 480 heures et le travail fait en vaut 1 688 : le SPI
est de 0,68. Le plan demandait cette quantité le 8 octobre : le projet a donc 11 jours calendaires de retard.
Sur les quatre dernières semaines, le SPI est de 0,70. Sur la page PPC & progress, 2 engagements sur 3 ont été
tenus la dernière semaine : le PPC est de 67 %.

### Changements et analyse des retards

La page Changelog liste toutes les différences entre deux mises à jour : activités ajoutées ou supprimées,
durées, relations, contraintes, dates, marges. Elle lit maintenant aussi la définition des calendriers et les
options de calcul, et nomme les durées réduites avant le début du travail
([#320](https://github.com/Xerscope/Xerscope/pull/320)).

Quand la date de fin bouge, deux causes se mêlent : le travail est allé moins vite que prévu, ou quelqu'un a
changé le plan. La page Delay analysis les sépare, semaine par semaine.

- **Avancement ou replanification.** xerscope place l'avancement de la semaine dans la mise à jour précédente
  et recalcule. Il obtient les jours perdus par l'avancement. Le reste vient des changements du plan. C'est le
  « demi-pas » (half-step) de la méthode MIP 3.4 de la pratique recommandée 29R-03 d'AACE, une association
  d'ingénierie des coûts ([#320](https://github.com/Xerscope/Xerscope/pull/320)).
- **Le chemin le plus long de chaque mise à jour :** la chaîne d'activités qui fixe la date de fin, avec
  celles qui y sont entrées et celles qui en sont sorties
  ([#326](https://github.com/Xerscope/Xerscope/pull/326)), et les engagements tenus ou manqués sur ce chemin
  ([#332](https://github.com/Xerscope/Xerscope/pull/332)).
- **Les jours perdus par l'avancement, par métier ou par zone**, quand vos activités P6 portent un tel code
  ([#404](https://github.com/Xerscope/Xerscope/pull/404)). Aucune méthode publiée n'a été trouvée pour ce
  partage : c'est une lecture propre à xerscope.

*Exemple.* Sur la page Delay analysis, choisissez la mise à jour du 5 octobre : la semaine a perdu 10 jours
ouvrés, tous par replanification, car la durée restante d'une activité est passée de 60 à 70 jours. La semaine
qui finit le 19 octobre a perdu 2 jours ouvrés : 7 par l'avancement, et 5 regagnés par replanification,
car une tâche en cours sans Physical % complete a perdu de la durée restante.

### Le Gantt et Ask

- **Le Gantt a été redessiné comme celui de P6 :** l'arbre de l'organigramme des tâches (WBS) à gauche, les
  barres à droite ([#28](https://github.com/Xerscope/Xerscope/pull/28)). Vous pouvez afficher le chemin le
  plus long, les relations directrices ou celles qui ont changé
  ([#409](https://github.com/Xerscope/Xerscope/pull/409),
  [#419](https://github.com/Xerscope/Xerscope/pull/419)).
- **Trace Logic suit la logique à partir d'une activité.** Il s'ouvre par-dessus la page, avec les
  prédécesseurs à gauche et les successeurs à droite, jusqu'à six niveaux de chaque côté
  ([#409](https://github.com/Xerscope/Xerscope/pull/409),
  [#419](https://github.com/Xerscope/Xerscope/pull/419)). Sous le graphique, vous lisez le détail de
  l'activité et son histoire dans chaque mise à jour ([#105](https://github.com/Xerscope/Xerscope/pull/105)).
- **La page Tasks liste les activités avec leur détail en dessous**, comme la vue Activities de P6
  ([#360](https://github.com/Xerscope/Xerscope/pull/360)).
- **Ask transforme une phrase en filtres**, en anglais ou en français. Pour chaque mot, xerscope liste ce
  qu'il peut désigner dans votre fichier, avec le nombre d'activités. Vous choisissez, puis vous appliquez
  ([#426](https://github.com/Xerscope/Xerscope/pull/426)). Ask n'utilise aucun modèle de langage
  ([#172](https://github.com/Xerscope/Xerscope/pull/172)). Il est sur les pages Gantt, Tasks, PPC & progress,
  Changelog, Milestone trend et Schedule health ([#429](https://github.com/Xerscope/Xerscope/pull/429),
  [#437](https://github.com/Xerscope/Xerscope/pull/437)).

*Exemple.* Sur la page Gantt & WBS, saisissez « tâches critiques non commencées » dans **Ask the schedule**.
Ask passe de 30 activités à 18 critiques, puis aux 14 qui n'ont pas commencé. « critical not started » donne
les mêmes 14.

### Rapports et exports

- **Un rapport hebdomadaire ou mensuel en un fichier.** La commande `xerscope report` écrit une page HTML que
  vous pouvez ouvrir hors ligne : date de fin, causes du retard, engagements, jalons, contrôles
  ([#404](https://github.com/Xerscope/Xerscope/pull/404),
  [#407](https://github.com/Xerscope/Xerscope/pull/407)). Trois modèles sont intégrés pour la semaine et trois
  pour le mois. La page correspondante de l'application est hors du menu tant que son contenu n'est pas arrêté
  ([#419](https://github.com/Xerscope/Xerscope/pull/419)).
- **Des tables pour Power BI :** les mises à jour, les activités, les relations et les affectations de
  ressources de toute la série, depuis la page Export for Power BI ou la commande `xerscope export`.
- **Les téléchargements de l'application sont anonymisés par défaut.** Les noms et les codes sont remplacés
  avant que le fichier quitte l'application, et vous pouvez désactiver ce réglage
  ([#37](https://github.com/Xerscope/Xerscope/pull/37), [#56](https://github.com/Xerscope/Xerscope/pull/56)).
  Vous pouvez aussi télécharger une copie anonymisée des fichiers `.xer`. Les tables et les rapports écrits
  par la ligne de commande gardent les vrais noms.
- **Les relevés de chantier à côté du planning.** La page Site items lit une liste exportée de Dalux, un outil
  de suivi de chantier. Elle montre les activités déclarées terminées alors que des points restent ouverts, et
  les points ouverts depuis plus de 14 jours sur le chemin le plus long
  ([#404](https://github.com/Xerscope/Xerscope/pull/404)). Elle n'a pas encore été essayée sur un vrai export.

*Exemple.* Lancez `uv run xerscope report data/sample --layout monthly --month 2026-10 --out october.html`. Le
rapport dit que la fin a reculé de 13 jours ouvrés : 12 par l'avancement et 1 par replanification. Il dit
aussi que 5 engagements sur 8 ont été tenus.

### En ligne de commande

Les 13 commandes fonctionnent sans l'application. En plus de celles déjà nommées, `changelog` compare deux
fichiers, `pv-compare` compare PV et EV à un export de P6, activité par activité
([#120](https://github.com/Xerscope/Xerscope/pull/120)), `crosscheck` compare xerscope à MPXJ, un autre outil
qui lit et calcule des plannings, `dalux` lit une liste de chantier, et `lexicon` contient les mots de métier
qu'Ask lit comme un seul ([#141](https://github.com/Xerscope/Xerscope/pull/141)). La commande `check` peut
aussi comparer ses comptes à un rapport de P6 (`--expect`) et écrire les activités trouvées (`--flagged`). Le
guide utilisateur liste [toutes les commandes](user-guide.fr.md#ligne-de-commande).

### Confort de lecture

L'apparence de l'application a été refaite en décembre, avec un thème clair et un thème sombre
([#409](https://github.com/Xerscope/Xerscope/pull/409),
[#419](https://github.com/Xerscope/Xerscope/pull/419)). Elle suit votre système, ou le choix que vous faites
dans son menu ([#52](https://github.com/Xerscope/Xerscope/pull/52)). Les graphiques et les tables portent une
note « How to read » (comment lire) avec la source de la méthode
([#340](https://github.com/Xerscope/Xerscope/pull/340)). En décembre, le menu a été corrigé sur téléphone
([#440](https://github.com/Xerscope/Xerscope/pull/440)), ainsi que les étiquettes des graphiques
([#447](https://github.com/Xerscope/Xerscope/pull/447)). Sur les écrans réglés à 300 %, les fenêtres des
fichiers ([#430](https://github.com/Xerscope/Xerscope/pull/430)) et le Gantt
([#443](https://github.com/Xerscope/Xerscope/pull/443)) ont été ajustés.

## Pour les équipes informatiques

### Hébergement

Vous pouvez faire tourner xerscope de deux façons :

- **Sur une seule machine**, avec uv ou avec Docker. L'application ne répond que sur cette machine et n'a pas
  de connexion par compte, comme au premier commit.
- **Pour une équipe, sur un serveur Linux** ([#418](https://github.com/Xerscope/Xerscope/pull/418)). Il faut
  au serveur un processeur Intel ou AMD 64 bits (x86-64), Docker avec son module Compose, qui démarre
  plusieurs conteneurs ensemble, et un compte Tailscale. Les lecteurs n'installent rien.

Sur un serveur, aucun port n'est ouvert. Les visiteurs passent par Tailscale Funnel, un service qui publie une
adresse web, puis par Caddy, un serveur web ([fiche de
décision](adr/0025-remote-access-tailscale-funnel-and-caddy.md), en anglais). Pocket ID garde les comptes des
lecteurs et oauth2-proxy leurs sessions ([fiche de
décision](adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md), en anglais).

Les exports sont montés en lecture seule. Ce qu'un lecteur charge reste en mémoire le temps de la session et
n'est pas partagé avec les autres sessions ([#17](https://github.com/Xerscope/Xerscope/pull/17)). Les
conteneurs ont des limites de mémoire et de processus ([#12](https://github.com/Xerscope/Xerscope/pull/12),
[#421](https://github.com/Xerscope/Xerscope/pull/421)).

*Exemple.* Dans l'installation sur serveur, le conteneur qui exécute l'application n'a aucune route vers
internet.

### Connexion au serveur

- **Chaque lecteur a une passkey :** une clé gardée par son appareil, à la place d'un mot de passe. Une
  session dure 8 heures au plus, ou 30 minutes sans activité
  ([#380](https://github.com/Xerscope/Xerscope/pull/380)).
- **Un lecteur voit où il est connecté.** La page My sessions liste ses sessions et ferme les autres
  ([#380](https://github.com/Xerscope/Xerscope/pull/380)). Se déconnecter ferme tous les onglets ouverts
  ([#421](https://github.com/Xerscope/Xerscope/pull/421)).
- **L'application vérifie elle-même l'identité du lecteur.** Elle contrôle la signature du jeton de connexion
  et ne se fie pas à un nom envoyé par un autre service
  ([#436](https://github.com/Xerscope/Xerscope/pull/436),
  [#448](https://github.com/Xerscope/Xerscope/pull/448)).
- **Un essai automatique se connecte avec une passkey**, dans un vrai navigateur, quand une modification
  touche l'application ou son hébergement ([#428](https://github.com/Xerscope/Xerscope/pull/428)). L'essai
  utilise les services de l'installation sur serveur, sauf Tailscale : un remplaçant prend sa place.

### Sécurité

- **Tailscale transporte le trafic du visiteur sans le lire.** La connexion chiffrée se termine dans Caddy, sur
  votre serveur, et seulement en TLS 1.3 ([#450](https://github.com/Xerscope/Xerscope/pull/450)). Il reste à
  montrer, sur un vrai serveur, que le premier certificat est délivré à travers Tailscale Funnel.
- **Les images publiées sont d'abord testées.** Une *image* est le fichier à partir duquel un conteneur
  démarre. Elle n'est publiée qu'après le succès des tests. Elle porte la liste de ses composants et la trace
  de sa fabrication, et elle est analysée chaque jour ([#171](https://github.com/Xerscope/Xerscope/pull/171)).
- **Les analyses n'ont aucune liste d'exceptions.** Une faille élevée ou critique qui a un correctif arrête la
  publication jusqu'à ce que le correctif soit en place
  ([#392](https://github.com/Xerscope/Xerscope/pull/392),
  [#402](https://github.com/Xerscope/Xerscope/pull/402)).
- **Le délai de correction est fixé :** 7 jours pour une faille critique, 3 si elle est déjà exploitée
  ([#438](https://github.com/Xerscope/Xerscope/pull/438)), et 14 jours pour une faille élevée.
  [SECURITY.md](../SECURITY.md) (en anglais) donne les autres.
- **Le texte d'un planning n'est jamais cru sur parole.** Un nom d'activité ne peut ajouter ni lien ni code à
  une page ([#428](https://github.com/Xerscope/Xerscope/pull/428)). Sur un serveur, le navigateur ne peut
  charger que ce qui vient du site ([#396](https://github.com/Xerscope/Xerscope/pull/396)).
- **Les journaux peuvent partir vers une seconde machine**, qui les garde 90 jours et envoie un courriel après
  cinq connexions refusées à peu d'intervalle. Cette partie est facultative et demande un service de courriel
  ([#441](https://github.com/Xerscope/Xerscope/pull/441)).

*Exemple.* Sur un serveur, un visiteur qui envoie plus de 300 requêtes en une minute est refusé jusqu'à ce que
le compte redescende ([#134](https://github.com/Xerscope/Xerscope/pull/134)).

Pour le détail, lisez le [guide de déploiement pour l'informatique](it-deployment-guide.fr.md) et la
[référence de sécurité](security.md) (en anglais).

### Licence

Le 18 novembre 2026, la licence est passée d'Apache 2.0 à « tous droits réservés »
([#286](https://github.com/Xerscope/Xerscope/pull/286)). Demandez l'accord du titulaire des droits avant
d'utiliser, de copier ou de modifier le code.

## Peut-on se fier aux chiffres ?

### Ce qui a été comparé à une source extérieure

| Quoi | Comparé à | Résultat |
|---|---|---|
| Dates et marges | 359 plannings inventés, calculés par P6 Professional 23.12.1 et publiés par un autre projet | 54 492 valeurs sur 54 726 sont égales : 99,57 % ([#329](https://github.com/Xerscope/Xerscope/pull/329)) |
| Dates et marges | quatre exports P6 publics, de P6 5.0 à 25.12, sans travail commencé | les 26 100 valeurs sont égales, à la minute |
| Relations directrices | les dates que P6 a écrites sur 7 742 relations | toutes concordent ([#352](https://github.com/Xerscope/Xerscope/pull/352)) |
| P6 Check Schedule | un rapport de P6 Professional 26.8 sur un projet inventé de 14 activités | tous les comptes et toutes les listes concordent ([#80](https://github.com/Xerscope/Xerscope/pull/80)) |
| Dates et marges | MPXJ, un autre moteur de calcul | égales en dehors d'une liste de cas nommés ([cpm.md](cpm.md#validation), en anglais) |

Ces comparaisons sont des tests automatiques, lancés sur chaque pull request et à chaque changement de `main`.
Les 359 plannings forment 30 ensembles : un test retient la part atteinte sur chacun, et échoue si l'une
baisse ([#193](https://github.com/Xerscope/Xerscope/pull/193)). Les lignes du WBS qui résument leurs activités
(200 lignes, 1 200 valeurs) ne sont pas comparées, car xerscope ne les calcule pas.

### Comment le code est testé

- **Des exemples comptés à la main** donnent les valeurs attendues quand aucune source extérieure n'existe.
- **Des plannings tirés au hasard** vérifient des règles toujours vraies. Par exemple, une liste d'activités
  dans un autre ordre doit donner les mêmes résultats ([#197](https://github.com/Xerscope/Xerscope/pull/197)).
  Quand le réseau d'activités est abîmé exprès, le moteur doit le calculer ou le refuser en disant pourquoi
  ([#196](https://github.com/Xerscope/Xerscope/pull/196)).
- **Des fichiers abîmés** doivent être refusés avec un message clair, sans jamais arrêter l'application
  ([#132](https://github.com/Xerscope/Xerscope/pull/132),
  [#211](https://github.com/Xerscope/Xerscope/pull/211)).
- **Des erreurs sont introduites exprès** dans trois modules, pour mesurer combien les tests en attrapent
  ([#201](https://github.com/Xerscope/Xerscope/pull/201),
  [#202](https://github.com/Xerscope/Xerscope/pull/202)).
- **Les pages sont ouvertes dans un navigateur** pour chercher les défauts d'accessibilité
  ([#214](https://github.com/Xerscope/Xerscope/pull/214)).

### Ce qui n'est pas établi

- **P6 Professional 24 :** aucun résultat de cette version n'était disponible. Il y en avait des versions
  23.12 et 25.12.
- **P6 Professional 26.8 :** son rapport de contrôle et ses dates ont été comparés sur un seul projet de 14
  activités. Les règles de calcul tirées de la version 23.12 n'ont pas été mesurées sur elle.
- **Les 359 plannings sont inventés, par un seul générateur.** Une situation qu'il ne produit jamais n'est pas
  testée. Sur les 234 valeurs qui diffèrent, 189 sont des dates au plus tard et des marges totales.
- **DECM :** aucun résultat d'un autre outil ne confirme qui est compté dans chaque métrique.
- **Dates de Baseline :** les dates d'une Baseline séparée que P6 lit, selon chacune de ses options de valeur
  acquise, n'ont pas été confirmées dans P6.
- **Les deux vérifications hebdomadaires**, erreurs introduites et accessibilité, ont échoué sur `main` chaque
  fois qu'elles sont allées au bout, du 23 novembre au 21 décembre. Lancées à la main sur le travail de
  décembre, tard le 21 décembre, les deux ont réussi, celle de l'accessibilité après un premier échec. Ce
  travail est maintenant dans `main`, avec des modifications plus récentes, et elles n'ont pas tourné sur
  `main` depuis.
- **L'installation sur serveur :** les tests automatiques remplacent les services extérieurs. Ils ne couvrent
  ni un vrai réseau Tailscale, ni deux vraies machines pour les journaux.
- **macOS et Python 3.12 :** aucun test automatique ne tourne dessus. Sur Windows, les tests n'ouvrent pas
  l'application dans un navigateur.

La meilleure preuve est votre propre planning. Exportez un fichier juste après F9, puis lancez
`uv run xerscope recalc` dessus.

## Mois par mois

### Octobre 2026

À partir du 29 octobre, 9 pull requests fusionnées, et 23 autres sous la numérotation plus ancienne.

- 29 octobre : premier commit, puis la première comparaison avec les plannings calculés par P6 : 63,4 % de
  valeurs égales.
- 30 octobre : des corrections portent cette part à 89 % ([#2](https://github.com/Xerscope/Xerscope/pull/2)),
  et il n'y a plus qu'une seule installation sur serveur ([#4](https://github.com/Xerscope/Xerscope/pull/4)).

### Novembre 2026

341 pull requests fusionnées.

- Du 2 au 8 novembre : le Gantt redessiné ([#28](https://github.com/Xerscope/Xerscope/pull/28)), les
  téléchargements anonymisés ([#37](https://github.com/Xerscope/Xerscope/pull/37)), la page Audit
  ([#59](https://github.com/Xerscope/Xerscope/pull/59)), le rapport de P6 26.8
  ([#80](https://github.com/Xerscope/Xerscope/pull/80)), les Baselines en XML
  ([#138](https://github.com/Xerscope/Xerscope/pull/138)) et la première version d'Ask
  ([#141](https://github.com/Xerscope/Xerscope/pull/141)).
- Du 9 au 17 novembre : les images publiées seulement après les tests
  ([#171](https://github.com/Xerscope/Xerscope/pull/171)), beaucoup de nouveaux tests
  ([#194](https://github.com/Xerscope/Xerscope/pull/194) à
  [#197](https://github.com/Xerscope/Xerscope/pull/197)), et de longues fonctions découpées en étapes nommées,
  pour un code plus facile à lire ([#226](https://github.com/Xerscope/Xerscope/pull/226) à
  [#275](https://github.com/Xerscope/Xerscope/pull/275)).
- Du 18 au 22 novembre : la licence ([#286](https://github.com/Xerscope/Xerscope/pull/286)), l'Earned Schedule
  ([#308](https://github.com/Xerscope/Xerscope/pull/308)), l'analyse des retards
  ([#320](https://github.com/Xerscope/Xerscope/pull/320)), et 99,57 % de valeurs égales à P6
  ([#329](https://github.com/Xerscope/Xerscope/pull/329)).
- Du 23 au 30 novembre : les relations directrices ([#352](https://github.com/Xerscope/Xerscope/pull/352)), la
  page Tasks ([#360](https://github.com/Xerscope/Xerscope/pull/360)) et les passkeys
  ([#380](https://github.com/Xerscope/Xerscope/pull/380)).

### Décembre 2026

56 pull requests fusionnées jusqu'au 24 décembre, 14 h 56 UTC.

- Du 2 au 9 décembre : le service de connexion, corrigé après une première installation
  ([#386](https://github.com/Xerscope/Xerscope/pull/386),
  [#394](https://github.com/Xerscope/Xerscope/pull/394)), et l'analyse des images sans exception
  ([#392](https://github.com/Xerscope/Xerscope/pull/392)).
- 22 décembre : les rapports et les relevés de chantier
  ([#404](https://github.com/Xerscope/Xerscope/pull/404)), le rapport mensuel
  ([#407](https://github.com/Xerscope/Xerscope/pull/407)), puis la refonte visuelle, avec un nouveau menu, un
  nouveau Gantt et Trace Logic ([#409](https://github.com/Xerscope/Xerscope/pull/409)).
- 23 décembre : chaque mise à jour sur sa propre Baseline
  ([#417](https://github.com/Xerscope/Xerscope/pull/417)), l'hébergement sur un serveur Linux
  ([#418](https://github.com/Xerscope/Xerscope/pull/418)), et Ask comme un choix de filtres
  ([#426](https://github.com/Xerscope/Xerscope/pull/426)).
- 24 décembre : l'identité vérifiée par l'application ([#436](https://github.com/Xerscope/Xerscope/pull/436)),
  la confiance dans le SPI ([#439](https://github.com/Xerscope/Xerscope/pull/439)), les journaux sur une
  seconde machine ([#441](https://github.com/Xerscope/Xerscope/pull/441)), la comparaison des Baselines
  ([#444](https://github.com/Xerscope/Xerscope/pull/444)) et les Baselines gardées d'une mise à jour à la
  suivante ([#451](https://github.com/Xerscope/Xerscope/pull/451)). Après ce compte, à 15 h 20 UTC : la
  connexion chiffrée du visiteur se termine dans Caddy
  ([#450](https://github.com/Xerscope/Xerscope/pull/450)).

## Ce qui n'est pas encore fait

- **La version 1.0.** La première version publiée sera une version candidate, `v1.0.0-rc.1` : une version
  proposée pour une dernière vérification. Après elle, seuls des correctifs, des mises à jour de sécurité et
  de la documentation entrent jusqu'à la 1.0.0. La pull request qui la prépare est ouverte
  ([#414](https://github.com/Xerscope/Xerscope/pull/414)).
- **Absents du produit :** l'analyse d'impact temporel (l'effet d'un événement sur la date de fin), le
  nivellement des ressources, les chemins de marge multiples, les courbes de ressources et les coûts réels. Le
  travail se mesure d'abord en heures. Les coûts budgétés de P6 s'affichent sur demande
  ([#89](https://github.com/Xerscope/Xerscope/pull/89)).
- **La langue :** les pages de l'application sont en anglais. Ask lit le français, et le guide utilisateur
  existe dans les deux langues.

Les manques connus sont écrits à quatre endroits : le [backlog](backlog.md) (en anglais), les [limites du
guide utilisateur](user-guide.fr.md#limites), ce que le [calcul ne modélise pas](cpm.md#not-modelled) (en
anglais), et les [écarts connus de
l'hébergement](it-deployment-guide.fr.md#écarts-connus-et-risques-résiduels).
