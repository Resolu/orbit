# PROMPT 04-05 — Page `/dashboard`

| | |
|---|---|
| **Identifiant** | 04-05 |
| **Phase** | 04 — Core UI |
| **Ordre** | 25 / 51 |
| **Prérequis** | 04-03 VALIDATED · 04-04 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) : le Dashboard répond à une seule question — « dans quel état est mon écosystème ? » — et n'est jamais un tableau de bord métier (VIS-ID-001). Il doit rester pertinent avec **zéro plugin installé** (CUI-001) et n'affiche que des données fournies par l'API d'administration de 04-04 (`/api/core/*`, WebSocket `/api/core/events`). Les mises à jour temps réel arrivent par le flux d'événements et déclenchent un **rafraîchissement ciblé**, jamais un re-render global animé (CUI-207, DASH-008). Toute donnée manquante est rendue « — », jamais masquée (METRIC-004, UX-010).

## 2. Objectif

Implémenter la page `/dashboard` : metric cards cliquables (DASH-002/003, CUI-401), activity feed alimenté par le WebSocket (FEED-*), side panel « État du système », polling 30 s configurable avec refresh ciblé (CUI-402, DASH-005..008), empty state sans plugin (CUI-001) et les 8 états d'interface — validée contre la checklist V-*.

## 3. Prérequis à vérifier

- **04-03 VALIDATED** : navigation opérationnelle (la page est atteignable depuis la section Vue générale).
- **04-04 VALIDATED** : endpoints `/api/core/plugins`, `/api/core/health`, `/api/core/plugins/{id}/health` et WebSocket `/api/core/events` disponibles avec leur contrat documenté.
- Les composants requis existent (04-02) : Metric Card, Activity Feed, Status Indicator, Connection Status, Empty/Error State, Skeleton Loader, Side Panel.

