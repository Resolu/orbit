# Propositions de corrections documentaires — batch 2026-11-29

**Origine** : audit 00-01 (`00-01-audit-report.md`, constats AUD-003..014 et AUD-021) · **Décision de méthode** : DEC-J05 (journal consolidé §2) · **Statut** : APPLIQUÉES en bloc le 2026-11-29 (feu vert du commanditaire, décision DEC-J05) — A1..A11, B1..B5, C1..C14, D1..D3, 33/33. Les écarts mineurs assumés sont consignés dans les comptes rendus d'application (git log du jour).

> Rappel : `documentation/` est intouchable sans validation humaine. Chaque proposition indique le fichier, la localisation, la nature de la correction et sa motivation. Les corrections sont des **resynchronisations** (alignement sur des décisions déjà VALIDATED) sauf mention contraire.

## A. Architecture

| # | Fichier / localisation | Constat source | Proposition | Nature |
|---|---|---|---|---|
| A1 | `architecture/11-capability-system.md` §1.1 et `architecture/12-permissions-and-authorization.md` §1 | AUD-003 | Aligner sur **DEC-V31** : remplacer « Ce choix n'est pas tranché à ce stade » (12 §1) par la décision (grant par contrat + notification/confirmation à la substitution ; vérification à chaque invocation sur la capacité invoquée) et marquer OQ-14 comme TRANCHÉE dans 11 §1.1. Le mécanisme de résolution (DEC-V30) reste « en conception (voir OQ-12) ». | Resynchronisation |
| A2 | `architecture/15-configuration-and-storage.md` §6 | AUD-004 | Ajouter à la liste du contenu de `data/core/orbit.db` : **notifications et demandes d'action** (UI-EVOL-01, UI-DEC-P07) avec politique de rétention (CUI-1315), et les **préférences UI** (LAYOUT-014, décision DEC-J03). | Resynchronisation |
| A3 | `architecture/10-api-gateway.md` (§4 ou nouvelle sous-section après §10) | AUD-005 | Ajouter le **WebSocket d'administration `/api/core/events`** (DEC-T05, DEC-T15 : canal unique multiplexé, enveloppe `{seq, type, ts, payload}`, heartbeat ~30 s, tampon borné, filtrage par permissions côté Core, resynchronisation par curseur DEC-T13) avec renvoi à `technology/07 §2`. Distincte des routes WebSocket de plugins (§10). | Extension documentée (décision déjà VALIDATED, à reporter conformément à ARCH-008) |
| A4 | `architecture/06-plugin-lifecycle.md` §1.1/§1.2 | AUD-009 | Ajouter l'état `Paused` au tableau des états (il est utilisé par la machine à états §2 et §1.3 mais absent des tableaux). | Cohérence interne |
| A5 | `architecture/05-plugin-manifest.md` §3 et §4 | AUD-010, AUD-011 | Ajouter `runtime.cpu_heavy` (référencé par 09 §2.1) à la référence des champs et à l'exemple de schéma ; remplacer le commentaire « définis intégralement dans le schéma v1 » par un renvoi explicite : le schéma complet est rédigé à l'implémentation (prompt 02-01), qui en est le livrable. | Cohérence interne + clarification |
| A6 | `architecture/16-monitoring-and-errors.md` §10 et `architecture/15` §7 | AUD-012 | Ajouter MON-004 (backoff plafonné) au registre de 16 et STOR-003 (blobs hors SQLite) au registre de 15 — règles définies dans les corps mais absentes des registres. | Registre |
| A7 | `architecture/04 §4`, `15 §2.3`, `13 §4`, `17 §4`, `02 §3/§4.2/§5`, `03 §5.2` | AUD-012 | Remplacer les références « (OQ-07) » / « OQ-05 » / « OQ-01 » / « OQ-06 » par les décisions correspondantes (DEC-V25 / DEC-V23 / DEC-V20 / DEC-V24). | Resynchronisation |
| A8 | `architecture/README.md` §4.1 (colonne « Document ») | AUD-014 | Mettre à jour les renvois de DEC-V16 (→ 14), DEC-V18 (→ 09), DEC-V19 (→ 05/07), DEC-P11 (→ 16), DEC-V24 (→ 03) — l'identifiant est absent du document cité alors que le contenu y figure. | Traçabilité |
| A9 | `architecture/14-tool-system.md` §1 | AUD-012 | Corriger la coquille « les plugins d'Outor » → « les plugins d'Orbit ». | Coquille |
| A10 | `architecture/12-permissions-and-authorization.md` §3 + registre | AUD-012 | Mettre à jour la citation « question ouverte — OQ-14 » (tranchée) et le statut de PERM-007 (exigence du mandat §10 — passer le registre en cohérence avec son usage obligatoire). | Resynchronisation |
| A11 | `architecture/03-core-components.md` (§7bis NotificationCenter) | AUD-021 | Compléter : routes d'administration HTTP (`/api/core/notifications/*` : liste, filtres, lu, réponse aux demandes), permission d'abonnement aux événements `core.notification.*` (12 §3), spécification sommaire des politiques d'affichage/expiration. | Extension documentée (nécessaire à 04-04, 04-05, 09-01) |

