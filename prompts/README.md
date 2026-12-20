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
| 13-03 | Paquet Linux du Core (`.deb`) | Paquet Debian installant `orbit` à un chemin stable (venv applicatif), sans toucher aux données utilisateur | 13-01, 01-01 |
| 13-04 | Desktop : résolution Core + détection disponibilité | Résolution robuste du binaire Core (ORBIT_CORE_BIN/PATH/chemins connus) et UI Start/Stop cohérente quand un Core est déjà joignable | 13-02 (infra livrée), 04-04, 13-01 |

**Validation nécessaire** : infrastructure de build fonctionnelle ; client desktop opérationnel sur au moins une plateforme.

### Phase 15 — Extensibilité de l'UI des plugins

**Objectif** : permettre à un plugin d'exposer l'interface qu'il veut (déclaratif enrichi ou web sandboxé), avec actions, publication par le SDK et configuration éditable. Décision du commanditaire du 2026-12-18 : modèle **hybride**, le Host n'exécute jamais le code du plugin (iframe sandboxée à origine opaque en mode web).

| Prompt | Titre | Objectif | Prérequis |
|---|---|---|---|
| 15-01 | Conception : UI web possédée par les plugins | Spécifier le modèle hybride, le pont `orbit.ui.bridge/1`, le modèle de menace, les propositions de correction documentaire | 13-01 · 04-07 · 07-02 · 09-03 · 11-02 |
| 15-02 | Manifeste et SDK : déclaration d'une vue web | `renderer: web`, page d'entrée, capacités du pont, validation, UiBridge, `ctx.ui.register_view` | 15-01 · 03-02 · 02-01 |
| 15-03 | Ticket de session et service des assets | Session web courte, service statique confiné, runtime du pont et tokens, révocation au Stop | 15-02 · 13-01 · 07-02 |
| 15-04 | Hôte UI sandboxé et pont | Iframe sandboxée, handshake `MessageChannel`, validation, limites, cycle de vie, thème | 15-03 · 04-07 |
| 15-05 | Services du pont et permissions | Thème, navigation, notifications, dialogues, événements, API, config, presse-papiers | 15-04 · 09-03 · 07-02 |
| 15-06 | Registre d'actions de vue | `ctx.ui.register_action`, dispatch `invoke` encadré (permission, timeout, audit, IPC) | 15-02 · 05-02 · 07-02 |
| 15-07 | Publication de vue par le SDK | `ctx.ui.publish_view`, révisions Core, payloads bornés, reprise après redémarrage | 15-02 · 15-06 · 03-05 |
| 15-08 | `orbit.view/2` : schéma et validation Core | Graphiques, Metric Card, Tabs, Columns, Markdown sûr, formulaires éditables | 15-07 · 03-06 · 04-07 |
| 15-09 | Rendu UI de `orbit.view/2` | Types, revalidation Host, `DsChart`, `DsTabs`, `DsMarkdown`, mapping des nœuds | 15-08 · 04-07 · 04-02 |
| 15-10 | Configuration éditable | Écriture validée/atomique, routes admin, `ctx.config.save`, formulaire de configuration | 15-09 · 01-04 · 04-11 · 05-02 |
| 15-11 | Plugin de référence et validation | Plugin `ui-lab` (v2 + web), E2E réels, isolation, doc développeur, validation de phase | 15-10 · 12-03 · 12-02 |

