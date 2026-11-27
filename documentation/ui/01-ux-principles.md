# 01 — Principes UX du Core UI

Ce document fixe les principes transverses du Core UI. Il ne redéfinit ni l'identité visuelle ([design-system/principles/](../design-system/principles/identity.md)) ni les règles UX du design system (`principles/ux-principles.md`, UX-001 à UX-013, toutes applicables) ; il les spécialise au cas des pages natives d'Orbit Core.

## 1. Utilisateur et contexte d'usage

| Paramètre | Hypothèse (héritée de l'architecture) |
|---|---|
| Utilisateur | Développeur / profil technique, un Orbit par poste (OQ-10 : mono-utilisateur v1) |
| Sessions | Longues ; Orbit reste ouvert en tâche de fond pendant d'autres travaux |
| Tâches dominantes | Installer/configurer des plugins, comprendre et trancher des demandes d'accès, diagnostiquer des incidents |
| Fréquence des tâches | Administration ponctuelle (installation, permissions) + surveillance régulière (dashboard, monitoring, notifications) |

Conséquences :

- **CUI-101 (MUST)** — Les tâches de surveillance sont lisibles sans interaction (dashboard, indicateurs du header) ; les tâches d'administration sont accessibles en ≤ 2 interactions (UX-001).
- **CUI-102 (MUST)** — Aucune page native n'utilise de vocabulaire métier (ARCH-001). On parle de *plugin*, *outil*, *capacité*, *grant*, *route*, *serveur MCP* — jamais de *build*, *ticket*, *agent métier*.
- **CUI-103 (MUST)** — Les demandes humaines (permissions, approbations) sont des moments clés de l'expérience : elles sont visibles sans être envahissantes, explicites sur leurs conséquences, et toujours traçables (voir 13, 08).

## 2. Principes directeurs du Core UI

### P1 — L'interface décrit l'écosystème, elle ne le pilote pas aveuglément

Chaque page native répond à une question : « quels plugins existent et en quel état ? », « qui peut utiliser quoi ? », « que se passe-t-il dans le système ? ». Toute donnée affichée a une fonction (VIS-003) : lecture, diagnostic ou action.

### P2 — Découverte ≠ autorisation, jusque dans l'interface (ARCH-004)

L'UI applique strictement la séquence architecture 11 : une capacité peut être **visible** (pour permettre la demande d'accès) sans être **accessible**. Les pages Capacités, Outils et Permissions distinguent systématiquement l'état de découverte de l'état d'autorisation (CUI-104).

- **CUI-104 (MUST)** — Tout objet « exposé » (capacité, outil, route) est rendu avec deux informations distinctes : son état de disponibilité (Status Indicator) et son état d'autorisation par consommateur (badge ou colonne dédiée). Jamais un seul indicateur confondu.

### P3 — Le système est toujours racontable

À tout moment, l'utilisateur doit pouvoir répondre à « où en est Orbit ? » : indicateurs d'état du header, fraîcheur des données (DASH-006), historiques d'incidents et d'audit. Le récit est persistant : un état final existe toujours quelque part de consultable (ASYNC-008).

### P4 — L'échec est un état de première classe (P7 de l'architecture)

Tout ce qui peut échouer a un rendu d'échec : plugin en erreur, route en collision, connexion MCP perdue, permission refusée, données partielles. Les huit états d'interface (UX-006, EMPTY-001) sont implémentés sur chaque zone. L'erreur n'est jamais technique brute (ERR-003) ; les détails (stack, payload) passent dans un Code Block replié.

### P5 — Progressif par défaut

Le Core UI montre d'abord l'essentiel (état, actions fréquentes) et déplie le technique à la demande : détails de capacité dans un side panel, payload brut dans Code Block, schémas derrière un toggle. Le progressive disclosure est la traduction directe de UX-013 et de la règle « pas de donnée sans fonction » (VIS-003).

## 3. Points de décision transverses

### 3.1 Actions et confirmations

