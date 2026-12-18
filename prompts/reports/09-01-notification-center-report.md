# Rapport — Prompt 09-01 (NotificationCenter côté Core)

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** — les critères AC1–AC7 sont couverts et prouvés par des tests réels
(`ruff`, `ruff format --check`, `mypy` verts ; `make test` complet **1448 passed, 4
warnings**). Les frontières de phase restent celles annoncées : le cycle de vie des
demandes d'action et l'export sont **09-02**, le rendu (panneau, toasts, modale,
dépliage des groupes) est **09-03**, et le canal IPC des notifications pour les
plugins en sous-processus n'existe pas encore dans `orbit.ipc/1` (surface fermée
proprement par `CapabilityUnavailable`).

Revue orchestrateur : `ruff`/`format`/`mypy` verts (rejoués), tests ciblés notifications
**35 passed** (rejoués), `make test` complet **1448 passed** (rejoué). Décisions appliquées :
- **Bump SDK 1.7.0** pour l'extension additive `ctx.ui.notify` (appliqué par l'orchestrateur :
  `sdk/src/orbit/sdk/version.py`, `sdk/pyproject.toml`, `sdk/CHANGELOG.md`, `ORBIT_SDK_VERSION`
  dans `core/src/orbit/core/version.py`, et les deux tests épinglant la version).
- **Rétention 30 j et quotas (fenêtre 60 s, 60 par source)** acceptés à titre provisoire
  (configurables, à calibrer).
- Divergence doc : `design-system/plugins/component-api.md` montre encore
  `notify.push({ …, source: pluginId })` alors que CUI-1301 l'interdit → consignée en **G7**
  de `documentation-corrections.md` (non appliquée).

## Résumé des changements

- Nouveau composant Core `NotificationCenter` (`INotificationCenter`), enregistré au
  bootstrap sous le nom `notification-center` : réception, validation, persistance,
  agrégation anti-spam, diffusion et rétention.
- Modèle complet de 13 §1 : `id`, `source` vérifiée, `category`, `level`,
  `priority`, `title`, `body`, `actions[]`, `request_state`, `expires_at`,
  `context`, `read`, `created_at`, `read_at`, `answered_at`, `answered_by`,
  `channels`, champs d'agrégation. La demande d'action est **stockée** seulement
  (cycle de vie = 09-02).
- Persistance dans `data/core/orbit.db` via la **migration 8** (UI-DEC-P07) :
  reconstruction en place de la table `notifications` (jamais consommée avant
  09-01), colonnes explicites + index. `action_requests` est laissée intacte (09-02).
- Identité vérifiée (CUI-1301) : `ctx.ui.notify` n'accepte **jamais** `source` ; le
  proxy SDK le refuse (`PermissionDenied`, journalisé) et le provider Core le
  re-stampe en défense en profondeur (`plugin:<id>`).
- API SDK : `ctx.ui.notify.toast(...)` / `ctx.ui.notify.push(...)` (contrat
  component-api + `priority` / `expires_at` / `context` de UI-EVOL-02), texte pur
  (CUI-1302).
- Priorités → canaux (CUI-1306) portés par le champ `channels` de la notification :
  `low` = centre + badge (jamais de toast), `normal` = centre + toast, `critical` =
  centre + toast persistant (+ modale pour les interactives).
- Anti-spam (CUI-1307) : agrégation par `(source, category, level)` sur fenêtre
  glissante (60 s par défaut), quotas par source (60 / fenêtre par défaut) ;
  dépassement = agrégation forcée, **jamais de perte silencieuse** ; les demandes
  critiques ne sont jamais agrégées.
- Diffusion : `core.notification.created` / `core.notification.read` sur l'EventBus,
  ajoutés à la liste blanche du canal temps réel `/api/core/events` (04-04) : pas de
  polling côté UI.
- API d'administration : liste filtrée et paginée (catégorie, niveau, priorité,
  source, état de demande, lu), compteurs (badge de non-lues + demandes critiques en
  attente), détail, marquage lu unitaire et global.