Sinon : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/ui/04-dashboard.md` — **intégralement** (objectif §1, wireframe §2, metric cards §3.1, activity feed §3.2, side panel §3.3, interactions §4, états §5, permissions §6, responsive §7).
2. `documentation/design-system/patterns/dashboards.md` — DASH-001..009 (header de vue, max 6 cartes, carte = affichage pur, une seule zone principale, polling, « Updated Xs ago », refresh ciblé).
3. `documentation/design-system/components/cards.md` (CARD-*, METRIC-*) et `documentation/design-system/components/data-display.md` (FEED-001..003, TIMELINE-*, PROG-*).
4. `documentation/design-system/components/monitoring.md` (CONN-001..003, LIVE-001/002, STREAM-001..005) et `documentation/design-system/patterns/asynchronous-operations.md` (ASYNC-*).
5. `documentation/design-system/patterns/empty-states.md` (EMPTY-001..008) et `documentation/design-system/patterns/error-handling.md` (ERR-001..007).
6. `documentation/ui/02-global-layout.md` §5 (états transverses : offline, partial, stale) et `documentation/design-system/patterns/time-and-i18n.md` (TIME-001..004 : horodatages relatifs).
7. Contrat d'API de 04-04 (`/api/core/*`, WebSocket) tel que documenté par ce prompt.

## 5. Tâches à réaliser

1. **Header de vue** (DASH-001) : titre « Dashboard », filtre période des événements, actions à droite : refresh `↻` (DASH-007, non bloquant) et indicateur « Updated Xs ago » (DASH-006 — obligatoire, passe en warning + bouton refresh actif quand les données sont stale, UI 02 §5).
2. **Metric cards** (DASH-002/003, CUI-401) : max 6 cartes en haut, grille responsive (min 160 px, 2–3 rangées en compact) — Plugins (actifs/installés + N en erreur avec dot `failed`), Outils (total — source limitée avant la phase 06 : rendre « — » plutôt que d'inventer), Capacités (« — » avant phase 05), API Gateway (état), MCP Gateway (état), slot conditionnel Permissions (demandes en attente). Toute carte est un **affichage pur cliquable** naviguant vers sa page de gestion (DASH-003, UX-001) ; les pages cibles inexistantes en v1 → lien vers le placeholder de 04-03, pas une carte morte ; donnée manquante = « — » (METRIC-004).
3. **Activity Feed** (contenu principal, FEED-001..003) : derniers événements du système reçus par le WebSocket de 04-04 (`plugin.<id>.state.changed`, santé, navigation, installations) ; item = source (icône + plugin/Core) + événement + horodatage relatif (TIME-002) ; clic → navigation vers la page concernée (CUI-106) ; filtre par type d'événement dans le header ; seul le **nouvel item s'anime** (FEED-002, ANIM-011) ; états loading/empty/error implémentés (FEED-003).
4. **Side panel « État du système »** (320 px, LAYOUT-011) : résumé Core/Plugins/API/MCP (Status Indicator, CONN-001/002 — données stale à la déconnexion, jamais effacées) + notifications récentes non lues (titre + horodatage + lien « Tout voir » → `/notifications` — placeholder de 04-03 tant que la page n'existe pas, phase 09). Le panneau est secondaire : la page reste pleinement utilisable sans lui.
5. **Rafraîchissement** (CUI-402, DASH-005..008) : polling 30 s par défaut, **configurable 5–300 s dans la vue**, persisté (LAYOUT-014) ; temps réel par WebSocket prioritaire (CUI-207) ; mise à jour **ciblée** des lignes/cartes concernées, jamais de re-render global animé (DASH-008) ; compteur de compteurs débounce > 10 événements/s (CUI-210, STREAM-002).
6. **Empty state sans plugin** (CUI-001, EMPTY-003) : les cartes affichent « 0 » ou « — » et restent cliquables ; le feed affiche l'empty state « No plugins installed » + description + bouton primaire « Installer un plugin » → `/plugins`.
7. **Les 8 états d'interface** (UX-006, EMPTY-001..008) : loading (skeletons aux dimensions des cartes et du feed — EMPTY-002), empty (§5.6), error (Error State par zone, bandeau offline global ERR-004 ou Error State du feed avec Retry — les cartes déjà chargées restent affichées, UX-010), partial (badge + tooltip « N of M sources responded », EMPTY-007), offline (bandeau + cache consultable + actions distantes désactivées), success/disabled/read-only selon les règles.
8. **Responsive** (UI 04 §7, LAYOUT-BP-001) : compact — cartes sur 2–3 rangées, side panel en overlay, feed zone principale ; wide — 6 cartes sur une rangée, contenu borné par `layout.content.max`.
9. **Validation checklist** : exécuter les points V-01..V-37 applicables à la page et documenter le résultat dans le compte rendu.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est proposée à la validation humaine.
- Toute modification imprévue de 04-01..04-04 (ex. un champ manquant au contrat d'API) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques.
- Règles : DASH-001..009, CUI-401..403, CUI-207..210, FEED-001..003, METRIC-001..004, CARD-001..008, CONN-001..003, STREAM-001..005, EMPTY-001..008, ERR-001..007, ASYNC-001..008, TIME-001..004, LAYOUT-011/013/017, UX-001..010, I18N-001, V-01..V-37 (applicables).
- Le Dashboard ne contient aucune donnée métier et n'agrège rien qui ne vienne pas de l'API de 04-04 : pas d'appel direct aux composants du Core (ARCH-002 s'applique aussi à l'UI).
- Les cartes des fonctionnalités non encore livrées (outils, capacités, MCP) affichent « — » et leur statut `unknown` : ne jamais simuler une donnée.

## 7. Fichiers et composants concernés

- Créés : page `/dashboard` (composants Vue : MetricCards, ActivityFeed, SystemStatusPanel), hooks/contrôleurs de polling + WebSocket, filtre de période.
- Modifiés : route `/dashboard` de 04-03 (remplacement du placeholder) ; éventuellement le client API de 04-04 (additions typées).

## 8. Tests attendus

- **Rendu et données** : les 5–6 cartes affichent les valeurs de l'API de 04-04 avec fixture hello-world (3 plugins simulés dont 1 en erreur → dot `failed` + glyphe) ; chaque carte navigue vers sa destination.
- **Temps réel** : désactivation du plugin via l'API → la ligne du feed apparaît (seul le nouvel item s'anime) et la carte Plugins se met à jour **sans re-render global** (vérification par instrumentation) ; throttle vérifié sous rafale (> 10 événements/s — CUI-210).
- **Polling** : intervalle par défaut 30 s ; configurable à 5 s et 300 s et persisté (DASH-005) ; refresh manuel non bloquant (DASH-007) ; « Updated Xs ago » passe en warning sur données stale (DASH-006).
- **États (cas d'échec)** : **zéro plugin** → empty state CUI-001 avec action vers `/plugins` (jamais une page vide) ; **arrêt du Core API** → bandeau offline + cartes conservées (CONN-002) + actions distantes désactivées avec tooltip (ERR-004) ; **WebSocket interrompu puis rétabli** → réconciliation, compteur de reconnexion (CONN-003) ; **source partielle** → badge + tooltip « N of M sources responded » (EMPTY-007) ; **donnée manquante** → « — » (METRIC-004).
- **A11y** : aria-live sur l'arrivée d'événements du feed, noms accessibles des cartes cliquables, reduced-motion, contrastes.

## 9. Critères d'acceptation

1. `/dashboard` reproduit l'anatomie de UI 04 : header de vue, ≤ 6 metric cards cliquables, activity feed en zone principale, side panel 320 px.
2. Le feed est alimenté par le WebSocket de 04-04 avec rafraîchissement ciblé (DASH-008) et throttle (CUI-210).
3. Le polling est 30 s par défaut, configurable 5–300 s, persisté ; « Updated Xs ago » obligatoire (DASH-005/006).
4. Sans plugin, la page reste utile : empty state CUI-001 avec action « Installer un plugin ».
5. Les 8 états d'interface sont implémentés et démontrés par tests (UX-006, EMPTY-001..008).
6. Toute donnée manquante est rendue « — », jamais masquée ni simulée (METRIC-004, UX-010).
7. La checklist V-01..V-37 applicable est verte (SHOULD non respectés justifiés).
8. Aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés, tests et résultats (y compris les scénarios d'échec), critères validés avec preuve (captures des états), résultat de la checklist V-*, risques, décisions à arbitrer (ex. données des cartes avant les phases 05/06).

- **VALIDATED** : page complète, temps réel et états vérifiés, checklist verte.
- **PARTIAL** : par exemple side panel partiel (notifications réelles en phase 09) — restes listés.
- **BLOCKED** : 04-03 ou 04-04 non validés, ou contrat d'API divergent non résolu.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement) ; `prompts/` (hors rapports produits) ; les décisions VALIDATED.
- L'API de 04-04 au-delà d'additions typées justifiées ; les composants de 04-02 hors usage conforme.
- Les pages Plugins (04-06) et l'intégration des vues (04-07) ; le backend Python hors corrections justifiées.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas transformer le Dashboard en dashboard métier (VIS-ID-001, ARCH-001) : les cartes décrivent l'écosystème Orbit, rien d'autre.
- Le refresh ciblé (DASH-008) est le point le plus souvent raté : un re-render global « qui marche » viole la règle et le pattern de performance ; instrumenter le test, ne pas l'estimer à l'œil.
- Les sources non livrées (outils, capacités, MCP, permissions) ne doivent pas produire d'états d'erreur en cascade : `unknown`/« — » est la réponse correcte, une carte en Error State pour une fonctionnalité non implémentée est un défaut (AGENT-002).
- L'horodatage relatif (TIME-002) doit se mettre à jour sans polluer le DOM : throttle, puis aria-live approprié.
- La déconnexion WebSocket ne doit jamais vider le feed (CONN-002) : données conservées + bandeau, testé explicitement.
