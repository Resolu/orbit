# 01 — Vision et principes architecturaux

Statuts : **VALIDATED** = contrainte du commanditaire · **PROPOSED** = recommandation à valider · **OPEN** = décision requise (voir [19-open-questions.md](19-open-questions.md)).

## 1. Vision

Orbit est un **hôte de plugins**. Sa valeur ne réside pas dans ses fonctionnalités propres mais dans sa capacité à accueillir, exécuter, superviser et sécuriser des plugins hétérogènes avec un modèle unique et prévisible :

- un **contrat unique** entre Core et plugins (manifeste + SDK) ;
- des **mécanismes transverses** fournis une seule fois (cycle de vie, permissions, stockage, événements, HTTP, MCP, outils, logs, supervision) ;
- une **séparation stricte** entre découverte, autorisation et exécution ;
- un **modèle de consommation par contrats d'interface** : toute fonctionnalité — technique ou métier — est demandée au travers d'un contrat standardisé, sans connaître son fournisseur (ARCH-009, [11](11-capability-system.md)).

La métaphore fondatrice est astronomique : le Core est le référentiel inertiel autour duquel les plugins gravitent ; il ne décide de rien pour eux, mais il fournit la gravité (le contrat) qui les maintient dans un système cohérent.

## 2. La règle architecturale fondamentale

> **ARCH-001 (MUST, VALIDATED — DEC-V06)** : Orbit Core ne doit pas implémenter de concepts métier. Toute fonctionnalité métier doit être implémentée par un plugin. L'ajout d'une nouvelle fonctionnalité métier ne doit jamais nécessiter de modification du Core.

### 2.1 Ce qui est métier (donc interdit au Core)

| Concept | Traitement |
|---|---|
| Agents IA, prompts, modèles | Plugin |
| Workflows, pipelines | Plugin |
| Gestion de projets, tickets | Plugin |
| Intégrations GitHub, Jira, GitLab… | Plugin |
| Dashboard CI, monitoring de builds | Plugin |
| Toute notion de « tâche », « utilisateur externe », « dépôt »… | Plugin |

Test de qualification : si une notion peut être renommée sans casser le mécanisme qui la porte, c'est du métier. « Un plugin déclare une route » est mécanique ; « un build CI échoue » est métier.

### 2.2 Ce qui est mécanique (donc du ressort du Core)

Chargement et cycle de vie des plugins · registres (plugins, capacités, autorisations, outils) · permissions et vérification d'accès · configuration · stockage isolé · événements internes · serveur HTTP unique et routage · passerelle MCP · catalogue d'outils · logs centralisés · supervision et santé · intermédiation des fonctionnalités par contrats d'interface.

Cas limite assumé : les **outils natifs** (lecture de fichiers, requêtes HTTP…) suggérés par le commanditaire ressemblent à des fonctionnalités. Ils sont traités comme des **plugins internes fournis par le Core** (DEC-P12) : même contrat de capacité, même modèle d'activation, aucun chemin de code privilégié. Le Core « fournit » ces outils via un fournisseur virtuel d'identifiant `core`, mais les mécanismes sont identiques à ceux d'un plugin tiers. Cela évite de créer deux systèmes parallèles et respecte ARCH-001 dans l'esprit : le mécanisme est générique, les outils eux-mêmes sont activables/désactivables et pourraient être extraits en plugins sans changement d'architecture.

## 3. Principes directeurs

### P1 — Contrats d'abord, implémentation ensuite

Toute interaction Core ↔ plugin et plugin ↔ plugin passe par des contrats explicites : manifeste, SDK, définitions de capacités. Le Core évolue librement derrière ces contrats.

### P2 — Découverte ≠ autorisation (ARCH-004)

Un plugin peut **voir** qu'une capacité existe (pour permettre à l'utilisateur de demander l'accès) sans avoir le **droit** de l'utiliser. L'autorisation est vérifiée à chaque invocation, jamais mise en cache au-delà de la durée d'une invocation, et révocable immédiatement.

### P3 — Pas de communication directe entre plugins (ARCH-003, DEC-V13)

Aucun import inter-plugins, aucun état partagé. Toute interaction passe par les registres contrôlés (capacités, outils, MCP, événements), ce qui permet à Orbit de journaliser, autoriser et révoquer.

### P4 — Le Core est remplaçable derrière le SDK (ARCH-002)

Un plugin ne dépend jamais de l'implémentation interne du Core, seulement de l'Orbit SDK versionné. Le Core peut être réécrit, réorganisé ou optimisé sans casser l'écosystème.

### P5 — Générique avant spécialisé

Le Core refuse les hooks spécifiques (« hook pour les plugins qui font du CI »). Un besoin nouveau passe par un nouveau **type de capacité générique** ou une extension du SDK, pas par une exception dans le Core. Si un cas d'usage exige une exception, c'est un signal que le contrat est sous-générique — il faut le faire évoluer, pas contourner.

### P6 — Raisonnable à développer et maintenir

Pas de micro-noyau extensible par réflexion, pas d'usine à abstractions. Nombre de composants du Core borné à la liste des responsabilités attendues (03). Chaque abstraction doit payer son coût : deux implémentations concrètes prévisibles, ou une exigence de sécurité/perf explicite.

### P7 — L'échec est un état de première classe

