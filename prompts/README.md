# Orbit — Feuille de route de développement par prompts

Point d'entrée de la chaîne de prompts qui conduit le projet **Orbit** depuis la validation des documentations jusqu'à une première version fonctionnelle et extensible, étape par étape, avec validation humaine obligatoire entre chaque étape.

Chaque fichier de ce répertoire est un **prompt autonome destiné à Mistral Vibe**. Les prompts sont exécutés un par un, dans l'ordre, et jamais enchaînés automatiquement : chaque prompt se termine par un compte rendu puis une attente de validation humaine.

---

## 1. Présentation

### 1.1 Objectif de la chaîne

- Transforme les documentations du projet en un **plan de développement exécutable** : chaque prompt réalise une étape précise, vérifiable, bornée.
- Garantit la **cohérence d'ensemble** : chaque prompt rappelle les règles fondamentales et vérifie ses prérequis avant d'agir.
- Garantit le **contrôle humain** : aucune étape n'est considérée comme terminée sans validation explicite.

### 1.2 Périmètre du projet

Orbit est un **Core Python générique de gestion de plugins** : il fournit les mécanismes (cycle de vie, permissions, stockage, événements, API HTTP, MCP, outils, supervision, UI) et n'implémente aucune logique métier. Toute fonctionnalité métier est un plugin.

### 1.3 Documents de référence (sources de vérité — ne jamais modifier)

| Ensemble | Emplacement | Rôle |
|---|---|---|
| Architecture technique | `documentation/architecture/` (README + 01–19) | Architecture du Core et du système de plugins ; journal des décisions `DEC-*` |
| Spécification UX/UI | `documentation/ui/` (README + 01–19) | Pages natives du Core UI, navigation, notifications, intégration des pages plugins ; décisions `UI-DEC-*`, règles `CUI-*` |
| Design system | `documentation/design-system/` (README, principles/, tokens/, foundations/, components/, patterns/, plugins/, accessibility/, validation/) | Source de vérité visuelle ; règles `TOKEN-*`, `COMP-*`, `PLUGIN-*`, checklist `V-01..V-37` |

Conventions de statut des décisions (identiques dans toute la documentation) :

- **VALIDATED** : contrainte, ne peut être remise en question que par une décision explicite du commanditaire.
- **PROPOSED** : recommandation à valider avant implémentation.
- **OPEN** : décision requise avant d'implémenter la partie concernée.

**Fichiers produits par la phase 00** (seuls autres documents lisibles par les prompts) :

- `prompts/reports/00-01-audit-report.md` — rapport d'audit croisé des documentations (produit par le prompt 00-01).
- `prompts/reports/decisions-journal.md` — journal consolidé des décisions tranchées avec le commanditaire (produit et tenu à jour par les prompts 00-02 et 00-03) — **référentiel des décisions pour tous les prompts**.
- `prompts/reports/documentation-corrections.md` — propositions de corrections des documentations, en attente de validation humaine (décision DEC-J05).
- `prompts/reports/development-conventions.md` — cadre technique transverse (structure de dépôt, outillage, tests, conventions, définition de « terminé »), figé par 00-03.
- `prompts/reports/interface-contracts-design.md` et `prompts/reports/view-descriptor-spec.md` — conceptions produites par les prompts 00-04 et 03-06.

Si un prompt entre en contradiction avec une décision VALIDATED des documentations ou du journal consolidé, c'est le prompt qui doit être corrigé — jamais la décision ignorée.

---

## 2. Règles transverses imposées à tous les prompts

Chaque prompt rappelle ces règles ; elles s'appliquent systématiquement.

1. **Arrêt obligatoire** : aucun prompt n'enchaîne sur l'étape suivante. Après le compte rendu, Vibe s'arrête et attend une validation humaine.
2. **Périmètre strict** : seules les tâches listées dans le prompt sont réalisées. Toute découverte nécessitant d'aller au-delà est signalée dans le compte rendu, jamais traitée silencieusement.
3. **Découverte ≠ autorisation** (ARCH-004) : toute invocation de capacité est autorisée au moment de l'invocation, sans cache.
4. **Pas de métier dans le Core** (ARCH-001) ; les plugins n'accèdent au Core qu'au travers du SDK (ARCH-002) ; aucune communication directe entre plugins (ARCH-003).
5. **Documentation intouchable** : `documentation/architecture/`, `documentation/ui/` et `documentation/design-system/` ne sont jamais modifiées. Une correction nécessaire passe par une proposition soumise à validation humaine.
6. **Qualité** : code lisible, typé, gestion explicite des erreurs, logs pertinents, interfaces publiques documentées, pas de sur-ingénierie. TDD chaque fois que pertinent.
7. **Git** : vérifier l'état du dépôt avant toute modification ; jamais de commit ni de push automatiques ; les commits sont réalisés après validation humaine.
8. **Modifications imprévues** : si une étape nécessite de modifier un composant d'une phase précédente, Vibe doit expliquer pourquoi, identifier les conséquences, proposer une correction, et demander une validation si la correction remet en cause une décision déjà validée (§8.3 du mandat de la feuille de route).
9. **Statuts d'étape** : **VALIDATED** (critères remplis) · **PARTIAL** (travail partiel, restes identifiés) · **BLOCKED** (problème empêchant de continuer) · **REJECTED** (refusé après revue humaine). Une étape BLOCKED n'est jamais considérée comme validée, et un prompt ne doit pas être exécuté si ses prérequis ne sont pas VALIDATED.
10. **Cadre technique transverse** : les prompts d'implémentation appliquent `prompts/reports/development-conventions.md` (structure de dépôt, outillage, tests, conventions de code et de commits, définition de « terminé »).