## B. UI

| # | Fichier / localisation | Constat source | Proposition | Nature |
|---|---|---|---|---|
| B1 | `ui/13-notifications.md` §1 et règle CUI-1302 | AUD-006 | Remplacer les deux citations « SEC-008 » par **SEC-006** (ou créer SEC-008 dans `architecture/17` si le commanditaire préfère une règle dédiée au contenu de notification) — l'identifiant actuel n'existe nulle part. | Référence morte |
| B2 | Registres de fin de fichiers de `ui/02` (CUI-203), `ui/03` (CUI-301, 307, 310, 312, 318), `ui/05` (CUI-501), `ui/16` (CUI-1602) | AUD-007 | Passer ces registres de PROPOSED à VALIDATED (corps déjà VALIDATED via UI-DEC-P0x/V1x et UI-EVOL-0x) et corriger le libellé de CUI-307 (« quatre groupes » → « cinq groupes », UI-DEC-V11). | Registres périmés |
| B3 | `ui/02-global-layout.md` règle CUI-206 | AUD-013 | Supprimer le renvoi à « 12 §5 » (mode split de vues de logs inexistant) ou retirer la promesse de split — au choix du commanditaire. | Référence morte |
| B4 | `ui/18-responsive-and-accessibility.md` §4 | AUD-013 | Remplacer « proposition, à figer avec l'implémentation » par le renvoi à KEYB-002 (séquences figées `g d`/`g p`/`g l`, UI-EVOL-05). | Resynchronisation |
| B5 | `ui/15-plugin-ui-integration.md` §1/§6 | AUD-001, AUD-013 | Ajouter la référence à **DEC-T10** (mécanisme de rendu : descriptif déclaratif JSON rendu par le Host) et au futur livrable `view-descriptor-spec.md` (prompt 03-06) ; préciser que `ui/15` couvre l'enregistrement/retrait, pas le format de rendu. | Traçabilité |

## C. Design system