**Validation nécessaire** : un plugin de référence affiche ses deux modes, agit, se configure et reste isolé ; suite complète verte ; revue de la checklist design system sur les nouveaux composants.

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
| 04-09 | Core UI | VALIDATED | Validé le 2026-12-07 |
| 04-10 | Core UI | VALIDATED | Validé le 2026-12-07 (page /logs : API lecture seule JSONL, filtres niveau/source/période, follow polling 2 s + pause/pending, détail, export JSONL/TXT, masquage secrets, lien audit ; 6 tests backend + 11 tests UI + E2E réel ; `make test` 1108 verts) |
| 04-11 | Core UI | VALIDATED | Validé le 2026-12-11 (page /settings : 9 catégories groupées Core/UI/Système/À propos, config Core via GET/PUT + writer TOML atomique, préférences UI locales, système + redémarrage réel confirmé, check-updates honnête, garde CUI-1402 ; 12 tests backend + 27 UI + 5 E2E réels ; `make test` 1125 verts) |
| 05-01 | Permissions | VALIDATED | 2026-11-29 (registres capacités/autorisations/audit + SDK 1.1.0, 1001 tests verts) |
| 05-02 | Permissions | VALIDATED | 2026-11-29 (PermissionManager no-cache + CORE-006 + quotas, 1035 tests verts) |
| 05-03 | Permissions | VALIDATED | 2026-11-29 (AccessRequestRegistry + API admin + SDK 1.2.0, 1081 tests verts) |
| 05-04 | Permissions | VALIDATED | 2026-12-05 (page /permissions, onglet Permissions plugin, badge sidebar, UI-EVOL-03/04 ; 13 tests admin + 11 tests UI + E2E Playwright révocation ; make test 1095 verts ; revue orchestrateur) |
| 06-01 | Outils | VALIDATED | Validé le 2026-12-11 (ToolRegistry + ToolManager + `ctx.tools` SDK 1.3.0 : un outil = capacité `kind: tool`, pipeline CORE-006 partagé, quota unique consommateur/réf, `ValidationFailed`/`ToolError` canoniques, API `/api/core/tools/recommendations` + événements `core.tool.*`, réconciliation MANIFEST-001 des deux sens ; reprise d'une exécution interrompue auditée puis corrigée (4 bugs, dont ordre check/vivacité) ; 67 tests nouveaux ; `ORBIT_SDK_VERSION` aligné 1.3.0 par l'orchestrateur ; `make test` 1191 verts) |
| 06-02 | Outils | VALIDATED | Validé le 2026-12-11 (fournisseur virtuel `core` : 17 outils natifs v1 — dates, JSON/CSV/XML, infos système restreintes, `http.fetch` borné, fichiers sandboxés `data/` + répertoires configurés, zip/tar avec garde zip-slip — même registre et même chaîne CORE-006 qu'un plugin, neutralité prouvée behavioral + garde structurelle ; section `[tools]` additive ; liste « sûre » défaut horloge+JSON confirmée, aucun répertoire extra par défaut ; 75 tests ; `make test` 1266 verts) |
| 06-03 | Outils | VALIDATED | Validé le 2026-12-11 (page /tools : catalogue CUI-601/602 + filtres, détail CUI-603, confirmation renforcée CUI-604 avec **garde serveur** des grants dangerous (422 typé + audit `grant.refused`), onglet Accès par plugin CUI-506, états CUI-1703 ; Consumer Access List en composant partagé (repli UI-EVOL-04) ; API admin additive catalogue/détail ; 3 bugs latents hérités corrigés (whitelist WS — le « live » 05-04 était inopérant, Content-Type JSON du client, `dangerousConfirmed` 05-04) + 2 bugs du partiel ; 18 backend + 12 Vitest + 8 E2E réels ; `make test` 1288 verts — phase 06 complète) |
| 07-01 | API Gateway | VALIDATED | Validé le 2026-12-11 (ApiGateway Core : table de dispatch distincte du framework + pattern générique unique FastAPI, `ctx.api` SDK 1.4.0, URL versionnée `/api/plugins/{plugin}/{api}/v{major}/...` coexistence v1/v2, états 404/503+Retry-After, retrait avant `on_stop`/LC-006, validation schéma avant handler, masquage `PLUGIN_ERROR`+`request_id` sans stack/chemin, découverte OpenAPI agrégée+par-plugin+inventaire avec dégradation sans gateway, refus externe par défaut via guard loopback/API-AUTH-001, IPC registerRoute+stub distant ; partiel audité/corrigé par l’orchestrateur — 2 régressions corrigées + formatage ruff 2 fichiers IPC ; 25 tests 07-01 + suites ciblées vertes ; `make test` **1312 passed**) |
| 07-02 | API Gateway | VALIDATED | Validé le 2026-12-11 (OQ-05/DEC-V23 : jeton local **loopback uniquement** → principal `user` + **clés API nommées** révocables → `http-client:<nom>`, révélées une fois ; auth ≠ authz, refus par défaut API-AUTH-001, authz no-cache par requête ; audit par requête (principal/route/décision/latence Core), refus d’auth journalisés ; quotas → 429 `RATE_LIMITED` + Retry-After ; endpoints admin de gestion des clés (création/listage sans secret/révocation immédiate) ; stockage clés **provisoire** (migration 7, hash SHA-256 one-way + métadonnées, jamais en clair) à migrer vers le SecretStore de 11-01 ; 21 tests ; suites ciblées 111 passed ; `make test` **1333 passed** ; divergence 10 §8 consignée G6) |
| 07-03 | API Gateway | VALIDATED | Validé le 2026-12-11 (page `/api` complète ui 09 : onglet Routes CUI-901 (état dérivé du plugin, temps réel WS + réconciliation GET, chemin mono troncature centrale/copie, latence « — » EMPTY-007), bandeau incohérence CUI-902, side panel de route (contrats déclarés repliés CUI-904, permission, `request_id`), Erreurs récentes CUI-903 (domaine API des logs, filtres, stack repliée), Découverte (3 liens OpenAPI + rappel ARCH-004), principaux `http-client:*` + clés OQ-05(b) (révélation unique, révocation confirmée à effet immédiat) ; lecture seule sur les routes CUI-905 ; 7 Vitest + 6 E2E réels ; `make test` 1338 passed + flaky subprocess connu repassé isolément (11 passed) ; `documentation/` intacte) |
| 08-01 | MCP Gateway | VALIDATED | Validé le 2026-12-11 (McpGateway adaptateur MCP→capacités, un seul serveur `orbit-mcp` MCP-002, **stdio v1** réel exercé avec le client MCP officiel en sous-processus sans port HTTP supplémentaire (GLOB-001), frontière HTTP/SSE explicite non implémentée ; chaque entrée = capacité `kind: mcp`, découverte filtrée par `mcp-client:<nom>` (refus par défaut, deux clients → listes différentes), invocation via pipeline CORE-006 + audit des refus, mapping erreurs arch. 13 §7 ligne par ligne, vivacité pause/arrêt LC-006 ; `ctx.mcp` SDK 1.5.0 ; 38 tests MCP ciblés ; `make test` 1375 passed + flaky subprocess connu repassé isolément (11 passed) ; `documentation/` intacte) |
| 08-02 | MCP Gateway | VALIDATED | Validé le 2026-12-11 (consommation MCP externe : `ctx.mcp.connect_external(McpServerSpec)` → session `list_tools`/`call_tool` sync+await, autorisation `mcp:consume:*` no-cache **avant tout spawn** et par appel (refus par défaut audité), une session par plugin jamais partagée (MCP-CONS-002) arrêtée au Stop (LC-006), processus séparé groupe dédié + rlimits 03-05 + terminaison enfants anti-zombie, `ctx.secrets` chiffré minimal OQ-07/DEC-V25 (Fernet, keyring OS sinon clé 0600, jamais en clair), sorties externes = données (SEC-006), états connected/disconnected/reconnecting sur EventBus, reconnexion bornée ; SDK 1.6.0 ; 25 tests ciblés rejoués / 138 suites ciblées agent ; `make test` **1401 passed** ; durcissement secrets (rotation/masquage global/re-chiffrement/Vault) suivi en 11-01, HTTP externe post-v1, rlimits ≠ bac à sable documenté) |
| 08-03 | MCP Gateway | VALIDATED | Validé le 2026-12-11 (page `/mcp` complète ui 10 : 4 onglets comptés Exposition/Serveurs externes/Clients/Erreurs, tables séparées CUI-1001, side panels, Connection Status CONN-001..003 + données stale jamais effacées CUI-1002, secrets jamais affichés CUI-1003, Stop/Reconnect confirmés et audités CUI-1004/1006, mapping erreurs arch. 13 §7 visible, rappel MCP-AUTH-001 ; extension additive de l'API admin MCP (lecture + 3 actions) ; 7 Vitest + 6 E2E réels + 6 tests admin ; `make test` **1413 passed** ; `documentation/` intacte). Points acceptés : jeton client inexistant en v1 stdio (révocation sur les grants), rétention de la ligne arrêtée en `disconnected`, CUI-1005 non exposé par le backend, reconnect couvert en unitaire |
| 09-01 | Notifications | VALIDATED | Validé le 2026-12-11 (NotificationCenter Core câblé au bootstrap, modèle complet ui 13 §1, persistance orbit.db migration 8, source injectée/re-stampée jamais acceptée de l'émetteur (CUI-1301), `ctx.ui.notify.toast/push` étendus (SDK **1.7.0** appliqué par l'orchestrateur), canaux dérivés de la priorité CUI-1306, anti-spam (source/catégorie/niveau) + quotas, rétention `[notifications]` 30 j, événements `core.notification.created/read` + canal temps réel, API admin liste/filtres/pagination/lu unitaire+global/compteur ; 35 tests ciblés rejoués ; `make test` **1448 passed** ; `documentation/` intacte ; limites suivies : IPC notifications absent (CapabilityUnavailable), demandes/export = 09-02, rendu = 09-03, purge au démarrage seulement) |
| 09-02 | Notifications | VALIDATED | Validé le 2026-12-11 (`ctx.ui.notify.request/cancel` SDK **1.8.0**, machine à états Core `pending→accepted/rejected/expired/cancelled` avec acteurs réservés CUI-1310, réponse unique **idempotente côté Core** (UPDATE atomique `WHERE state='pending'`, CUI-1309), relayage événementiel au plugin émetteur sans jamais exécuter l'action (CUI-1308) + file persistante rejouée à l'activation (jamais de perte), expiration Core (balayage 1 s + évaluation au démarrage, CUI-1312), annulation réservée à l'émetteur, persistance orbit.db migration 9 + historique CUI-1311, validation des cibles registre de vues + `ui.notifications[].targets` + permission (CUI-1317/1318, URL libre rejetée), événement `core.notification.request.resolved`, API admin réponse/listing, audit ; 28 tests ciblés rejoués ; `make test` **1476 passed** ; `documentation/` intacte. Limites suivies : relais événement seul (pas de callback SDK), pas d'annulation HTTP admin (réservée à l'émetteur vérifié), IPC/subprocess non couvert comme pour notify, expiration granularité 1 s, relais au-plus-une-fois non acquitté) |
| 09-03 | Notifications | VALIDATED | Validé le 2026-12-11 (UI notifications ui 13 : panneau cloche 320 px groupé par jour + tout marquer lu + « Vider » confirmé (consultation locale seulement, historique persistant) + filtres, page `/notifications` paginée/filtrée/recherchable avec export CUI-1316, toasts TOAST-001..005 (quota 3, priorité, aria-live/alert, critique persistant, low jamais), modale critique démissionnable (Esc = mise en attente, « Décide later »), Request Card (compte à rebours mono < 1 min, états finaux, expired sans disparition), badge non lues CUI-1303, 4 écrans de remplacement de cible invalide, réglages Paramètres > Notifications avec parade CUI-1314, temps réel, états loading/empty/error/partial, responsive + a11y ; 7 Vitest + 5 E2E réels ; `make test` **1481 passed** ; `documentation/` intacte. Limites suivies : export borné client (200/état, endpoint streamé à venir), pas d'endpoint resolve_target informatif, cible invalide E2E seulement « plugin désactivé » (4 causes en Vitest), son optionnel off par défaut) |
| 10-01 | Monitoring | VALIDATED | Validé le 2026-12-11 (HealthMonitor Core câblé : `HealthPolicy` par plugin (défauts arch. 16 §3, config globale/plugin), six détections (exceptions, heartbeat, health_check timeout, lag de boucle avec suspect corrélé, exit subprocess, set_health), machine d'incidents alert/restart/auto-disable **via LifecycleManager uniquement** (restart = stop forcé + start MON-001, jamais de transition superposée MON-002, backoff exponentiel plafonné MON-004, auto-disable réversible MON-003 + notification), historique persistant borné orbit.db migration 10, événements `plugin.<id>.health.changed`, endpoints `/api/core/health` + `/api/core/plugins/<id>/health` ; 26 tests ciblés rejoués ; `make test` **1507 passed** ; `documentation/` intacte. Défauts acceptés : politiques 16 §3, `history_limit=1000`, plafond backoff 60 s ; limites assumées : heartbeat armé à la première activité, health_check/set_health/heartbeat IPC subprocess non relayés en v1 (exit process détecté), lag = suspect, supervision best-effort non isolation) |
| 10-02 | Monitoring | VALIDATED | Validé le 2026-12-11 (page `/monitoring` ui 11 : header de vue avec indicateur global + fraîcheur DASH-006, 6 metric cards dont « — » + tooltip METRIC-004/MON-005, table d'incidents filtrable avec dépliage structuré ERR-002/003 sans stack brute et actions CUI-1101, rattrapage auto-disable CUI-1102 (« Re-activate » confirmé + lien politique), side panel Plugins (mapping strict des 9 états, `Degraded` = running+warning, politiques effectives), indicateur d'état système du header CUI-202/207, temps réel WS avec animation ciblée FEED-002/ANIM-011 et stale horodaté jamais vidé CUI-1104, liens croisés, états loading/empty/partial/error ; extensions additives `/health/incidents` + `/health/plugins` ; 10 tests backend + 20 Vitest + 2 E2E réels ; `make test` **1512 passed** ; `documentation/` intacte. Réserve transverse hors 10-02 : `navigation.spec.ts` (groupe « ecosystem » de la palette, CUI-307 différé en 06-03) échoue aussi en isolation dans la revue — à traiter dans une passe UI dédiée) |
| 11-01 | Sécurité | VALIDATED | Validé le 2026-12-11 (`IdentityTokenRegistry` Core : jeton émis à l'activation lié `(plugin_id, instance_id)`, même instance in-process/subprocess, révoqué au Destroy/compensation/exit inattendu ; audit statique du SDK par test AST (entorse PERM-004 réelle corrigée : `McpClientSession(plugin_id=...)` dérivé de `ContextState`) ; vérification du jeton aux sessions IPC (re-signé, jeton périmé refusé + incident journalisé) et aux sessions MCP externes (session étrangère → PermissionDenied + audit identity_mismatch) sans fuite de jeton ; `ctx.secrets` durci OQ-07/DEC-V25 (format disque inchangé/migration transparente, keyring OS sinon clé 0600, rotation par plugin et de clé maîtresse, audit de chaque accès, masquage à la source) ; `SecretValue` masqué + `get_secret` (SDK **1.9.0**) ; masquage logs (messages + champs structurés)/exceptions/réponses d'erreur ; 22 tests ciblés rejoués ; `make test` 1542 passed + flaky subprocess connu repassé isolément (11 passed) ; `documentation/` intacte. Points acceptés : clé maîtresse aléatoire 0600 (au lieu d'une dérivée d'un secret machine) comme repli documenté, jeton dans le registre Core (plus strict que 12 §4), keyring OS non exercé réellement (double en mémoire) |
| 11-02 | Sécurité | VALIDATED | Validé le 2026-12-11 (audit global arch. 17 : validation d'entrée inventoriée sur toutes les frontières, **matrice de refus par défaut** 5 principaux × 6 objets exécutée et auditée, audit des accès ET refus, rapport d'installation SEC-005 + **empreinte d'installation journalisée dans l'AuditLog** (OQ-04(b)/DEC-V22, traçabilité ≠ authenticité), contenus plugins = données (CUI-1705), isolation, demandes d'action CUI-1706, quotas, **7 tests de contournement avec verdict explicite** (contenue / détectée a posteriori / non détectée assumée), réponses d'erreur sans stack ni chemin ; rapport honnête garanties/limites in-process vs subprocess ; 44 tests sécurité rejoués ; `make test` **1588 passed** ; `documentation/` intacte. Suivis proposés non appliqués : alertes sur refus répétés (17 §8), détection des threads non inventoriés au Stop, empreinte des mises à jour, installation pip effective ; `navigation.spec.ts` : échec d'isolation de test préexistant diagnostiqué (pollution par « persists the collapsed state… », passe seul) hors 11-02) |
| 12-01 | Validation globale | VALIDATED | Validé le 2026-12-11 (plugin de référence `plugins/github-connector` profil connecteur + partenaire `plugins/ci-monitor` : expose API `pulls@1` (GET /pulls, POST /sync schémas), 2 outils, outil MCP, vue UI `orbit.ui` + `ui.navigation`, événement `plugin.*`, capacité `generic:…:pr-feed@2` ; consomme config validée, storage, `tool:core:time.now@1`, resources, cycle découverte → demande non bloquante → accord admin → invocation → révocation → mode dégradé propre ; manifeste complet MANIFEST-001 exact, cycle de vie exemplaire, aucun import Core interne, aucune communication directe entre plugins ; 11 tests ciblés rejoués ; `make test` 1596 passed côté agent ; `documentation/` intacte, Core/SDK/UI non modifiés. Frictions SDK signalées (contrat dans CapabilityDefinition, publication du descriptif orbit.view/1 via ctx.ui) = propositions non appliquées. **Bogue Core latent corrigé par l'orchestrateur** : HealthMonitor émettait une notification avec la source invalide `core.health` (refusée par le NotificationCenter) → source canonique `core` + assertion de test ; 47 tests santé/notifications verts) |
| 12-02 | Validation globale | VALIDATED | Validé le 2026-12-11 (suite globale consolidée : commande unique `scripts/run-tests.sh` (profils full/fast/lint/ui/all), 8 catégories peuplées + sécurité, **1624 tests backend verts** (unitaire 1217, intégration 271, E2E 67, cycle de vie 3, permissions 11, compatibilité 8, résistance 2, récupération 1, sécurité 44), **373 Vitest UI verts**, couverture mesurée (critiques ≥90 %, Core 88,3 %, SDK 84,5 %, global 88 %), chaque scénario de référence 06 §6/18 §3/16 §9/08 §8 indexé vers un test nommé, test de récupération après `SIGKILL` réel, marqueurs pytest, CI locale par script. **Défaut réel corrigé** dans `PermissionManager` : un grant d'événement couvrait n'importe quel espace d'événements de la même opération → correspondance de motif cohérente (plugin/opération, `*` médian = un segment, `*` final = le reste) ; tests instables rendus déterministes ; test UI pollué réparé. `documentation/` intacte, aucun commit ; le `*` des grants d'événements reste à documenter (G9)) |
| 12-03 | Validation globale | VALIDATED | Validé le 2026-12-11 (`docs-dev/` à la racine, 10 fichiers ~2088 lignes en anglais : sommaire + démarrage, référence manifeste, référence SDK (signatures vérifiées contre le code), cycle de vie + vue UI, permissions/demandes d'accès, outils/MCP, versionnage, mise à jour, rapport de validation ; **épreuve finale réelle** : plugin `note-keeper` entièrement nouveau écrit en suivant SEULEMENT `docs-dev/` (2 outils, 1 capacité générique, 1 vue), installé/activé sur un vrai Core par test dédié (**1 passed** rejoué) ; frictions consignées puis corrigées (imports, config.schema, i18n, id de navigation, port par défaut, section « tester son plugin ») ; `ruff` plugins/tests vert ; `scripts/run-tests.sh` 1624 passed côté agent ; `documentation/` intacte, aucun commit. Incohérences de référence **signalées, non corrigées** : D1-D6 (dont 07 §3.10, 12 §3). Limite honnête : épreuve faite par l'auteur connaissant le SDK, pas un inconnu) |
| 12-04 | Validation globale | VALIDATED | Validé le 2026-12-11 (SemVer partout : Core `0.1.0`, SDK `1.9.0`, apiVersion 1 ; **matrice MANIFEST-003 exacte** `min` incluse / `max` **exclue**, sans `max` compatible si apiVersion reconnue ; `@1`/`@2` identités distinctes et grants par majeure COMPAT-003 ; migrations orbit.db v1→v10 versionnées/atomiques avec sauvegarde préalable ; endpoint `/api/core/version` **ajouté** + versions exposées sur `/api/core/health` ; utilitaire de dépréciation interne testé (fenêtre ≥ 2 MINOR). **Blocage de suite diagnostiqué et corrigé** : `test_admin_api_mcp.py` ouvrait une session MCP externe sans l'arrêter au teardown → fixture corrigé (`consumption.stop_plugin`), bornes produit existantes confirmées, fichier rejoué 15× ; suite complète rejouée par l'orchestrateur **1637 passed** (8:44, exit 0) ; `documentation/` intacte, aucun commit. Écarts mineurs : `08-05` fictif (prompt), contradictions `orbit.max` tranchées par MANIFEST-003, sauvegarde sous `backups/core/` (G10), `orbit.sdk.deprecation` gardé interne) |
| 13-01 | Clients optionnels | VALIDATED | Validé le 2026-12-11 (infrastructure build/déploiement : wheels `orbit-core` + `orbit-sdk` installables en venv avec CLI `orbit` fonctionnelle et schémas embarqués, build UI Vite statique (`base` et API/WS configurables), service des fichiers statiques par le Core `/` et `/ui/` avec fallback SPA, CSP self (scripts), index no-cache + ETag, assets hashés immutable, anti-traversée y compris symlinks, mise à jour sans redémarrage, desktop-prep versionné, scripts build/deploy + `BUILD.md` ; 9 tests ciblés rejoués, UI 373/373, wheel et `npm run build` réels, suite complète rejouée **1646 passed** (après nettoyage de `/tmp` saturé par les artefacts de test — cause environnementale, pas de code) ; `documentation/` intacte, aucun commit. Décisions acceptées : `orbit-sdk` publié avec `orbit-core`, `style-src 'unsafe-inline'` pour les styles dynamiques Vue (scripts strictement self), `ORBIT_WEB_DIR` en variable d'environnement, bundle UI ~726 Ko avertissement préexistant) |
| 13-02 | Clients optionnels | BLOCKED | Bloqué le 2026-12-11 : **toolchain Rust absente** (`rustc`/`cargo` introuvables, dépendances système Tauri non installées) → build Tauri impossible à vérifier ici. Infrastructure source livrée et testée sans Rust : `desktop/` complet (Cargo.toml Tauri 2 épinglé, shell Rust avec sidecar démarrer/arrêter le Core DEC-T11, ouverture home/logs/plugins, capabilities minimales, `tauri.conf.json` `com.orbit.desktop` 1024×768, CSP loopback), pont IPC typé frontend partagé sans duplication, barre d'hôte desktop, scripts de copie d'assets/build, `docs/DESKTOP.md` ; CORS Core étroit limité aux origines Tauri (auth toujours exigée, testé 401/200) ; 24 tests ciblés rejoués ; UI 392 Vitest (agent) ; suite complète rejouée **1660 passed + 1 E2E flaky** (`test_api_page` discovery, passe isolément 6/6). Reste à faire sur une machine avec Rust : `cargo tauri build`, lancement, tests connexion/offline/sidecar/capacités, Linux + Windows/macOS. `documentation/` intacte, aucun commit |
| 13-03 | Clients optionnels | À faire | Ajouté le 2026-12-19 sur demande du commanditaire : paquet `.deb` Core pour installer `orbit` à un chemin stable (voir `prompts/13-clients/13-03-core-linux-package.md`). |
| 13-04 | Clients optionnels | À faire | Ajouté le 2026-12-19 sur demande du commanditaire : résolution robuste du binaire Core dans le desktop + masquage de Start quand un Core est déjà joignable (voir `prompts/13-clients/13-04-desktop-core-detection.md`). |
| 15-01 | Plugin UI | VALIDATED | Validé le 2026-12-18 (spécification du modèle hybride : 2 modes par vue, iframe sandboxée à origine opaque `allow-scripts` seul, pont `orbit.ui.bridge/1` 14 entrées, ticket de session asset-only 256 bits haché/TTL/révocable, CSP explicite, 14 menaces avec risques résiduels, thème/a11y, versions MINOR, plan déclaratif couvrant Garmin ; section H H1..H17 **proposée** dans `documentation-corrections.md` sans modifier `documentation/` ; DEC-J08 enregistré ; 7 points ouverts arbitrés par l'orchestrateur §16) |
| 15-02 | Plugin UI | VALIDATED | Validé le 2026-12-18 (déclaration du mode web de bout en bout, sans service ni iframe : manifeste `renderer`/`web` fermé avec if/then, modèle Core, validation d'installation (confinement résolu, symlinks, `__orbit__`, extensions, quotas, capacités, majeure du pont), UiBridge cohérent et payload `renderer`/`web_entry` seulement, SDK `WebView` + `register_view`, types UI/événement/snapshot admin, `orbit.ui` **1.1.0** et SDK **1.10.0** ; 35 tests Python + 4 Vitest nouveaux rejoués par l'orchestrateur, 99 tests ciblés, lint vert, suite complète agent **1 697 passed**, UI **420 passed** ; divergences prompt↔spec tranchées en faveur de 15-01 (MIME §5.6, 2 000 fichiers, quota assets, `theme` accepté sans pouvoir) ; `documentation/` intacte) |
| 15-03 | Plugin UI | VALIDATED | Validé le 2026-12-18 (sessions web et assets : ticket CSPRNG de 256 bits **haché SHA-256 au repos**, TTL 15 min renouvelable, plafond 8 h, inactivité 30 min, quotas 4/vue 16/plugin 64/Core + 100 Mio/session + débit, révocation au Stop/désactivation/retrait ; routes POST/renew/DELETE authentifiées + route d'assets GET/HEAD **sous ticket seul**, confinement par marche `O_NOFOLLOW` + vérification `/proc/self/fd`, MIME en liste blanche, CSP/en-têtes §5.7, 404 uniforme ; runtime `__orbit__` (bridge.js, theme.css généré depuis `tokens.json`, fonts.css) servi depuis le paquet Core, jamais écrasable par le plugin. **Régression réelle trouvée par l'orchestrateur** : `details` de `ProcessKilledData` déplacé par l'insertion des classes d'événements → corrigée par l'agent, test de régression vert ; 99 tests ciblés rejoués, lint vert ; suite complète agent 1 794 passed + la régression avant correction. H18 proposé pour `DEGRADED` ; `documentation/` intacte) |
| 15-04 | Plugin UI | VALIDATED | Validé le 2026-12-18 (hôte web : iframe `sandbox="allow-scripts"` seul, `allow` tout refusé, `referrerpolicy=no-referrer`, titre accessible, hauteur bornée 120..4000, `src` avec ticket + nonce en fragment et **aucun jeton loopback** ; session create/renew/DELETE et Retry ; pont parent fermé : handshake par `event.source` + nonce puis `MessageChannel`, corrélation, timeouts, 64 Kio, 32 en attente, 50 req/s rafale 100, 3 violations → fermeture, dispose idempotent ; runtime `bridge.js` complété ; routage `web` dans `PluginViewHost` sans toucher le déclaratif. 54 Vitest ciblés rejoués par l'orchestrateur, typecheck/lint verts, UI agent **474 passed**, suite complète agent **1 795 passed** ; `documentation/` intacte) |
| 15-05 | Plugin UI | VALIDATED | Validé le 2026-12-18 (services du pont complets avec triple refus par défaut : capacité déclarée au manifeste, handler enregistré, permission du service vérifiée sans cache. `theme.get`, `navigate` (view_id/alias strict, même plugin, CUI-317), `notify.toast/push` (source injectée, `source` fournie refusée), `dialog.confirm` hors iframe sérialisé et résolu au démontage, `events.subscribe/unsubscribe` (namespace du plugin, 16 Kio, 64/s, quota 8), `action.invoke` (route existante, échec fermé testé en attendant 15-06), `api.request` (namespace HTTP du plugin uniquement, chemins d'évasion testés), `config.get/save` (couture injectable, `unavailable` avant 15-10, grant testé), `clipboard.write` ; capacités transportées par un champ additif `bridge` de la session web (Core modifié et testé) ; 161 Vitest + 99 backend rejoués par l'orchestrateur, typecheck/lint verts, UI agent **581 passed**, suite agent **1 796 passed** ; limite assumée : `notify.push` en présentation locale non persistée, à traiter par l'API du plugin ; `documentation/` intacte) |
| 15-06 | Plugin UI | VALIDATED | Validé le 2026-12-18 (`ViewActionRegistry` Core thread-safe + `ctx.ui.register_action` (Initialize seulement, ledger LC-006, SDK **1.11.0**) + `registerAction` dans `orbit.ipc/1` ; route `/ui/invoke` encadrée : UUID v4/args bornés, permission de la vue CUI-317 sans cache, résolution descriptif→registre, timeout 30 s, une invocation/vue, idempotence bornée par `invocation_id`, audit, erreurs plugin masquées avec `request_id` ; handler sync hors boucle, **subprocess : handler dans le processus du plugin** (test IPC réel passé) ; UI : réponse typée, payload conservé au rafraîchissement ciblé, toast d'échec, bouton loading anti-double-clic ; 44 backend + 3 Vitest + 1 IPC rejoués par l'orchestrateur, typecheck corrigé (import inutilisé), lint vert ; suite agent **1 825 passed**, UI **584 passed** ; `documentation/` intacte) |
| 15-07 | Plugin UI | VALIDATED | Validé le 2026-12-18 (`publish_from_plugin` : révision allouée atomiquement sous verrou (8 publications concurrentes → 1..8), `PUT` opérateur conservé, GET non mutant, taille 1 Mio ; SDK `ctx.ui.publish_view` en Initialize/Active, refus de `revision`, des vues web et des formats inconnus, IPC `sdk/ui.publishView` ; payloads Core 128/4 Mio/TTL 300 s purgés au Stop et Host 16/1 Mio/TTL 5 min conservés à travers une révision ; UI réconciliée par `ui.view.changed` coalescé sans double chargement ; reprise réelle après redémarrage du Core (actif → resservie, désactivé → 404) ; SDK **1.12.0** ; 54 backend + 21 Vitest rejoués par l'orchestrateur, typecheck/lint verts ; suite agent **1 847 passed**, UI **591 passed** ; `documentation/` intacte) |
| 15-08 | Plugin UI | VALIDATED | Validé le 2026-12-18 (`orbit.view/2` sur-ensemble fermé de v1 : schéma embarqué versionné, registre multi-format v1+v2 avec refus listant les formats, validation sémantique étendue (action de formulaire, tabs, champs, refresh dans un onglet, subscription vers un contrôle), limites anti-DoS par parcours itératif (profondeur 12, 500 nœuds, points de graphique), `partial` ajouté à `stateEnum` en v2 seulement, `chart.a11y.table_fallback` forcé vrai (A11Y-003), `Form Layout` éditable avec champs `key`, spécification v2 avec 7 exemples validés ; 82 tests ciblés rejoués par l'orchestrateur, lint vert ; suite agent **1 876 passed** ; `documentation/` intacte) |
| 15-09 | Plugin UI | VALIDATED | Validé le 2026-12-18 (rendu v2 : types discriminés, revalidation Host miroir du schéma Core avec garde de cycle et bornes itératives, `DsChart` SVG accessible avec table alternative, `DsTabs` ARIA + roving tabindex, `DsMarkdown` sans `v-html` (liens internes seulement), `Metric Card` étendue, `Form Layout` éditable, colonnes responsives, erreurs confinées ; typecheck/lint verts, **638 Vitest** rejoués par l'orchestrateur, backend inchangé ; points ouverts : palette de séries dérivée de tokens (proposition H), `partial` sans token DS, pas de champ `disabled` déclaratif, `state` de série accepté mais non visualisé ; `documentation/` intacte) |
| 15-10 | Plugin UI | VALIDATED | Validé le 2026-12-18 (configuration éditable par la route admin `GET/PUT /api/core/plugins/{id}/config` et par `ctx.config.save/revision` SDK in-process **et** subprocess : validation JSON Schema avant écriture, écriture atomique `fsync`+`replace`+`fsync` du répertoire, révision optimiste SHA-256 (conflit 409), masquage récursif `***` sans longueur, audit, hot reload + `plugin.<id>.config.changed`, clés réservées refusées, grant humain explicite `config:write:<plugin-id>` (service object du même registre), jamais la config d'un autre plugin, overrides globaux intacts ; formulaire généré dans l'onglet Configuration ; couture `config.get/save` du pont 15-05 branchée ; SDK **1.13.0** ; 84 backend + 90 Vitest rejoués par l'orchestrateur, lint vert ; suite agent **1 906 passed**, UI **646 passed** ; `documentation/` intacte) |
| 15-11 | Plugin UI | VALIDATED | Validé le 2026-12-18 (plugin de référence `ui-lab` : vue `orbit.view/2` (Metric Card, Chart lié, Tabs, Form éditable, Markdown sûr) publiée par SDK, vue web sandboxée sans dépendance tierce avec runtime `__orbit__`, 2 actions, événement propre, route API via le pont, config lue/écrite ; E2E réels Core+Vite+Chromium des deux modes : action depuis l'iframe, thème, notification, confirm, config relue, `api.request`, navigation, désactivation → CUI-1505 et assets 404, **isolation** parent/stockage/jeton inaccessible, message forgé refusé, matrice T1..T14 avec verdicts, a11y axe (axe-core 4.14.1 vendu aux tests, MPL-2.0)/clavier/contraste/mouvement réduit, non-régression v1, test statique du Host ; `docs-dev/plugin-ui.md` + index. **5 bugs réels trouvés par les E2E et corrigés avec tests** : CSP sans slash final, ré-armement du handshake, `action.invoke` depuis une vue web, remontage d'hôte, perte de CUI-1505 sur plugin multi-vues ; `[server] allowed_frame_ancestors` ajouté (aucun wildcard, origines http(s) absolues, défaut vide). Suite complète finale rejouée par l'orchestrateur : **1 956 passed** exit 0 ; UI agent **648 passed** ; lint vert ; H18..H23 proposés ; `documentation/` intacte) |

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
