# Orbit — UX/UI du Core UI

Documentation de référence de l'expérience utilisateur du **Core UI d'Orbit** : les pages natives du Core, la navigation, le système de notifications et le mécanisme d'intégration des pages des plugins. Elle complète :

- [`documentation/design-system/`](../design-system/README.md) — l'identité visuelle, **source de vérité pour tout rendu graphique** (tokens, composants, patterns, a11y). Cette documentation UX/UI ne redéfinit aucune valeur visuelle ; elle réutilise ses règles par identifiant (TOKEN-*, UX-*, DASH-*, NOTIF-*, etc.).
- [`documentation/architecture/`](../architecture/README.md) — l'architecture technique du Core (registres, cycle de vie, permissions, gateways). Les contraintes architecturales (`DEC-*`, `ARCH-*`, `LC-*`, …) sont traitées comme des données d'entrée, jamais modifiées ici.

## 1. Périmètre

- **Pages natives du Core uniquement** : Dashboard, Plugins, Outils, Capacités, Permissions, API, MCP, Monitoring, Logs, Paramètres, Notifications.
- Le Core UI est **entièrement fonctionnel sans aucun plugin installé** (états vides pertinents partout) et **ne contient aucun concept métier** (ARCH-001) : aucune page ne mentionne de « dépôt GitHub », d'« agent IA » ou de « ticket Jira ».
- **Pages des plugins** : cette documentation définit uniquement le **mécanisme d'intégration** (enregistrement, navigation, cohérence, retrait), pas la conception des pages elles-mêmes ([15](15-plugin-ui-integration.md)).

## 2. Conventions de cette documentation

Identiques aux conventions de la documentation d'architecture ([architecture/README.md §2](../architecture/README.md)) :

| Statut | Signification |
|---|---|
| **VALIDATED** | Contrainte du commanditaire ou du design system. Constitue une règle d'implémentation. |
| **PROPOSED** | Recommandation argumentée de cette documentation. À valider avant implémentation. |
| **OPEN** | Question sans réponse, tranchée dans [19-open-questions.md](19-open-questions.md). |

- Les décisions UX propres au Core UI portent l'identifiant `UI-DEC-xxx` (journal en §4). Les règles comportementales portent l'identifiant `CUI-xxx` avec un niveau MUST / SHOULD / MAY, et sont indexées dans le registre de chaque document.
- Les références aux règles existantes (design system, architecture) utilisent leurs identifiants d'origine : `UX-005`, `DASH-002`, `LC-007`, `PERM-005`, etc. Aucune règle existante n'est redéfinie.
- Les wireframes sont des schémas textuels (ASCII) ou des diagrammes Mermaid intégrés aux documents. Les diagrammes réutilisables sont dans [`diagrams/`](diagrams/).
- Niveaux MUST / SHOULD / MAY au sens RFC 2119.

## 3. Arborescence

```text
documentation/ui/
├── README.md                      <- ce fichier : entrée unique, journal des décisions
├── 01-ux-principles.md            Principes UX du Core UI, modèle utilisateur, points de décision
├── 02-global-layout.md            Cadre global : header, sidebar, zone contenu, états transverses
├── 03-navigation.md               Sidebar, recherche globale (command palette), routage, notifications d'accès
├── 04-dashboard.md                Page Vue générale
├── 05-plugins.md                  Gestion des plugins (liste + détail)
├── 06-tools.md                    Catalogue des outils
├── 07-capabilities.md             Capacités exposées
├── 08-permissions.md              Autorisations inter-plugins
├── 09-api.md                      API Gateway
├── 10-mcp.md                      MCP Gateway
├── 11-monitoring.md               Supervision
├── 12-logs.md                     Logs centralisés
├── 13-notifications.md            Système de notifications complet (centre, toasts, demandes d'action)
├── 14-settings.md                 Paramètres
├── 15-plugin-ui-integration.md    Intégration dynamique des pages des plugins
├── 16-design-system.md            Mise en œuvre du design system pour le Core UI et les plugins
├── 17-security-and-permissions.md Sécurité côté interface (l'UI n'est jamais une frontière)
├── 18-responsive-and-accessibility.md  Responsive, clavier, lecteurs d'écran
├── 19-open-questions.md           Questions ouvertes, évolutions d'architecture requises
└── diagrams/                      Diagrammes réutilisables (.mmd)
```

