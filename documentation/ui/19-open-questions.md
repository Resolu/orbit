# 19 — Questions ouvertes et évolutions d'architecture requises

Statuts : **OPEN** = décision requise avant implémentation de la partie concernée · **UI-EVOL** = évolution d'architecture ou du design system proposée par cette documentation, à valider (et documenter) dans les documents sources concernés — cette documentation ne modifie pas les documents existants.

**Toutes les questions UI-OQ et les évolutions UI-EVOL sont désormais tranchées** (commanditaire, 2026-11-28) : décisions `UI-DEC-V09` à `UI-DEC-V11` et validation des `UI-DEC-P01..P10` (journal §4 du [README](README.md)) et des `UI-EVOL-01..05` (reportées dans leurs documents sources — architecture 03/05/07, design system).

## 1. Synthèse

| ID | Question / évolution | Type | Importance | Bloque |
|---|---|---|---|---|
| UI-OQ-01 | Sélecteur de thème / thème clair — **TRANCHÉE (UI-DEC-V09)** : aucun contrôle de thème en v1 | TRANCHÉE | Basse | Paramètres > Interface, header |
| UI-OQ-02 | Comptes, sessions, écran de connexion — **TRANCHÉE (UI-DEC-V10)** : pas de connexion en v1, gestion des clés d'API dans Paramètres | TRANCHÉE | Haute | 17 §3, header, permissions de pages |
| UI-OQ-03 | UX smartphone / sous 1024 px — **TRANCHÉE (DEC-T12)** : invite d'agrandissement en v1, layout mobile reporté post-v1 | TRANCHÉE | Moyenne | 18 §1 |
| UI-OQ-04 | Extension SEARCH-002 (groupe de résultats « Écosystème ») — **TRANCHÉE (UI-DEC-V11)** : cinquième groupe en v1, SEARCH-002 étendu | TRANCHÉE | Basse | 03 §3 |
| UI-OQ-05 | Temps réel UI : WebSocket unique vs canaux par vue — **TRANCHÉE (DEC-T05)** | TRANCHÉE | Moyenne | 02 §5.1, 11 §4 |
| UI-EVOL-01 | Composant Core `NotificationCenter` + persistance des notifications/demandes | Évolution architecture (03, 15) | Haute | 13 |
| UI-EVOL-02 | Extension du contrat `orbit.ui` : demandes d'action + enregistrement de recherche | Évolution design system / SDK (07, component-api) | Haute | 13, 03 §3 |
| UI-EVOL-03 | Extension du manifeste : `ui.navigation[].permission` + cible de notification | Évolution architecture (05) | Moyenne | 15 §2, 03 §6 |
| UI-EVOL-04 | Shared Components (Ref Display, Consumer Access List, Request Card) | Évolution design system (components/) | Moyenne | 16 §2 |
| UI-EVOL-05 | Raccourcis de navigation rapides (`g` + touche) : figer la table | Décision UX | Basse | 18 §4 |

## 2. Détail des questions OPEN

### UI-OQ-01 — Sélecteur de thème

**Statut : TRANCHÉE** — décision du commanditaire (`UI-DEC-V09`, 2026-11-28) : **aucun contrôle de thème en v1** (option a, recommandée). Le contrôle apparaîtra dans Paramètres > Interface (CUI-203), pas dans le header, avec le thème clair post-v1 ; la couche sémantique TOKEN-004 est prête sans renommage.

Le design system livre le Dark Hybrid uniquement en v1 (README §7) : la couche sémantique est prête à un thème clair sans renommage (TOKEN-004). **Options** : (a) aucun contrôle de thème en v1 (recommandé) ; (b) contrôle présent mais désactivé avec tooltip « Light theme not available yet » ; (c) livrer le thème clair en v1.1 (travail de validation des contrastes §2.11 en clair). **Recommandation** : (a) ; le contrôle apparaît avec le thème clair, dans Paramètres > Interface et non dans le header (CUI-203).

### UI-OQ-02 — Comptes et sessions

**Statut : TRANCHÉE** — décision du commanditaire (`UI-DEC-V10`, 2026-11-28) : **pas d'écran de connexion ni de menu utilisateur en v1** — le jeton local (loopback, DEC-V23) authentifie l'UI automatiquement ; les actions d'administration restent attribuées au principal `user`. L'UI gagne néanmoins les **pages de gestion des clés d'API nommées** exigées par DEC-V23 (création, révocation) dans Paramètres > Accès. L'écran de connexion, le menu utilisateur et les pages de gestion des principaux restent liés à OAuth2/OIDC (post-v1, DEC-V23/DEC-T09).