---

## 3. Format d'un prompt (gabarit canonique)

Chaque fichier de prompt suit ce gabarit (sections obligatoires) :

```markdown
# PROMPT <id> — <titre>

| | |
|---|---|
| **Identifiant** | <NN-MM> |
| **Phase** | <nom de la phase> |
| **Ordre** | <position dans la chaîne globale> |
| **Prérequis** | <identifiants des prompts devant être VALIDATED> |
| **Statut** | À faire |

## 1. Rappel du contexte projet
Deux à cinq phrases : ce qu'est Orbit, les règles ARCH-001..008 et les règles
de la phase concernées, utiles à l'exécution de CE prompt.

## 2. Objectif
Ce que l'étape produit, en une à trois phrases.

## 3. Prérequis à vérifier
Liste de vérifications concrètes à faire AVANT de commencer (fichiers,
composants, prompts VALIDATED). Si un prérequis manque : s'arrêter avec BLOCKED.

## 4. Documents à consulter
Chemins précis des documents (avec les sections pertinentes quand utile).

## 5. Tâches à réaliser
Liste ordonnée et bornée des tâches. C'est le cœur du prompt.

## 6. Contraintes techniques
Règles d'architecture et de qualité applicables (identifiants de règles),
décisions à respecter, interdits.

## 7. Fichiers et composants concernés
Arborescence cible ou composants touchés, quand déterminable.

## 8. Tests attendus
Types de tests (unitaires, intégration, contrat, cycle de vie, E2E) et
scénarios minimaux, y compris les cas d'échec.

## 9. Critères d'acceptation
Liste de conditions vérifiables, chacune en une phrase testable.

## 10. Validation humaine
- Ce que Vibe doit présenter dans le compte rendu (voir §4 ci-dessous).
- Les conditions VALIDATED / PARTIAL / BLOCKED pour cette étape.
- La mention explicite : « Vibe s'arrête ici et attend la validation humaine ;
  aucun prompt ultérieur ne doit être exécuté sans elle. »

## 11. Ne pas modifier
Liste explicite des interdits de l'étape (documentations, composants hors
périmètre, décisions validées).

## 12. Livrables et points de vigilance
Livrables attendus (fichiers et composants produits par l'étape, tests
associés), puis pièges connus, limites documentées, cas d'échec à ne pas
oublier.
```

### Contenu obligatoire du compte rendu (chaque prompt)

1. Statut proposé (VALIDATED / PARTIAL / BLOCKED / REJECTED après revue).
2. Résumé des changements.
3. Fichiers créés, modifiés, supprimés.
4. Architecture ou composants concernés.
5. Tests exécutés et résultats (y compris ceux qui échouent encore, le cas échéant).
6. Critères d'acceptation validés, avec la preuve correspondante.
7. Points restant à traiter (si PARTIAL).
8. Risques identifiés.
9. Décisions nécessitant une intervention humaine, le cas échéant.

---

## 4. Ordre d'exécution

Les phases se suivent dans l'ordre ; à l'intérieur d'une phase, les prompts se suivent dans l'ordre de leur numéro. Le détail des tâches est dans chaque fichier.

Convention de lecture des prérequis : au-delà des prompts VALIDATED, certains prompts exigent qu'une **décision tranchée figure dans `prompts/reports/decisions-journal.md`** (produit par 00-02). Sans cette décision, le prompt entre en BLOCKED ; c'est indiqué dans la colonne Prérequis ci-dessous et dans l'en-tête de chaque fichier.

### Phase 00 — Préparation du projet (aucun développement)