| # | Fichier / localisation | Constat source | Proposition | Nature |
|---|---|---|---|---|
| C1 | `design-system/README.md` §6 (registre central, SEARCH-002) | AUD-008a | « quatre groupes » → « cinq groupes ordonnés » (aligné sur `patterns/keyboard-and-search.md`, UI-DEC-V11). | Resynchronisation |
| C2 | Seuil de virtualisation (DATA-001/V-22 : > 200 ; TABLE-008 : > 200 SHOULD ; LOG-005/STREAM-002 : > 500) | AUD-008b | Harmoniser : recommandation — virtualisation **> 200 lignes** (MUST, DATA-001) pour tables/listes ; Log Viewer et flux temps réel peuvent virtuaisé dès **> 500** avec justification de perf (corriger la citation erronée de TABLE-008 dans STREAM-002). | Divergence interne |
| C3 | Skeletons (EMPTY-002 : 3–5 items/`radius.md` ; SKEL-001 : `radius.sm` ; FEED-003 : 6 items) | AUD-008c | Harmoniser (recommandation : géométrie `radius.sm`, 3–5 items, FEED-003 « jusqu'à 6 » → 5). | Divergence interne |
| C4 | Empty state : bouton d'action (EMPTY-003 primaire possible vs COMP-EMPTY-001 Secondary) | AUD-008d | Trancher (recommandation : primaire autorisé **uniquement** quand l'action est la raison d'être de la vue, sinon Secondary — aligner les deux règles). | Divergence interne |
| C5 | Durée des toasts d'erreur (TOAST-002 : 5 s ; ERR-005 : 8 s min ; ASYNC-005 : 8 s) | AUD-008e | Harmoniser (recommandation : 5 s défaut, **8 s minimum pour les erreurs**, hiérarchie explicite dans TOAST-002). | Divergence interne |
| C6 | Doublons ANIM-002 ≡ ANIM-007, UX-002 ≡ ANIM-006 | AUD-008f | Garder un ID canonique par règle, l'autre devenant un renvoi (README §5 promet « aucun doublon de définition »). | Divergence interne |
| C7 | `plugins/integration.md` §2 (exemples « Agent Card, PR Row ») | AUD-008g | Aligner les exemples de niveau 3 sur le catalogue réel (`components/shared.md` : Ref Display, Consumer Access List, Request Card). | Divergence interne |
| C8 | `plugins/component-api.md` — `navigation.register` | AUD-008h | Aligner la signature sur le contrat réel de `ui/15` §2 et UI-EVOL-03 (ajouter `permission`, `title`, `description`, `shortcuts`) ou renommer vers `register_view` partout (même opération). | Divergence interne |
| C9 | `components/shared.md` (SHARED-001/002) et registre central | AUD-008i | Ajouter SHARED-001/002 au registre central ; corriger le compte « 434 règles » après la passe. | Registre |
| C10 | `components/buttons.md` BTN-005 | AUD-008j | Corriger la référence « ANIM-011 : spin » (ANIM-011 = listes) vers le patron `spin` (table des patrons / ANIM-012). | Référence erronée |
| C11 | `components/shared.md` (Request Card §7 : `type.heading.sm`) | AUD-008l | Remplacer par un token existant (`type.title.*`) ou créer `type.heading.sm` — recommandation : utiliser l'échelle existante. | Token inexistant |
| C12 | `patterns/empty-states.md` (EMPTY-003 : `color.graphite.500`) | AUD-008m | Remplacer par un token sémantique (`text.muted`/`text.disabled`) — TOKEN-001 interdit la consommation directe de primitives. | Violation TOKEN-001 |
| C13 | « chips » de filtres actifs (DATA-003/006) et bouton flottant « Resume follow » (DATA-005) | AUD-008k | Les ajouter au catalogue (Badge existe partiellement) ou préciser qu'ils sont des compositions documentées de composants existants. | Catalogue |
| C14 | `tokens/README.md` §13 (registre mal formé) | AUD-008 (l.11 du DS) | Réparer la table du registre interrompue par la ligne « Règles d'espacement ». | Format |

## D. Technology

| # | Fichier / localisation | Constat source | Proposition | Nature |
|---|---|---|---|---|
| D1 | `technology/01-technology-overview.md` §1 (tableau des clients) | AUD-012 | « UI web : PROPOSED » → VALIDATED (DEC-T01) ; « desktop : PROPOSED » → VALIDATED (DEC-T03). | Statut périmé |
| D2 | `technology/03-backend-and-api.md` §1 (dernier paragraphe « Statut : PROPOSED ») | AUD-012 | Aligner sur DEC-P01 VALIDATED (arch. README §4.2 : validée en bloc le 2026-11-28) — ARCH-008. | Statut périmé |
| D3 | `technology/02-core-runtime.md` §4 (SDK MCP `mcp` : PROPOSED) | AUD-012 | À confirmer avec le commanditaire : laisser PROPOSED (le transport v1 stdio est VALIDATED, la bibliothèque est un choix d'implémentation 08-01) ou valider. Recommandation : marquer « recommandation 13 §3.1, décision d'implémentation en 08-01 ». | Statut à clarifier |

## E. Hors lot (traités par d'autres livrables — rappel)

- **AUD-001** (descriptif déclaratif) → prompt 03-06 (DEC-J01) — pas une correction : une spécification à créer.
- **AUD-002/017** (OQ-12 + résolution multi-fournisseurs) → prompt 00-04 (DEC-J04).
- **AUD-020** (schémas IPC `orbit.ipc/1`) → livrable du prompt 03-04.
- **AUD-021** (API admin NotificationCenter) → proposition A11 (décision humaine) puis prompts 04-04/09-01.
- **AUD-022** (mapping 9 états ↔ cycle de vie référencé depuis l'architecture) → proposition optionnelle, à joindre à A4 si souhaité.
- **AUD-023** (catalogue i18n pour plugins) → ajout au prompt 03-01 (fait lors de 00-03).
- **AUD-024** (règles absentes des registres) → A6 + vigilance continue.
- **AUD-025..028** (risques) → respectés tels quels ; AUD-026 (LAN sans TLS) traité en 11-02 ; AUD-027 (webviews Tauri) traité en 13-02 ; AUD-028 → décision RESTE-OPEN avant 04-02 (journal §3).

## F. Batch 03-06 — descriptif déclaratif des vues (2026-11-30, PROPOSÉES — non appliquées)

**Origine** : prompt 03-06 (`03-06-view-descriptor-spec.md`) · **Décision de méthode** : DEC-J05 · **Statut** : PROPOSÉES, en attente de validation humaine. Le détail de la spécification est dans `prompts/reports/view-descriptor-spec.md`. Aucune de ces propositions n'est appliquée à `documentation/`.

| # | Fichier / localisation | Constat source | Proposition | Nature |
|---|---|---|---|---|
| F1 | `ui/15-plugin-ui-integration.md` §1/§4 | AUD-001, DEC-J01, DEC-T10 | Compléter B5 : citer DEC-T10 **et** le livrable `view-descriptor-spec.md` (03-06, format `orbit.view/1`) comme format du contenu des vues, en précisant que `ui/15` régit l'enregistrement/retrait et que la validation du descriptif est faite côté Core **et** côté Host | Traçabilité |
| F2 | `design-system/plugins/component-api.md` §3 | AUD-001, DEC-T10 | Remplacer l'exemple impératif (builder JS + `dialogs.confirm().then(...)`) par un descriptif `orbit.view/1` équivalent ; préciser que `orbit.ui` reste réservé à la navigation, aux services (notify/dialogs/search) et aux événements, jamais au rendu | Réconciliation DEC-T10 |
| F3 | `architecture/07-plugin-sdk.md` §3.10 | DEC-T10, 03-02/03-06 | Ajouter un renvoi : `ctx.ui` gère la navigation (03-02) ; le contenu des vues est décrit par `orbit.view/1` (03-06) et rendu en 04-07 ; aucune méthode de rendu n'est ajoutée au SDK | Cohérence SDK/rendu |
| F4 | `design-system/plugins/isolation.md` §1 et `ui/02-global-layout.md` règle CUI-207 | SEC-006, PLUGIN-ISO-001/002/005, CUI-207 | Préciser que le descriptif ne transporte aucun HTML/CSS/JS et que les événements déclenchent une invalidation ciblée avec re-fetch par GET, conformément à `technology/07` §4 (état reconstruit par GET, jamais déduit de l'historique d'événements) | Alignement sécurité/temps réel |