### Ordre de lecture recommandé

| Profil | Parcours |
|---|---|
| Découvrir le Core UI | 01 → 02 → 03 → 04 |
| Implémenter une page native | 02 → 03 → doc de la page → 16 (composants) |
| Implémenter les notifications | 13 → 17 (§4) → 16 (feedback) |
| Développer l'intégration des plugins | 15 → 03 (§6) → 16 (§3) → architecture 05/07 |
| Valider les décisions | 19 (ouvertes) + journal §4 |

## 4. Journal des décisions UX/UI

### 4.1 Décisions VALIDATED (contraintes reçues)

| ID | Décision | Source |
|---|---|---|
| UI-DEC-V01 | Le Core UI est documentairement structuré en pages natives Core + pages de plugins ; le Core ne connaît jamais la signification métier d'une page de plugin | Mandat §4.2 |
| UI-DEC-V02 | Navigation latérale + zone de contenu ; les notifications sont accessibles depuis l'interface générale | Mandat §5 |
| UI-DEC-V03 | Recherche globale unique, filtrée par les permissions ; extensible aux plugins | Mandat §5.2 |
| UI-DEC-V04 | Les plugins s'enregistrent dans la navigation d'Orbit via le manifeste (`ui.navigation`), conformément à PLUGIN-NAV-001 et V-36 | Mandat §8, arch. 05/07 |
| UI-DEC-V05 | Un plugin désactivé perd ses pages, ses routes UI et ses éléments de recherche ; ses notifications historiques et ses données restent consultables | Mandat §8.3 |
| UI-DEC-V06 | Notifications : centre permanent + toasts + modales pour les demandes d'action ; niveaux Pending/Accepted/Rejected/Expired/Cancelled ; réponses relayées au plugin émetteur, jamais exécutées par le Core | Mandat §7 |
| UI-DEC-V07 | Une notification ne peut rediriger que vers une page interne validée (plugin actif, page existante, permission OK) ; jamais une URL externe arbitraire | Mandat §7.6 |
| UI-DEC-V08 | Toute l'interface applique le design system existant (tokens, composants, patterns, WCAG 2.2 AA) ; pas de nouvelle identité visuelle | Mandat §4.3, §9 |
| UI-DEC-V09 | Thème : **aucun contrôle de thème en v1** (Dark Hybrid uniquement) ; le contrôle apparaîtra dans Paramètres > Interface avec le thème clair post-v1 (tranche UI-OQ-01) | 19 (UI-OQ-01), 16 §4 |
| UI-DEC-V10 | Comptes/sessions : **pas d'écran de connexion ni de menu utilisateur en v1** (jeton local, principal `user`) ; pages de gestion des clés d'API nommées (DEC-V23) dans Paramètres > Accès (tranche UI-OQ-02) | 19 (UI-OQ-02), 14, 17 |
| UI-DEC-V11 | Recherche globale : **cinquième groupe « Écosystème » en v1** (extension SEARCH-002 validée et reportée au design system) — révise UI-DEC-P08 ; plugins/outils/capacités/notifications non lues → « Écosystème » (tranche UI-OQ-04) | 19 (UI-OQ-04), 03 §3, design-system/patterns |

### 4.2 Décisions UI-DEC-P (VALIDATED — commanditaire, 2026-11-28)

Les dix recommandations ci-dessous ont été **validées d'un bloc par le commanditaire le 2026-11-28** (alternatives principales écartées). Le détail des alternatives écartées reste consultable dans les documents cités.