**Objectif** : auditer les documentations, trancher les décisions ouvertes, consolider la feuille de route. Aucun code.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 00-01 | Audit croisé des documentations | Auditer architecture ↔ UI ↔ design system : cohérences technique, fonctionnelle, système de plugins ; produire `prompts/reports/00-01-audit-report.md` | — |
| 00-02 | Décisions d'architecture | Trancher avec le commanditaire toutes les décisions PROPOSED (DEC-P*, UI-DEC-P*) et OPEN (OQ-*, UI-OQ-*, UI-EVOL-*) ; produire `prompts/reports/decisions-journal.md` | 00-01 VALIDATED |
| 00-03 | Feuille de route consolidée | Vérifier et ajuster la chaîne de prompts au regard de l'audit et des décisions ; figer la feuille de route technique | 00-02 VALIDATED |
| 00-04 | Conception des contrats d'interface | Spécifier le format des contrats d'interface (OQ-12, DIFFÉRÉE) et le mécanisme de résolution multi-fournisseurs (DEC-V30) ; produire `prompts/reports/interface-contracts-design.md` | 00-03 VALIDATED · exécution en parallèle des phases 01–02 · **obligatoire avant 05-01** |

**Validation nécessaire** : revue humaine du rapport d'audit et du journal des décisions ; accord explicite sur chaque décision tranchée.

### Phase 01 — Fondations du projet

**Objectif** : un Core minimal qui démarre et s'arrête proprement, avec configuration, logs, erreurs, stockage et bus d'événements.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 01-01 | Structure du projet et environnement | Arborescence, packaging, outilage (tests, lint, typage), version Python, conventions | 00-03 VALIDATED |
| 01-02 | Bootstrap du Core | Cycle de vie de l'application (démarrage/arrêt), câblage des composants, serveur HTTP minimal avec `/api/core/health` | 01-01 · décisions DEC-P01, DEC-P02 |
| 01-03 | Bus d'événements | Pub/sub mémoire typé, hiérarchique, non bloquant (DEC-P04, CORE-004/005) | 01-02 |
| 01-04 | Configuration | `config/orbit.toml`, schémas, validation pydantic, changement à chaud (CFG-001/002) | 01-02, 01-03 · décision DEC-P06 |
| 01-05 | Logs et gestion des erreurs | Logs structurés, corrélation, taxonomie d'erreurs, rotation (03 §6) | 01-02 |
| 01-06 | Stockage | StorageManager, base interne SQLite + migrations, espaces de données plugins (DEC-P05, STOR-*) | 01-02 · décisions DEC-P05, DEC-P09 |

**Validation nécessaire** : Core démarrable/arrêtable proprement, tests unitaires verts, revue de la structure.

### Phase 02 — Plugin System

**Objectif** : charger et gérer des plugins in-process sans les fonctionnalités avancées.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 02-01 | Schéma et validation du manifeste | JSON Schema `orbit.plugin.yaml`, cinq contrôles de validation (05) | 01-06 · décision DEC-P03 |
| 02-02 | Plugin Registry | Inventaire persistant des plugins et de leurs états | 02-01 |
| 02-03 | Plugin Loader | Import contrôlé, fabrique, `LoadedPlugin`, retrait des modules | 02-02 |
| 02-04 | Lifecycle Manager | Machine à états complète, timeouts, compensation (06) | 02-03, 01-03 |
| 02-05 | Pipeline d'installation | InstallationWatcher, anti-rebond, installation/désinstallation/mise à jour, dépendances env partagé (08) | 02-04 · décisions OQ-03, OQ-08 |
| 02-06 | PluginManager et tests d'intégration | Facade d'administration, diagnostics, scénarios d'intégration de bout en bout du système de plugins | 02-05 |

**Validation nécessaire** : un plugin factice passe install → active → stop → disable → uninstall dans les tests d'intégration.

### Phase 03 — Plugin SDK

**Objectif** : le contrat officiel Core ↔ plugins, validé par un plugin de démonstration.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 03-01 | Socle du SDK | Paquet `orbit.sdk`, PluginContext, identité, erreurs canoniques, logger, config, storage, resources, events, utilitaires de cycle de vie (07) | 02-06 |
| 03-02 | SDK UI et UiBridge | `ctx.ui.register_view` + UiBridge Core : registre de vues, validation namespace, publication des changements (15, PLUGIN-NAV-*) | 03-01 |
| 03-03 | Plugin de démonstration | Plugin `hello-world` (manifeste minimal, 05 §5.1) validant le SDK de bout en bout | 03-02 |
| 03-04 | Host Agent et IPC | Composant SDK `orbit.sdk.host`, JSON-RPC 2.0 sur stdio (`orbit.ipc/1`), protocole versionné (09 §4, DEC-P07) | 03-03 |
| 03-05 | RuntimeManager et mode subprocess | Spawn/arrêt des processus satellites, venv dédié, intégration au pipeline d'installation, rlimits (09, 16 §6) | 03-04 |
| 03-06 | Descriptif déclaratif des vues de plugins | Spécifier le descriptif déclaratif `orbit.view/1` (DEC-T10, isolation Shadow DOM DEC-J02) ; produire `prompts/reports/view-descriptor-spec.md` | 03-02 |