Tout plugin peut échouer à n'importe quelle étape de son cycle de vie. Chaque transition documentée dans [06-plugin-lifecycle.md](06-plugin-lifecycle.md) définit ses erreurs possibles et l'état d'échec résultant. Le Core ne suppose jamais qu'un plugin se comporte bien.

### P8 — Sécurité honnête (ARCH-007)

Le modèle d'exécution Python partagé n'est **pas** une sandbox. Les permissions d'Orbit contrôlent l'accès aux **mécanismes exposés par le SDK** ; elles ne peuvent pas empêcher un code malveillant in-process d'accéder à la mémoire du processus. Les garanties réelles, et les mitigations, sont documentées sans enjolivement dans [17-security.md](17-security.md).

### P9 — L'identité visuelle est un contrat du Core

Les interfaces suivent `documentation/design-system/`. Le manifeste déclare les vues, routes et entrées de navigation du plugin (PLUGIN-NAV-001, V-36) ; le SDK expose l'API de design `orbit.ui` (PLUGIN-API-001). Le Core est responsable de l'application de ce contrat côté hôte.

### P10 — Toute consommation passe par un contrat d'interface (ARCH-009)

Un plugin n'utilise jamais directement un fournisseur — qu'il s'agisse d'un service du Core (stockage, journalisation, événements, HTTP…) ou d'une fonctionnalité portée par un autre plugin. Toute consommation s'adresse à un **contrat d'interface standardisé** : une convention commune, indépendante des implémentations, que le Core met en relation avec des **capabilities** concrètes. Plusieurs fournisseurs peuvent réaliser un même contrat ; le remplacer n'impose aucune modification du consommateur tant que le contrat reste compatible. Le Core est à la fois l'**intermédiaire** de ces échanges (découverte, mise en relation, autorisation, acheminement) et le **fournisseur par défaut** des contrats techniques génériques — sans jamais y porter de métier (ARCH-001). La distinction contrat / capability / provider / consumer est détaillée dans [11](11-capability-system.md) ; les choix techniques (format, résolution, gouvernance) sont des questions ouvertes (OQ-11 à OQ-15).

## 4. Contraintes architecturales VALIDATED

| Contrainte | Conséquence architecturale |
|---|---|
| Python partout (DEC-V01) | Un seul langage de contrat ; SDK natif ; typage progressif obligatoire dans les contrats publics |
| Exécution in-process par défaut (DEC-V02) | Supervision best-effort dans le processus partagé ; permissions ≠ sandbox ; risque de crash natif accepté et documenté |
| Subprocess + virtualenv optionnels (DEC-V03, DEC-V04) | Un canal IPC documenté et un protocole de proxy SDK ; les capacités doivent être exposables indépendamment du mode d'exécution |
| Pas de Dependency Manager dans le Core (DEC-V05) | La résolution/installation des dépendances Python est une responsabilité du système d'installation (08) et d'exécution (09), traitée avant le chargement, pas par un composant Core à part entière |
| Serveur HTTP unique (DEC-V07) | Les plugins n'ouvrent jamais de port ; le routage, l'auth et la versioning d'API sont des services du Core |
| Un plugin = un dossier (DEC-V08) | Pas de paquet Python installé dans l'environnement pour les plugins in-process ; import dynamique contrôlé par le Loader |
| Données séparées du dossier du plugin (DEC-V17) | Répertoire de données dédié par plugin ; désinstallation ≠ perte de données |

## 5. Non-objectifs (v1)

- **Isolation forte type sandbox** (seccomp, WASM, conteneurs par plugin) : hors périmètre v1 ; subprocess reste une isolation « de commodité », pas une garantie de sécurité (17).
- **Marketplace / distribution automatisée** : l'installation est un dossier copié (DEC-V08). Un canal de distribution est OPEN (OQ-03).
- **Multi-tenant, multi-utilisateur fin** : un Orbit sert un poste/un utilisateur ; l'auth de l'API est OPEN (OQ-05).
- **Haute disponibilité, clustering** : Orbit est un framework local/déployé simplement, pas un service distribué.

## 6. Questions ouvertes liées

- Version minimale de Python (OQ-01) — conditionne le SDK et le gestionnaire de dépendances.
- UI Host (OQ-02) — conditionne la forme concrète de `orbit.ui`.
- Multi-instance (OQ-10, DEC-V28 : un Orbit par utilisateur, multi-accès simultanés) — conditionne l'identité des plugins et le stockage des permissions.

## 7. Registre des règles de ce document

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| ARCH-001 | Pas de concept métier dans le Core | MUST | VALIDATED |
| ARCH-002 | Accès au Core uniquement via le SDK | MUST | VALIDATED (implicite §8 du mandat) |
| ARCH-003 | Pas de communication directe entre plugins | MUST | VALIDATED |
| ARCH-004 | Découverte ≠ autorisation | MUST | VALIDATED |
| ARCH-005 | Nouvelle fonctionnalité métier sans modification du Core | MUST | VALIDATED |
| ARCH-006 | Données persistantes séparées du dossier du plugin | MUST | VALIDATED |
| ARCH-007 | Les permissions ne sont pas une sandbox | MUST | VALIDATED |
| ARCH-008 | Le journal des décisions fait autorité | MUST | PROPOSED |
| ARCH-009 | Toute consommation de fonctionnalité passe par un contrat d'interface ; un consommateur ne dépend pas de l'identité d'un fournisseur | MUST | PROPOSED |