| ID | Décision | Alternative principale | Document |
|---|---|---|---|
| UI-DEC-P01 | Structure de navigation : 5 sections Core (Vue générale, Écosystème, Accès & Interopérabilité, Système, Paramètres) + sections de plugins | Sections plus plates, regroupement Accès/Système | 03 |
| UI-DEC-P02 | Routage interne : routes natives sous racines réservées (`/dashboard`, `/tools`, …), pages plugins sous `/plugins/<id>/…` (existant dans le manifeste) | Hash routing, index par id | 03 |
| UI-DEC-P03 | Mapping des états de plugin (architecture 06) sur les 9 états canoniques `color.state.*`, avec `Degraded` rendu `running` + alerte warning | État dédié (interdit par COLOR-STATE-003) | 05 |
| UI-DEC-P04 | Politique de visibilité : une entrée de navigation non autorisée est **masquée** ; une action non autorisée est **désactivée avec explication** (tooltip), jamais invisiblement cachée dans une vue accessible | Tout montrer grisé | 17 |
| UI-DEC-P05 | Les demandes d'action critiques (priorité `critical`) sont rendues par modale dédiée + entrée persistante ; elles ne peuvent pas être désactivées silencieusement — la parade est un bandeau inline persistant sur les pages concernées | Toast seul, badge seul | 13 |
| UI-DEC-P06 | Priorités de notification : `low / normal / critical` (3 niveaux), mappées sur les durées et canaux des toasts (TOAST-002) | 4 niveaux, urgence configurable par plugin | 13 |
| UI-DEC-P07 | Persistance des notifications et demandes d'action dans la base interne du Core (`data/core/orbit.db`), avec un composant `NotificationCenter` proposé en évolution d'architecture (UI-EVOL-01) | Fichier JSON, registre dédié | 13, 19 |
| UI-DEC-P08 | **Révisée par UI-DEC-V11** : la recherche globale obtient un cinquième groupe « Écosystème » (extension SEARCH-002) — plugins, outils, capacités, notifications non lues → « Écosystème » (au lieu de « Objets ») | Mapping dans les quatre groupes existants | 03, 19 |
| UI-DEC-P09 | Aucune page native ne s'ouvre dans une fenêtre secondaire en v1 ; tout le contenu natif vit dans la zone de contenu du cadre global (LAYOUT-010, LAYOUT-016) | Logs dans une fenêtre détachée | 02 |
| UI-DEC-P10 | Le filtrage des pages plugins par permission utilise un champ `ui.navigation[].permission` proposé en extension du manifeste v1 (UI-EVOL-03) | Côté SDK uniquement | 15, 19 |

### 4.3 Questions OPEN (synthèse — détail dans [19](19-open-questions.md))

Aucune question UI-OQ n'est ouverte : UI-OQ-05 tranchée par DEC-T05, UI-OQ-03 par DEC-T12, UI-OQ-01/02/04 par UI-DEC-V09/V10/V11, le tout le 2026-11-28. Les évolutions UI-EVOL-01..05 sont **validées** et reportées dans leurs documents sources (voir [19 §3](19-open-questions.md)).

## 5. Règles d'or du Core UI (résumé)

| ID | Règle |
|---|---|
| CUI-001 (MUST) | Le Core UI est complet sans aucun plugin ; toute zone vide suit EMPTY-003. |
| CUI-002 (MUST) | Aucune page native ne porte de concept métier (ARCH-001) ; le test de qualification est celui de l'architecture 01 §2.1. |
| CUI-003 (MUST) | Le Core UI consomme exclusivement le catalogue du design system (COMP-USE-001) ; tout nouveau besoin passe par le processus d'évolution du design system. |
| CUI-004 (MUST) | Les permissions sont vérifiées par le Core, jamais par l'interface (17) ; l'UI masque ou désactive mais ne protège rien. |
| CUI-005 (MUST) | Les pages des plugins apparaissent et disparaissent de la navigation selon l'état du plugin, sans modification du Core UI (15). |
| CUI-006 (MUST) | Tout contenu fourni par un plugin est traité comme une donnée (texte), jamais comme une instruction d'interface (17 §5). |

## 6. Limites de cette documentation

- Mission de **conception et documentation uniquement** : aucun code, aucune maquette fonctionnelle, aucune dépendance. Les wireframes sont descriptifs.
- Le framework frontend est tranché : **Vue 3 + TypeScript + Vite** (OQ-02 tranchée, décision `DEC-T01` dans [`../technology/10-technology-decisions.md`](../technology/10-technology-decisions.md)) ; cette documentation reste framework-agnostique dans sa spécification, comme le design system.
- Les valeurs chiffrées hors tokens (délais de rafraîchissement spécifiques, tailles de buffers de pagination par vue) sont des propositions de défaut, ajustables au moment de l'implémentation sans remettre en cause les flux.