| Action native | Irréversible ? | Confirmation |
|---|---|---|
| Activer / désactiver un plugin | Non (réversible) | Toast de progression, pas de confirmation (UX-003) |
| Arrêter un plugin (stop) | Non | Non (transitoire, réversible) |
| Désinstaller un plugin (données conservées) | Partiellement (grants suspendues) | Confirmation simple (CONFIRM-001) |
| Purger les données d'un plugin | **Oui** | Confirmation renforcée : saisie de l'id du plugin (CONFIRM-002, UX-005) |
| Accorder une permission | Non (révocable) | Dialogue de demande explicite avec conséquences (13 §6) |
| Révoquer une permission | Non (immédiat, journalisé) | Confirmation simple nommant consommateur + capacité |
| Modifier la configuration globale | Non (ancienne config conservée en cas d'invalidité, CFG-002) | Non ; validation inline |
| Réinitialiser des paramètres | Non | Confirmation simple |

- **CUI-105 (MUST)** — Toute action administrative passe par l'API d'administration du Core (`PluginManager` facade, architecture 03) ; l'UI ne simule jamais un effet local sans confirmation du résultat (état du plugin, toast, notification).

### 3.2 Feedback et opérations longues

Les opérations natives sont classées selon ASYNC-001 : activation d'un plugin = longue (progression dans la zone + badge d'état, ASYNC-005) ; installation = longue à très longue selon les dépendances ; purge de données = longue + confirmation renforcée. Aucune opération native ne bloque la navigation (ASYNC-002).

### 3.3 Liens entre pages

- **CUI-106 (MUST)** — Chaque page native expose des liens croisés normalisés : un plugin → ses outils, capacités, routes, permissions, logs ; une capacité → son fournisseur et ses grants ; un incident → le plugin et ses logs ; une notification → sa source. La navigation retourne sur la vue d'origine en restaurant le contexte (UX-004, COMP-NAV-003).
- **CUI-107 (MUST)** — Les identifiants techniques (plugin id, ref de capacité, route, request_id) sont rendus en mono copiable (TYPO-001, TYPO-003, INPUT-003).

## 4. Wireframe conceptuel — l'expérience en un écran

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ Header : breadcrumb « Plugins / github-connector »   [Rechercher ⌘K]  ●État  │
│                                                          [🔔 3]              │
├──────────────┬───────────────────────────────────────────────────────────────┤
│ ORBIT        │  Vue courante (header de vue : titre / filtres / actions)     │
│ ▸ Vue générale│                                                              │
│ ▸ Écosystème │  ┌ Contenu principal (une zone dominante) ─────────────────┐  │
│ ▸ Accès & …  │  │ Table / liste / métriques — scroll indépendant          │  │
│ ▸ Système    │  └─────────────────────────────────────────────────────────┘  │
│ ▸ PLUGINS    │  ┌ Side panel optionnel (détail, inspector) ───────────────┐  │
│   GitHub     │  │ Ouvert à la demande, jamais obligatoire pour agir        │  │
│   AI Agents  │  └─────────────────────────────────────────────────────────┘  │
│ ▸ Paramètres │                                                               │
├──────────────┴───────────────────────────────────────────────────────────────┤
│ Toasts (bas-droit, z.toast) — Centre de notifications via le header          │
└──────────────────────────────────────────────────────────────────────────────┘
```

## 5. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-101 | Surveillance sans interaction, administration en ≤ 2 interactions | MUST |
| CUI-102 | Aucun vocabulaire métier dans les pages natives | MUST |
| CUI-103 | Demandes humaines visibles, explicites, traçables | MUST |
| CUI-104 | Disponibilité et autorisation toujours rendues séparément | MUST |
| CUI-105 | Actions administratives via l'API du Core, jamais simulées | MUST |
| CUI-106 | Liens croisés normalisés entre pages | MUST |
| CUI-107 | Identifiants techniques en mono copiable | MUST |