**Validation nécessaire** : le plugin de démonstration démarre via le SDK ; si subprocess est implémenté, le même plugin tourne aussi en subprocess.

### Phase 04 — Core UI et intégration des pages plugins

**Objectif** : construire l'interface native et valider la **première vertical slice** (voir §6).

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 04-01 | UI Host et design tokens | Scaffolding de l'UI Host (Vue 3 + TypeScript + Vite, `DEC-T01`), implémentation des tokens, cadre global LAYOUT-010, base a11y | 03-02 · décision OQ-02 (framework frontend — tranchée, `DEC-T01`) |
| 04-02 | Bibliothèque de composants | Implémentation du catalogue du design system utilisé par le Core UI (buttons, forms, feedback, tables, status, panels) | 04-01 |
| 04-03 | Navigation et recherche globale | Sidebar (5 sections Core + PLUGINS), routage interne, command palette, breadcrumbs (03) | 04-02 |
| 04-04 | API d'administration du Core | Endpoints `/api/core/*` (plugins, états, actions) + WebSocket d'événements `/api/core/events` (UI-OQ-05) | 04-01 |
| 04-05 | Dashboard | Page `/dashboard` : metric cards, activity feed, side panel état du système (04) | 04-03, 04-04 |
| 04-06 | Pages Plugins | Liste + détail plugin, transitions, installation, états d'erreur (05) | 04-05 |
| 04-07 | Intégration des vues de plugins | Rendu des pages plugins selon le descriptif déclaratif (03-06, DEC-T10, DEC-J02), entrées de navigation dynamiques, retrait à la désactivation, écrans de remplacement (15) | 04-06 · **03-06 VALIDATED** |
| 04-08 | Vertical slice — validation de bout en bout | Scénario complet de §6, testé manuellement et par tests E2E | 04-07 |
| 04-09 | Page Capacités | Page `/capabilities` : inventaire des capacités, distinction découverte/autorisation, filtres, détail par capacité (07, CUI-701..706) | 04-03, 05-04 |
| 04-10 | Page Logs | Page `/logs` : journal centralisé, recherche, filtrage, export, composant Log Viewer intégré (12, LOG-001..005) | 04-02, 01-05 |
| 04-11 | Page Paramètres | Page `/settings` : configuration Core, préférences UI, informations système, actions administratives (14) | 04-02, 01-04 |

**Validation nécessaire** : la vertical slice de §6 passe intégralement ; revue visuelle contre la checklist `V-01..V-37`. Les pages Capacités, Logs et Paramètres sont fonctionnelles et conformes.

### Phase 05 — Système de permissions

**Objectif** : le système centralisé d'autorisation, avec la distinction découverte ≠ autorisation appliquée partout.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 05-01 | Registres de capacités, d'autorisations et audit | CapabilityRegistry + AuthorizationRegistry + AuditLog append-only (11 §1–2, 12 §1/§6/§7) | 03-01 · **00-04 VALIDATED** (format des contrats, OQ-12/DEC-J04) |
| 05-02 | PermissionManager | Moteur d'évaluation, refus par défaut, vérification à chaque invocation dans les proxys, quotas (12) | 05-01 |
| 05-03 | Demandes d'accès | `request_access`, notification à l'utilisateur, consultation SDK (`ctx.permissions`) réelle, décisions journalisées (11 §4, 12 §5) | 05-02 |
| 05-04 | UI des permissions | Page `/permissions`, onglet Permissions du détail plugin, badges de demandes en attente (08) | 05-03, 04-06 |

**Validation nécessaire** : scénario complet découverte → demande → accord → invocation → révocation, avec audit.

### Phase 06 — Système d'outils

**Objectif** : catalogue centralisé des outils, activation par plugin, vérification à chaque usage.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 06-01 | ToolRegistry et ToolManager | Enregistrement, découverte, activation, invocation encadrée (schéma, timeout, quotas, audit) (14) | 05-02 |
| 06-02 | Outils natifs | Outils v1 du fournisseur virtuel `core` (périmètre décidé en 00-02, OQ-09) (14 §6) | 06-01 · décision OQ-09 |
| 06-03 | UI des outils | Page `/tools` : catalogue, détail, accès par consommateur, onglet accès par plugin (06) | 06-01, 04-06 |

**Validation nécessaire** : un plugin consomme un outil natif après autorisation explicite ; la révocation coupe l'usage suivant.

### Phase 07 — API Gateway