Dépend d'OQ-05 de l'architecture (auth de l'API HTTP). En v1 mono-utilisateur local recommandé : pas d'écran de connexion, pas de menu utilisateur ; les actions d'administration sont attribuées au principal `user`. **À décider avant implémentation de 17 §3** : si OQ-05 évolue vers des clés nommées multi-consommateurs ou OAuth, l'UI gagne un écran de connexion, un menu utilisateur et des pages de gestion des principaux — à spécifier dans une itération de cette documentation.

### UI-OQ-03 — Sous 1024 px (tablette, smartphone)

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T12`, 2026-11-28, via TQ-05 de [`documentation/technology/11-open-questions.md`](../technology/11-open-questions.md)) : **invite d'agrandissement maintenue en v1** (option a, recommandée et cohérente avec le design system), layout mobile minimal reporté post-v1. LAYOUT-018 reste inchangé.

Le design system est desktop-only (LAYOUT-018 : invite d'agrandissement). **Options** : (a) invite d'agrandissement en v1 (recommandé, cohérent avec le design system) ; (b) layout mobile minimal (dashboard + notifications + demandes d'action) en v2 — utile si les demandes d'action critiques doivent être traitables en mobilité. **Recommandation** : (a) en v1 ; documenter (b) comme besoin v2 si le cas « répondre à une demande d'action loin de son poste » émerge.

### UI-OQ-04 — Groupes de résultats de la recherche

**Statut : TRANCHÉE** — décision du commanditaire (`UI-DEC-V11`, 2026-11-28) : **cinquième groupe « Écosystème » dès la v1** — l'extension de SEARCH-002 est validée et reportée dans le design system ([`design-system/patterns/keyboard-and-search.md`](../design-system/patterns/keyboard-and-search.md)). Plugins, outils, capacités et notifications non lues sont recherchés dans « Écosystème » ; cette décision **révise UI-DEC-P08** (qui plaçait ces éléments dans « Objets »).

SEARCH-002 ferme la palette à quatre groupes (Vues, Actions, Objets, Paramètres). UI-DEC-P08 place plugins/outils/capacités/notifications dans « Objets » sans toucher au design system. Si l'usage montre une confusion, proposer l'extension de SEARCH-002 avec un cinquième groupe « Écosystème » via le processus officiel d'évolution du design system (README §8).

### UI-OQ-05 — Temps réel de l'UI

**Statut : TRANCHÉE** — option (a) retenue via `DEC-T05` (VALIDATED, commanditaire 2026-11-28) : un WebSocket d'administration unique (`/api/core/events`), multiplexé, filtré par permissions côté Core.

Le design system prévoit le rendu temps réel (STREAM-*, CONN-*) mais pas le transport. **Options** : (a) un WebSocket d'administration unique (`/api/core/events`) multiplexant les événements de l'EventBus filtrés par permissions (recommandé : une connexion, filtrage Core, reconnexion unique) ; (b) un canal par vue (plus simple, plus de connexions) ; (c) polling pur (pas de STREAM). **Recommandation** : (a), avec le filtrage par permissions appliqué **côté Core** (l'UI ne reçoit que ce qu'elle a le droit de voir — 17 §1).

## 3. Détail des évolutions d'architecture proposées (UI-EVOL)

### UI-EVOL-01 — NotificationCenter comme composant du Core

**Statut : VALIDÉE** (commanditaire, 2026-11-28) — reportée dans [`architecture/03-core-components.md`](../architecture/03-core-components.md) (§1, §3, §7bis).

**Constat** : la documentation d'architecture (03) ne compte pas de composant notifications ; le mandat UI en fait une fonctionnalité native majeure avec persistance (13 §5, UI-DEC-P07).

**Proposition** (à documenter dans architecture 03, sans modifier les décisions existantes) :

- Composant `NotificationCenter` (interface `INotificationCenter`) : réception des notifications des plugins (via proxy SDK `orbit.ui.notify`, identité vérifiée), persistance dans `data/core/orbit.db` (DEC-P09), diffusion vers l'UI (événements EventBus + canal temps réel), application des politiques d'affichage et d'expiration.
- Événements : `core.notification.created`, `core.notification.request.resolved`.
- L'API d'administration UI : liste, filtres, marquage lu, réponse aux demandes (relais au plugin émetteur via EventBus, CUI-1308).
- Cohérence : les notifications et décisions humaines rejoignent l'audit (PERM-007) pour les décisions.

**Sans cette évolution** : les exigences du mandat §7.5 (persistance, unicités de réponse, survie aux redémarrages) n'ont pas de réceptacle Core.

### UI-EVOL-02 — Extension du contrat `orbit.ui` (design system / SDK)

**Statut : VALIDÉE** (commanditaire, 2026-11-28) — reportée dans [`design-system/plugins/component-api.md`](../design-system/plugins/component-api.md) (§1, §2) et [`architecture/07-plugin-sdk.md`](../architecture/07-plugin-sdk.md) §3.10.

Le contrat actuel (`component-api.md`) couvre toast/push et confirmations. Pour le mandat §7.3/§7.4 et §5.2, deux capacités manquent :

1. **Demandes d'action** : `notify.request({ title, body, actions[], priority, expires_at?, context? }) → request_id` + réception de la réponse utilisateur (événement ou callback). La modale critique (UI-DEC-P05) est rendue par le Core, pas par le plugin (PLUGIN-ISO-005, CUI-1308).
2. **Enregistrement de recherche** : `search.register({ id, label, icon, target, keywords? })` (CUI-310), résolu par le Core, filtré par permissions (CUI-309).

À documenter dans `design-system/plugins/component-api.md` et l'architecture 07 §3.10.

### UI-EVOL-03 — Extension du manifeste `ui`

**Statut : VALIDÉE** (commanditaire, 2026-11-28) — reportée dans [`architecture/05-plugin-manifest.md`](../architecture/05-plugin-manifest.md) (§2, §3).

Le bloc `ui` du manifeste (architecture 05 §2) ne comporte ni permission d'affichage ni destination de notification :

1. `ui.navigation[].permission` : permission requise pour l'affichage de la vue (CUI-318, UI-DEC-P10) ;
2. `ui.notifications[].targets` : références de pages validées utilisables comme cibles de notification (CUI-1317) — le Core ne suit que des cibles déclarées.

Compatibilité : ajouts optionnels rétrocompatibles au format v1 (arch. 18 §2) — **sans rupture**, mais à documenter dans le JSON Schema du manifeste.

### UI-EVOL-04 — Shared Components

**Statut : VALIDÉE** (commanditaire, 2026-11-28) — les trois compositions entrent au catalogue (`components/shared.md`, format COMP-USE-003) ; CUI-1602 passe VALIDATED.

Trois compositions récurrentes (16 §2) à promouvoir dans le catalogue avant implémentation, selon PLUGIN-CONTRIB-001 et COMP-USE-003.

### UI-EVOL-05 — Table des raccourcis de navigation

**Statut : VALIDÉE** (commanditaire, 2026-11-28) — les séquences proposées en 18 §4 sont figées dans KEYB-002 ([`design-system/patterns/keyboard-and-search.md`](../design-system/patterns/keyboard-and-search.md)) : `g d` Dashboard, `g p` Plugins, `g l` Logs ; l'attribution d'autres séquences reste à l'implémentation, dans le respect de KEYB-001.

## 4. Incohérences détectées entre le mandat UI et les documents existants

| Point | Constat | Traitement dans cette documentation |
|---|---|---|
| Notifications absentes de l'architecture | Le mandat en fait un système natif majeur ; l'architecture (03) n'a pas de composant | UI-EVOL-01, 13 §5 |
| Demandes d'action absentes du contrat `orbit.ui` | `component-api.md` couvre toast/confirm mais pas les demandes avec actions et cycle de vie | UI-EVOL-02, 13 §4 |
| État `Degraded` sans état UI canonique | Les 9 états `color.state.*` n'ont pas d'équivalent « dégradé » ; COLOR-STATE-003 interdit d'en créer | **Résolu** — UI-DEC-P03 (VALIDATED) : rendu `running` + alerte warning (CUI-501) |
| Permissions d'affichage des vues non prévues au manifeste | Le mandat §8.1 les demande ; le manifeste `ui` ne les porte pas | UI-EVOL-03 — **VALIDÉE** et reportée dans architecture 05 |
| Recherche globale « extensible aux plugins » vs SEARCH-002 fermé | Le design system fixe 4 groupes ; l'extensibilité d'index n'est pas définie | **Résolu** — UI-OQ-04 tranchée (UI-DEC-V11) : 5e groupe « Écosystème » en v1, SEARCH-002 étendu |
| Smartphone demandé par le mandat vs design system desktop-only | LAYOUT-018 impose 1024 px minimum | **Résolu** — UI-OQ-03 tranchée (DEC-T12) : invite v1, mobile reporté |

## 5. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-1901 (SHOULD) | Toute évolution d'architecture identifiée ici doit être validée et reportée dans les documents sources avant implémentation de la partie concernée | SHOULD |
