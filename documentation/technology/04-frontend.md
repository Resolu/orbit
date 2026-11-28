# 04 — Frontend : UI web

## 1. Choix : Vue 3 + TypeScript + Vite (VALIDATED — DEC-T01)

**Statut : VALIDATED** — arbitrage du commanditaire (remplace la recommandation React de l'OQ-02 de l'architecture, voir §2).

| Technologie | Rôle |
|---|---|
| **Vue 3** | Framework de l'application UI : pages natives du Core (dashboard, plugins, permissions, monitoring, logs, notifications, settings — spec `documentation/ui/`) et hôte des vues de plugins |
| **TypeScript** | Langage de l'application et des types d'API (types dérivés des schémas pydantic / OpenAPI) |
| **Vite** | Outil de build et serveur de développement (proxy vers l'API du Core, convention `04-01` §5.1) |

## 2. Arbitrage par rapport à l'OQ-02

L'OQ-02 recommandait React + TypeScript dans un shell Tauri/Electron, pour la richesse de son écosystème de virtualisation/tableaux (DATA-001, TABLE-008) et d'accessibilité. Éléments de l'arbitrage :

| Critère | Vue 3 | React |
|---|---|---|
| Réactivité intégrée, simplicité | Point fort | — |
| Écosystème tableaux virtualisés | Existe (ex. tanstack-virtual est framework-agnostique) | Plus riche |
| Accessibilité | Bibliothèques dédiées présentes | Plus riche |
| Design system framework-agnostique | Transposition directe | Transposition directe |

Le design system étant framework-agnostique (tokens en `tokens.json` → variables CSS `--orbit-*`, composants spécifiés par comportement, TOKEN-001..005), aucun des deux choix ne remet en cause la documentation existante. **Le tranchage est reporté dans le journal d'architecture** : OQ-02 est marquée TRANCHÉE dans [`../architecture/19-open-questions.md`](../architecture/19-open-questions.md) et DEC-T01 figure dans le journal des décisions VALIDATED de [`../architecture/README.md`](../architecture/README.md) §4.1.

## 3. Frontière avec le Core

- L'UI web est un **client de contrôle indépendant** : elle consomme `/api/core/*` et `/api/plugins/...` ([03 §2](03-backend-and-api.md)) et le canal d'événements ([07](07-client-server-communication.md)). Elle ne contient aucune logique métier (principe P1).
- Les permissions sont **vérifiées par le Core, jamais par l'UI** (CUI-004) ; l'UI masque/désactive (UI-DEC-P04) mais ne décide jamais.
- Le contrat `orbit.ui` (DEC-V19, VALIDATED) reste la frontière vis-à-vis des vues de plugins : enregistrement déclaratif via UiBridge, isolation CSS (PLUGIN-ISO-001..008), Error Boundary par plugin (ERR-006).

## 4. Transposition du design system

- Pipeline de tokens : lecture de `design-system/tokens/tokens.json` → génération des variables CSS `--orbit-*` (TOKEN-003) ; token manquant = échec de build.
- Les composants du catalogue (`documentation/design-system/components/`) sont implémentés **en composants Vue natifs** ; **aucune bibliothèque de composants tierce** n'est autorisée (COMP-USE-001, CUI-1601, CUI-003).
- Icônes : Lucide exclusivement (ICON-001, VALIDATED).
- Le cadre LAYOUT-010 (header 48 px, sidebar 240/56 px, scroll indépendant par zone) est la structure de l'application.
- Hypothèse d'intégration des vues plugins dans une SPA Vue : rendu dans le shell natif via le registre de vues UiBridge (modèle déclaratif de `ui/15-plugin-ui-integration.md`), sans iframe ni CDN. Le **mécanisme de rendu des pages de plugins dans l'UI Host** est tranché (DEC-T10, tranche TQ-09) : descriptif déclaratif JSON servi via l'API, rendu par le Host avec les composants du design system, isolation CSS (shadow DOM/scoping) ; aucun HTML/JS arbitraire du plugin dans le Host. Voir [`documentation/ui/19-open-questions.md`](../ui/19-open-questions.md).

## 5. Sous-choix à trancher à l'implémentation (hors statut de cette documentation)

Gestion d'état (Pinia est le choix idiomatique de l'écosystème Vue 3), bibliothèque de virtualisation retenue, strategie de test frontend, lint/format — à consigner dans le journal de décisions au moment du scaffold (`prompts/04-core-ui/04-01-ui-host-scaffold.md`), sans autre contrainte que : pas de composant tiers (COMP-USE-001), TypeScript obligatoire (DEC-T01).

## 6. Responsive et accès mobile via navigateur

Le design system est **desktop-only** (LAYOUT-018 : trois régimes compact/regular/wide, minimum 1024 × 720 avec invite d'agrandissement). Conséquences :

- L'accès « tablette ou téléphone » du scénario web ([01 §1](01-technology-overview.md)) est **dégradé par construction en v1** : l'UI reste fonctionnelle sur tablette en régime compact, mais aucune UX smartphone n'est livrée.
- Toute évolution vers un layout mobile minimal relève de l'option (b) d'UI-OQ-03 (v2) et du processus d'évolution du design system — tranché pour la v1 : invite d'agrandissement maintenue (DEC-T12). L'application Android ([06](06-android-client.md)) est le chemin prévu pour le mobile, pas le responsive de l'UI web.