**Objectif** : exposition centralisée des API des plugins sur le serveur unique du Core.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 07-01 | Enregistrement et routage des routes | `ctx.api.register`, table de dispatch Core, résolution, conflits, versioning dans l'URL, découverte OpenAPI (10) | 03-01, 05-02 |
| 07-02 | Authentification et autorisation | Jeton local + clés nommées (OQ-05), principaux `http-client:*`, refus par défaut, quotas, audit (10 §8) | 07-01 · décision OQ-05 |
| 07-03 | UI de l'API Gateway | Page `/api` : routes, erreurs récentes, découverte, principaux externes (09) | 07-02, 04-06 |

**Validation nécessaire** : une route de plugin est invoquée depuis l'extérieur avec authentification ; une exception plugin ne fuit jamais (API-ERR-001/002).

### Phase 08 — MCP Gateway

**Objectif** : interopérabilité MCP — Orbit serveur MCP et consommateur de serveurs MCP externes.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 08-01 | Exposition MCP | Serveur MCP `orbit-mcp` (transport selon décision OQ-05), enregistrement tools/resources/prompts des plugins, découvertes filtrées, clients `mcp-client:*` (13 §1–3, §6) | 05-02 · décision OQ-05 |
| 08-02 | Consommation MCP externe | `ctx.mcp.connect_external`, sessions par plugin, permissions `mcp:consume:*`, intégration des secrets (13 §4) | 08-01, 05-03 · décision OQ-07 |
| 08-03 | UI MCP | Page `/mcp` : exposition, serveurs externes, clients, erreurs (10) | 08-02, 04-06 |

**Validation nécessaire** : un client MCP externe voit et invoque un outil de plugin autorisé ; un plugin consomme un serveur MCP externe dont la session est arrêtée au Stop du plugin.

### Phase 09 — Notifications

**Objectif** : système central de notifications avec persistance, demandes d'action et intégration plugins.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 09-01 | NotificationCenter côté Core | Composant `INotificationCenter` (UI-EVOL-01), persistance, API SDK `notify`, priorités, anti-spam (13 §1–3, §5–7) | 03-01 · décision UI-EVOL-01 |
| 09-02 | Demandes d'action | Cycle de vie des demandes (pending/accepted/rejected/expired/cancelled), réponse relayée au plugin, expiration, annulation (13 §4–5, §8) | 09-01 · décision UI-EVOL-02 |
| 09-03 | UI des notifications | Centre de notifications, toasts, modale critique, page `/notifications`, réglages (13) | 09-02, 04-03 |

**Validation nécessaire** : une notification informative et une demande d'action critiques suivent leur cycle de vie complet, persistent aux redémarrages, et la réponse est relayée au plugin.

### Phase 10 — Monitoring et supervision avancée