- Rétention (CUI-1315) configurable via la nouvelle section additive
  `[notifications]` (`retention_days = 30`, `aggregation_window_seconds = 60`,
  `source_quota_per_window = 60`) ; purge au démarrage des informatives expirées ou
  trop anciennes, **jamais** des décisions humaines.

## Fichiers créés / modifiés

**Créés**

- `core/src/orbit/core/notifications/__init__.py`
- `core/src/orbit/core/notifications/model.py` (modèle, enums, canaux, validation)
- `core/src/orbit/core/notifications/store.py` (SQL typé sur `orbit.db`)
- `core/src/orbit/core/notifications/aggregation.py` (anti-spam + quota)
- `core/src/orbit/core/notifications/center.py` (`INotificationCenter`, `NotificationCenter`)
- `tests/unit/test_notifications.py`
- `tests/unit/test_admin_api_notifications.py`
- `tests/integration/test_notifications_flow.py`
- `prompts/reports/09-01-notification-center-report.md`

**Modifiés**

- `core/src/orbit/core/storage/core_db.py` — migration 8 (`notification-center-schema`).
- `core/src/orbit/core/events/model.py` — `core.notification.created` / `.read`.
- `core/src/orbit/core/api/events_ws.py` — familles de notifications dans la whitelist UI.
- `core/src/orbit/core/config/schema.py`, `core/src/orbit/core/defaults.py` — `[notifications]`.
- `core/src/orbit/core/sdkhost/providers.py` — `SdkUiProvider.notify`.
- `core/src/orbit/core/sdkhost/factory.py` — injection du centre dans le contexte SDK.
- `core/src/orbit/core/app.py` — construction/enregistrement/câblage au bootstrap.
- `core/src/orbit/core/api/models.py`, `service.py`, `routes.py` — modèles, méthodes et endpoints.
- `sdk/src/orbit/sdk/ui.py` — `NotificationAccess` (`ctx.ui.notify`).
- `sdk/src/orbit/sdk/_host.py` — `UiProvider.notify` (défaut fermé).
- `tests/unit/test_config_schema.py`, `tests/unit/test_admin_api_events_ws.py`,
  `tests/integration/test_event_bus_wiring.py` — attentes additives (section de config,
  familles autorisées, ordre d'arrêt du nouveau composant).

## Composants

| Composant | Rôle |
|---|---|
| `NotificationCenter` | Mécanisme Core : émission, agrégation, lecture, rétention, diffusion |
| `NotificationStore` | Unique écrivain SQL de `notifications` (ARCH-001, STOR-002) |
| `NotificationAggregator` | Fenêtre glissante + quota par source (CUI-1307) |
| `Notification` / enums | Modèle de 13 §1, canaux dérivés (CUI-1306) |
| `NotificationAccess` | Proxy SDK `ctx.ui.notify` (identité injectée, CUI-1301) |
| `SdkUiProvider.notify` | Adaptateur Core : stamp de la source vérifiée, erreurs canoniques |
| Endpoints `/api/core/notifications*` | Liste, compteurs, détail, marquage lu unitaire/global |

## Architecture

### Modèle et validation
`Notification` est un dataclass immuable validé à la construction : source
`core`/`plugin:<id>`, titre non vide borné (512), corps borné (16 Ko), actions
bornées et cohérentes avec la catégorie, contexte JSON-sérialisable, horodatages
ISO 8601, `aggregation_count >= 1`. `title`/`body` sont conservés **verbatim**
(aucun échappement, aucune interprétation) : la sécurité vient du rendu texte de
l'UI (CUI-1302, SEC-006), pas d'une réécriture Core.

### Persistance
Migration 8 : table `notifications` reconstruite avec 20 colonnes explicites
(identité, source, catégorie, niveau, priorité, titre, corps, actions JSON, état de
demande, contexte JSON, canaux JSON, `"read"`, horodatages, expiration, groupe
d'agrégation) et 6 index. Les lignes de l'ancienne table placeholder sont
préservées. `action_requests` reste inchangée pour 09-02. Aucune donnée applicative
de plugin n'est stockée ici (DEC-P09).

### Diffusion
Le centre publie via un producteur `core.notifications` :
- `core.notification.created` (projection complète + `unread_count`),
- `core.notification.read` (`notification_ids` + `unread_count`).

La publication est `publish_threadsafe` (les hooks de cycle de vie SDK peuvent
appeler depuis un worker) ; un bus non démarré est journalisé en debug, jamais une
exception traversant le plugin. Les deux familles sont ajoutées à
`UI_EVENT_PATTERNS`, donc livrées par le WebSocket `/api/core/events` (enveloppe
DEC-T15, backpressure DEC-T15 existante).

### Anti-spam et quotas
Clé de groupe = `source|category|level`. Un groupe existe déjà dans la fenêtre →
incrément du compteur, titre/résumé mis à jour (« N warnings notifications from
ci-monitor »), même ligne persistée. Au-delà du quota par source, l'agrégation est
forcée : rien n'est jeté. Les notifications `interactive` et `critical` sont
exclues de l'agrégation (une demande critique n'est jamais écrasée par un groupe).

### Rétention
`[notifications].retention_days` (30 par défaut) borne la purge des **informatives**
expirées (`expires_at < now`) ou plus anciennes que la rétention. Les interactives et
décisions (`request_state` non nul) ne sont jamais purgées par cette rétention
(CUI-1315) : purge explicite et export restent 09-02.

## Tests exécutés et résultats exacts

| Commande | Résultat |
|---|---|
| `uv run ruff check core/src sdk/src tests` | **All checks passed** |
| `uv run ruff format --check core/src sdk/src tests` | **283 files already formatted** |
| `uv run mypy` | **Success: no issues found in 161 source files** |
| `uv run pytest tests/unit/test_notifications.py tests/unit/test_admin_api_notifications.py` | **24 passed** |
| `uv run pytest tests/integration/test_notifications_flow.py` | **11 passed** |
| `uv run pytest tests/unit/test_admin_api_events_ws.py tests/integration/test_event_bus_wiring.py` | **18 passed** |
| Suites impactées (storage, event bus/model, config schema, SDK context, UI bridge, admin events/navigation) | **aucun échec** (2 attentes additives corrigées puis vertes) |
| `make test` | **1448 passed, 4 warnings in 437.85s** |

Les deux tests préexistants ajustés l'ont été pour des raisons additives, pas pour
masquer un régression : `test_everything_else_is_filtered_out` affirmait que
`core.notification.created` ne devait **pas** passer le filtre UI (l'inverse est
désormais l'exigence 09-01) et `test_bus_stops_before_the_http_server` fige la liste
exacte d'ordre d'arrêt, à laquelle `notification-center` s'ajoute. Aucun test connu
comme flaky n'a échoué sur ce run complet.

## Mapping AC1–AC7

| AC | Preuve | Résultat |
|---|---|---|
| AC1 plugin → SDK → persistée + EventBus + API admin | `test_plugin_notification_is_persisted_published_and_listed` | **PASS** |
| AC2 source toujours vérifiée, falsification rejetée + journalisée | `test_forged_source_is_rejected_and_logged`, `test_emission_without_verifiable_source_is_rejected` | **PASS** |
| AC3 trois priorités → canaux (champ vérifié) | `TestPriorityChannels` (4 paramétrages + `low` sans toast) | **PASS** |
| AC4 agrégation `(source, type)` + quotas | `TestAggregation`, `test_quota_exceeded_aggregates_without_loss` | **PASS** |
| AC5 survie au redémarrage + rétention configurable/testée | `test_notifications_and_read_state_survive_a_restart`, `TestRetention` | **PASS** |
| AC6 `created`/`read` publiés et consommables | assertions EventBus des intégrations + `TestCoreSideFilter` (whitelist WS) | **PASS** |
| AC7 documentation intacte, aucun commit | `git status documentation/` vide ; aucun commit | **PASS** |

### Couverture des tests §8

- **Unitaires** : validation du modèle (source, titre, actions/état, style, expiration,
  texte pur) ; agrégation 12 warnings → 1 groupe ; priorité → canaux ; purge de
  rétention (informatives expirées/anciennes supprimées, interactive conservée).
- **Intégration** : émission `ctx.ui.notify` → ligne persistée + `core.notification.created`
  + lecture API admin ; marquage lu unitaire/global → `core.notification.read` +
  compteur ; redémarrage simulé par réouverture du `StorageManager` sur le même home
  (notification et `read_at` conservés).
- **Échecs explicites** : source falsifiée (`"core"`, autre plugin) rejetée et
  journalisée + défense en profondeur du provider ; source vide rejetée ;
  HTML/markup stocké tel quel (jamais exécuté) ; émission après `_invalidate()` →
  `PluginUnloadedError` ; quota dépassé → agrégation (compteur 5) sans perte.

## Écarts et limites

1. **Structure des tests** : le prompt cite `tests/notifications/` ; la convention
   du dépôt est `tests/unit/` + `tests/integration/` (development-conventions §1),
   donc les tests sont dans ces dossiers.
2. **Canal IPC** : les plugins en sous-processus reçoivent `CapabilityUnavailable`
   sur `ctx.ui.notify` (le protocole `orbit.ipc/1` n'a pas encore de message de
   notification). En cours de processus (mode par défaut), la surface est complète.
   C'est une limite documentée, pas un échec silencieux.
3. **`notify.request`** (UI-EVOL-02) : non implémenté ; `notify.push` accepte les
   champs interactifs (actions, priorité, expiration) et le centre les persiste,
   mais la réponse, l'expiration et le retour au plugin sont 09-02.
4. **Dépliage des groupes** : le centre persiste le compteur et le résumé du groupe ;
   l'interface dépliable elle-même est 09-03.
5. **Purge** : elle a lieu au démarrage (et via l'API du centre) ; il n'existe pas
   d'ordonnanceur périodique dans le Core à ce stade. La mécanique `expires_at` est
   posée et testée.
6. **Version SDK** : `ctx.ui.notify` est une addition rétrocompatible qui relèverait
   formellement d'un MINOR (`SDK_VERSION` 1.6.0 → 1.7.0). Le bump n'est pas appliqué
   ici (le prompt ne le demande pas et plusieurs tests de phases antérieures
   asservissent la version courante) ; **décision humaine recommandée**.

## Divergences documentaires éventuelles (à arbitrer, non appliquées)

- `documentation/design-system/plugins/component-api.md` §2 montre
  `notify.push({ title, body, source: pluginId })`. La règle CUI-1301 (identité
  injectée par le proxy, l'émetteur ne peut pas mentir) impose l'inverse : le SDK
  **refuse** `source`. Le contrat doit être corrigé dans la documentation (proposition,
  `documentation/` intacte).
- `notify.request(...)` y est décrit comme VALIDATED (UI-EVOL-02) alors que 09-01
  limite volontairement le périmètre au modèle/stockage : sa réalisation effective
  est 09-02.

## Décisions humaines nécessaires

1. **Rétention par défaut** : 30 jours pour les informatives (proposé par 13 §7 et
   appliqué) ; confirmer la valeur.
2. **Quotas d'agrégation** : fenêtre 60 s et quota 60 émissions/source/fenêtre
   (valeurs par défaut, configurables). À calibrer si besoin.
3. **Bump de version SDK** 1.7.0 pour `ctx.ui.notify` (cf. écarts).
4. **Correction du contrat `notify.push`** (suppression de `source`) dans
   `component-api.md`.

## Conformité de fin de prompt

- `documentation/` : **intacte** (aucune modification, vérifié par `git status`).
- `prompts/README.md` et les prompts : non modifiés ; seul ce rapport est créé.
- **Aucun commit, push, stash, checkout ou reset** ; les changements des phases
  précédentes sont préservés.
- Aucune logique métier dans le NotificationCenter : il transporte et valide, il
  n'interprète jamais (CUI-002, ARCH-001).