**Objectif** : santé, incidents, redémarrages et désactivations automatiques, exposés dans l'UI.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 10-01 | HealthMonitor | Politiques de santé, heartbeat, machine d'incidents, restart/auto-disable, historique (16) | 02-04 (si 09-01 n'est pas encore VALIDATED, l'auto-disable émet un événement seul au lieu d'une notification) |
| 10-02 | UI de monitoring | Page `/monitoring`, indicateurs du header, temps réel, liens croisés (11) | 10-01, 04-04 |

**Validation nécessaire** : un plugin défaillant (timeout, exception, heartbeat manquant) suit alert → restart → auto-disable avec notifications et historique.

### Phase 11 — Sécurité et durcissement

**Objectif** : vérifier et renforcer les mécanismes de sécurité documentés (17).

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 11-01 | Identité et secrets | Jetons d'identité effectifs (DEC-P08), masquage des secrets partout, `ctx.secrets` chiffré (OQ-07), protection des canaux IPC/MCP | 05-02, 08-02 · décision OQ-07 |
| 11-02 | Audit de sécurité | Revue systématique : validation des entrées, refus par défaut vérifiés, audit complet, rapport de limitations honnête (ARCH-007), plan de mitigations | 11-01, 05–10 |

**Validation nécessaire** : rapport d'audit de sécurité avec écarts traités ou assumés, validé par le commanditaire.

### Phase 12 — Validation globale

**Objectif** : démontrer qu'Orbit est réellement extensible, sans modification du Core.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 12-01 | Plugin complet d'exemple | Plugin de référence exposant API + outils + vues + événements et consommant des capacités d'autres plugins, via le SDK uniquement | 06-02, 07-01, 08-03, 09-03 |
| 12-02 | Suite de tests globale | Tests E2E, cycle de vie, permissions, compatibilité, résistance et récupération après erreur | 12-01 |
| 12-03 | Documentation développeur | Guide de l'auteur de plugin, conventions, récapitulatif des contrats, exemple de mise à jour de plugin | 12-02 |
| 12-04 | Validation du versionnage et de la compatibilité | Validation SemVer 2.0.0 pour Core/SDK/plugins/capacités, compatibilité Core↔plugins, migrations de manifestes et données (18, COMPAT-001..005) | 12-01, 12-02, 01-04, 02-01 |

**Validation nécessaire** : la suite de tests passe ; un développeur externe peut écrire un plugin en suivant la seule documentation développeur ; le versionnage et la compatibilité sont conformes.

### Phase 13 — Clients optionnels et déploiement

**Objectif** : implémenter les clients optionnels (desktop) et finaliser l'infrastructure de build/déploiement. Cette phase est **optionnelle** et peut être executée après la validation globale du Core.

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 13-01 | Infrastructure de build et déploiement | Build du Core (wheel), build de l'UI web, déploiement statique par le Core, préparation des assets desktop (09) | 01-01, 04-01, 04-08, 12-01 |
| 13-02 | Client desktop Tauri 2 | Client desktop optionnel, même code frontend que l'UI web, connexion loopback, capacités hôte (démarrage Core, accès fichiers) (05) | 04-01, 04-08, 07-01, 13-01, DEC-T03 |

**Validation nécessaire** : infrastructure de build fonctionnelle ; client desktop opérationnel sur au moins une plateforme.

---

## 5. Graphe des dépendances

Le cœur critique est **00 → 01 → 02 → 03 → 04** (la vertical slice). Ensuite, les phases 05 à 09 touchent toutes des composants partagés (registres, SDK, UI) et sont recommandées séquentielles ; deux éléments sont parallélisables :

- le côté Core des **notifications** (09-01, 09-02) peut être développé en parallèle des phases 06–08 (il ne partage que le SDK et l'UI) ;
- le **HealthMonitor** (10-01) ne dépend que de la phase 02 et peut être développé en parallèle des phases 05–09. Seule réserve : à l'auto-disable, il notifie l'utilisateur via le NotificationCenter si 09-01 est validé, sinon il émet un événement seul et le signale explicitement dans son compte rendu — le branchement définitif sur le NotificationCenter est alors fait en 09-01.

```mermaid
flowchart TB
    P00["Phase 00 — Préparation\n(audit, décisions, roadmap)"]
    P01["Phase 01 — Fondations"]
    P02["Phase 02 — Plugin System"]
    P03["Phase 03 — Plugin SDK"]
    P04["Phase 04 — Core UI\n+ vertical slice"]
    P05["Phase 05 — Permissions"]
    P06["Phase 06 — Outils"]
    P07["Phase 07 — API Gateway"]
    P08["Phase 08 — MCP Gateway"]
    P09["Phase 09 — Notifications"]
    P10["Phase 10 — Monitoring"]
    P11["Phase 11 — Sécurité"]
    P12["Phase 12 — Validation globale"]
    P13["Phase 13 — Clients optionnels\n+ déploiement"]

    P00 --> P01 --> P02 --> P03 --> P04 --> P05
    P05 --> P06 --> P07 --> P08
    P08 --> P11 --> P12
    P05 -.-> P09
    P09 --> P12
    P02 -.-> P10
    P10 --> P11
    P04 -. "UI des pages" .-> P05
    P05 -.-> P06
    P12 --> P13
```

Points d'attention sur les dépendances :

- **00-04** (conception des contrats d'interface, OQ-12/DEC-J04) s'exécute en parallèle des phases 01–02 et doit être VALIDATED avant **05-01** — il n'ajoute aucune arête au chemin critique.
- **03-06** (descriptif déclaratif des vues, DEC-T10/DEC-J02) s'intercale entre 03-02 et la phase 04 : **04-07** en dépend directement.
- Les prompts à interface UI (05-04, 06-03, 07-03, 08-03, 09-03, 10-02, 04-09, 04-10, 04-11) dépendent tous du socle UI (04-01 à 04-04) et des pages Plugins (04-06) pour la cohérence des liens croisés (CUI-106).
- Les phases 05→06→07→08 sont séquentielles car elles construisent sur les mêmes registres (AuthorizationRegistry, CapabilityRegistry) et le même mécanisme de proxys SDK (CORE-006).
- La phase 11 doit venir après les phases 05–10 : elle audite l'existant plutôt que d'anticiper.
- La **phase 13 est optionnelle** : elle nécessite la validation complète des phases 00–12 et dépend de décisions technologiques supplémentaires (ex. DEC-T03 pour le client desktop). Elle peut être différée sans impacter le Core.

---

## 6. Première vertical slice (fin de phase 04, prompt 04-08)

La vertical slice valide le parcours fondamental d'Orbit avec le strict minimum de composants. Elle ne nécessite **ni** permissions complètes, **ni** MCP, **ni** API Gateway des plugins, **ni** notifications. Son architecture doit toutefois permettre leur ajout ultérieur sans réécriture.

**Composants minimaux requis** : bootstrap du Core (01-02), bus d'événements (01-03), configuration (01-04), logs/erreurs (01-05), stockage interne (01-06), manifeste + registre + loader + lifecycle + watcher (02-01 à 02-05), PluginManager (02-06), socle du SDK (03-01), UiBridge/`ctx.ui` (03-02), plugin `hello-world` (03-03), UI Host + tokens (04-01), composants (04-02), navigation (04-03), API d'administration + WebSocket (04-04).

**Parcours validé** :

1. **Démarrage** — Orbit Core démarre, les composants fondamentaux sont initialisés, les plugins sont recherchés.
2. **Découverte** — le plugin `hello-world` est découvert dans `plugins/`, son manifeste est validé, il est enregistré.
3. **Chargement** — le plugin est chargé, `on_initialize` et `on_start` s'exécutent, son état est correctement suivi.
4. **Intégration UI** — le plugin enregistre une page (`ctx.ui.register_view`), la page apparaît dans la navigation, l'utilisateur peut l'ouvrir.
5. **Désactivation** — l'utilisateur désactive le plugin ; le cycle de vie s'exécute correctement ; la page disparaît de la navigation et devient inaccessible (écran de remplacement).
6. **Redémarrage** — Orbit redémarre ; le plugin conserve son état d'installation (désactivé) ; le système retrouve un état cohérent.

---

## 7. Suivi de progression

Statuts possibles : **À faire** · **En cours** · **VALIDATED** · **PARTIAL** · **BLOCKED** · **REJECTED**.

Règle : un prompt ne passe à VALIDATED qu'après revue humaine explicite. Le fait qu'un prompt soit rédigé dans ce répertoire ne le rend pas terminé.

| Prompt | Phase | Statut | Validation |
|---|---|---|---|
| 00-01 | Préparation | VALIDATED | 2026-11-29 (revue du rapport d'audit + arbitrages du commanditaire) |
| 00-02 | Préparation | VALIDATED | 2026-11-29 (journal consolidé §2 DEC-J01..J05 revu et approuvé) |
| 00-03 | Préparation | VALIDATED | 2026-11-29 (conventions et feuille de route revues et approuvées) |
| 00-04 | Préparation | VALIDATED | 2026-11-29 (contrats d'interface revus lors de l'exécution de 03-01..05-01) |
| 01-01 | Fondations | VALIDATED | 2026-11-29 (commit d5abdd5 ; revue déléguée à l'orchestrateur) |
| 01-02 | Fondations | VALIDATED | 2026-11-29 (bootstrap, CLI, serveur HTTP, 48 tests verts) |
| 01-03 | Fondations | VALIDATED | 2026-11-29 (bus d'événements typé, 99 tests verts) |
| 01-04 | Fondations | VALIDATED | 2026-11-29 (ConfigurationManager TOML/pydantic, hot-reload, 154 tests verts) |
| 01-05 | Fondations | VALIDATED | 2026-11-29 (LoggingSystem stdlib, corrélation, rotation, erreurs structurées, 220 tests verts) |
| 01-06 | Fondations | VALIDATED | 2026-11-29 (StorageManager, orbit.db + migrations, KV, 283 tests verts) |
| 02-01 | Plugin System | VALIDATED | 2026-11-29 (schéma manifeste v1 + 5 contrôles, 396 tests verts) |
| 02-02 | Plugin System | VALIDATED | 2026-11-29 (PluginRegistry persistant, 15 états, 437 tests verts) |
| 02-03 | Plugin System | VALIDATED | 2026-11-29 (PluginLoader, import contrôlé, 472 tests verts) |
| 02-04 | Plugin System | VALIDATED | 2026-11-29 (LifecycleManager, machine à états, 543 tests verts) |
| 02-05 | Plugin System | VALIDATED | 2026-11-29 (watcher + pipeline installation, 626 tests verts) |
| 02-06 | Plugin System | VALIDATED | 2026-11-29 (PluginManager facade + CLI plugins, 651 tests verts) |
| 03-01 | Plugin SDK | VALIDATED | 2026-11-29 (socle SDK, PluginContext, commit 169100b..cf0ce32) |
| 03-02 | Plugin SDK | VALIDATED | 2026-11-29 (UiBridge + ctx.ui, commit 169100b) |
| 03-03 | Plugin SDK | VALIDATED | 2026-11-29 (plugin démo hello-world, commit cf0ce32) |
| 03-04 | Plugin SDK | VALIDATED | 2026-11-30 (revue déléguée à l'orchestrateur ; tests make test verts) |
| 03-05 | Plugin SDK | VALIDATED | 2026-11-30 (revue déléguée à l'orchestrateur ; tests make test verts) |
| 03-06 | Plugin SDK | VALIDATED | 2026-11-30 (revue déléguée à l'orchestrateur ; spécification exploitable par 04-07) |
| 04-01 | Core UI | VALIDATED | 2026-11-30 (revue déléguée à l'orchestrateur ; tests frontend et make test verts) |
| 04-02 | Core UI | PARTIAL | 2026-11-30 (46 composants livrés + vitrine `?gallery`, 94 tests frontend verts, `make test` 797 verts ; Agent/Task/Build Status et Execution Timeline différés à 10-02) |
| 04-03 | Core UI | VALIDATED | 2026-12-02 (sidebar 5 sections + PLUGINS, routage interne, command palette, raccourcis/aide, pages Not authorized/Not found ; 118 tests frontend verts, `make test` 797 verts ; `Cmd/Ctrl+F` volontairement non lié, aucune zone de contenu en 04-03) |
| 04-04 | Core UI | VALIDATED | 2026-11-29 (API admin /api/core/* + WS events + auth loopback, 852 tests verts) |
| 04-05 | Core UI | VALIDATED | 2026-11-29 (page dashboard complète, 161 tests UI verts) |
| 04-06 | Core UI | VALIDATED | 2026-11-29 (pages plugins + installation zip, API étendue, 876 tests verts) |
| 04-07 | Core UI | VALIDATED | 2026-11-29 (rendu orbit.view/1 Shadow DOM + navigation dynamique, 892 pytest + 236 vitest) |
| 04-08 | Core UI | VALIDATED | 2026-11-29 (vertical slice E2E vrais processus, make demo-slice, 915 pytest + 245 vitest) |
| 04-09 | Core UI | À faire | Non validé |
| 04-10 | Core UI | À faire | Non validé |
| 04-11 | Core UI | À faire | Non validé |
| 05-01 | Permissions | VALIDATED | 2026-11-29 (registres capacités/autorisations/audit + SDK 1.1.0, 1001 tests verts) |
| 05-02 | Permissions | VALIDATED | 2026-11-29 (PermissionManager no-cache + CORE-006 + quotas, 1035 tests verts) |
| 05-03 | Permissions | VALIDATED | 2026-11-29 (AccessRequestRegistry + API admin + SDK 1.2.0, 1081 tests verts) |
| 05-04 | Permissions | À faire | Non validé |
| 06-01 | Outils | À faire | Non validé |
| 06-02 | Outils | À faire | Non validé |
| 06-03 | Outils | À faire | Non validé |
| 07-01 | API Gateway | À faire | Non validé |
| 07-02 | API Gateway | À faire | Non validé |
| 07-03 | API Gateway | À faire | Non validé |
| 08-01 | MCP Gateway | À faire | Non validé |
| 08-02 | MCP Gateway | À faire | Non validé |
| 08-03 | MCP Gateway | À faire | Non validé |
| 09-01 | Notifications | À faire | Non validé |
| 09-02 | Notifications | À faire | Non validé |
| 09-03 | Notifications | À faire | Non validé |
| 10-01 | Monitoring | À faire | Non validé |
| 10-02 | Monitoring | À faire | Non validé |
| 11-01 | Sécurité | À faire | Non validé |
| 11-02 | Sécurité | À faire | Non validé |
| 12-01 | Validation globale | À faire | Non validé |
| 12-02 | Validation globale | À faire | Non validé |
| 12-03 | Validation globale | À faire | Non validé |
| 12-04 | Validation globale | À faire | Non validé |
| 13-01 | Clients optionnels | À faire | Non validé |
| 13-02 | Clients optionnels | À faire | Non validé |

---

## 8. Règles d'utilisation

1. **Lire ce README** — en particulier la phase concernée et les règles transverses (§2).
2. **Identifier le prochain prompt à réaliser** : le premier prompt de la séquence dont le statut n'est pas VALIDATED dans le tableau de suivi (§7).
3. **Vérifier ses prérequis** : tous les prompts listés dans sa ligne « Prérequis » (et dans sa section « Prérequis à vérifier ») doivent être VALIDATED. Sinon, exécuter d'abord les prompts manquants — ou corriger la feuille de route si l'ordre est erroné.
4. **Transmettre le prompt à Vibe** : donner le contenu intégral du fichier (Vibe doit pouvoir travailler sans lire les autres prompts).
5. **Examiner le compte rendu** : vérifier les critères d'acceptation un par un, exécuter les tests si nécessaire, inspecter le code.
6. **Valider ou demander des corrections** : en cas de correction, redonner le même prompt avec les observations ; en cas de rejet, mettre à jour le statut REJECTED et la feuille de route.
7. **Mettre à jour le tableau de suivi (§7)** et passer au prompt suivant uniquement après validation.

En cas de divergence entre un prompt et les documentations de référence : les documentations font foi ; le prompt doit être corrigé via le prompt 00-03 (ou une mise à jour explicitement validée).
