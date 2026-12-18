# PROMPT 09-01 — NotificationCenter côté Core

| | |
|---|---|
| **Identifiant** | 09-01 |
| **Phase** | 09 — Notifications |
| **Ordre** | 42 / 51 |
| **Prérequis** | 03-01 VALIDATED · 00-03 VALIDATED · décision UI-EVOL-01 disponible dans `prompts/reports/decisions-journal.md` |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; les plugins n'accèdent au Core qu'au travers du SDK (ARCH-002) avec une identité injectée par les proxys, jamais auto-déclarée (PERM-004, SDK-001). Le Core fournit le mécanisme générique de communication Core/plugins → utilisateur humain et n'interprète jamais la signification métier d'une notification (CUI-002). L'architecture ne comptait pas de composant notifications : l'évolution **UI-EVOL-01** (validée par le commanditaire et consignée dans le journal des décisions) introduit le composant `NotificationCenter` (interface `INotificationCenter`) avec persistance dans `data/core/orbit.db` (UI-DEC-P07, DEC-P09) et diffusion vers l'UI via l'EventBus et le canal temps réel.

## 2. Objectif

Implémenter le `NotificationCenter` côté Core : réception des notifications des plugins via le SDK (identité vérifiée), modèle de notification complet, persistance dans `orbit.db`, diffusion vers l'UI (EventBus + canal temps réel), API SDK `ctx.ui.notify` (toast/push), application des priorités et de l'anti-spam, rétention configurable, événements et API d'administration de lecture.

## 3. Prérequis à vérifier

- 03-01 VALIDATED : socle du SDK (PluginContext, identité, erreurs canoniques, proxys) — l'API `ctx.ui.notify` sera implémentée ici dans le sous-contexte `ctx.ui` existant.
- 01-06 VALIDATED : StorageManager + migrations de `orbit.db` (persistance notifications et décisions).
- 01-03 VALIDATED : EventBus (événements `core.notification.*`) ; 04-04 VALIDATED recommandé pour la diffusion temps réel — si absent, le NotificationCenter publie sur l'EventBus et la diffusion UI sera branchée en 09-03 (le signaler).
- 00-03 VALIDATED ; `prompts/reports/decisions-journal.md` contient la décision **UI-EVOL-01** (et UI-DEC-P06 pour la priorité). Si UI-EVOL-01 est RESTE-OPEN, s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

- `documentation/ui/13-notifications.md` — **§1–3** (modèle de notification, centre, canaux), **§5–7** (cycle de vie, politique d'affichage, persistance et limites), §9 (états du système), §11 (registre des règles CUI-1301 à 1318).
- `documentation/architecture/03-core-components.md` — §1 (liste des composants Core, position du NotificationCenter selon UI-EVOL-01), §5 (EventBus), §6 (LoggingSystem).
- `documentation/architecture/15-configuration-and-storage.md` — §6 (contenu de `data/core/orbit.db`, migrations), §3 (CFG-003).
- `documentation/architecture/07-plugin-sdk.md` — §3.2 (`ctx.secrets`), sous-contexte `ctx.ui` (PLUGIN-API-001 à 006), §4 (identité, `set_health` pour le modèle d'injection).
- `documentation/design-system/plugins/component-api.md` — contrat `notify` actuel (toast/push) à aligner avec PLUGIN-API.
- `prompts/reports/decisions-journal.md` — décisions UI-EVOL-01, UI-DEC-P05/P06/P07.

## 5. Tâches à réaliser

1. **Composant `INotificationCenter`** : créer le composant Core (arch. 03 §1, UI-EVOL-01) : réception, validation, persistance, diffusion, politiques d'expiration ; câblé au bootstrap (01-02).
2. **Réception via le SDK avec identité vérifiée** : les notifications des plugins arrivent par le proxy SDK ; la `source` est injectée par le Core (`plugin:<id>` ou `core`), jamais fournie par l'émetteur (CUI-1301, SDK-001) — une émission sans source vérifiable est **rejetée** avec erreur SDK canonique et journalisée.
3. **Modèle de notification** : implémenter le modèle complet de 13 §1 — `id`, `source`, `category` (informative | interactive), `level` (info|success|warning|error), `priority` (low|normal|critical — UI-DEC-P06), `title`, `body` (texte pur, CUI-1302, SEC-008), `actions[]`, `request_state`, `expires_at`, `context`, `read`, `created_at`, `answered_at`, `answered_by` ; les demandes d'action elles-mêmes sont le périmètre de 09-02 : implémenter ici les champs et le stockage, pas le cycle de vie.
4. **Persistance** : tables dans `data/core/orbit.db` via le mécanisme de migrations (UI-DEC-P07) ; `read`, `expires_at`, historique des décisions prévu (CUI-1311) ; rétention configurable (CUI-1315 : défaut proposé 30 jours pour les informatives, décisions humaines conservées jusqu'à purge explicite).
5. **Diffusion vers l'UI** : publier `core.notification.created` et `core.notification.read` sur l'EventBus ; exposer les notifications sur le canal temps réel `/api/core/events` (filtrage selon 04-04) ; l'UI reçoit les notifications en temps réel, sans polling.
6. **API SDK `ctx.ui.notify`** : implémenter `notify.toast` et `notify.push` alignées sur le contrat PLUGIN-API (component-api.md) et les étendre avec `priority`/`expires_at`/`context` selon UI-EVOL-02 (le contrat exact reste sous la responsabilité de 09-02 pour les demandes) ; erreurs canoniques du SDK en cas de rejet.
7. **Priorités → canaux** : appliquer CUI-1306 — `low` : centre + badge seulement ; `normal` : centre + toast ; `critical` : centre + toast persistant (+ modale pour les demandes, hors périmètre ici) ; la sélection de canal est portée par la notification elle-même (champ), la rendant consommable par l'UI de 09-03.
8. **Anti-spam** : agrégation par (source, type) — « 12 warnings from ci-monitor in the last minute » en une notification groupée dépliable ; quotas d'émission ; les niveaux `low` ne produisent jamais de toast (CUI-1307, TOAST-001).
9. **Rétention et expiration** : purge des notifications informatives expirées selon la rétention configurée (CUI-1315) ; expiration des demandes traitée en 09-02 mais la mécanique `expires_at` est posée ici.
10. **API d'administration** : endpoints de liste (filtres catégorie/niveau/priorité/source/état, pagination), marquage lu (unitaire et global), compteur de non lues ; la réponse aux demandes et l'export sont en 09-02/09-03.

## 6. Contraintes techniques

- ARCH-001/002 (le NotificationCenter est un mécanisme Core, l'émission passe par le SDK) ; CUI-1301 (source obligatoire, identité vérifiée), CUI-1302 (texte pur, SEC-008) ; UI-EVOL-01 (validée, cf. journal) ; UI-DEC-P07 (persistance) ; CUI-1306/1307 (priorités, anti-spam) ; CUI-1315 (rétention) ; PLUGIN-API-001 à 006 ; SDK-001, PERM-004 ; TOAST-001/002 (quotas côté UI, 09-03) ; DEC-P09 (stockage interne).
- **Interdiction de modifier `documentation/`** : toute correction est proposée dans le compte rendu, jamais appliquée.
- Modification imprévue d'un composant d'une phase précédente (SDK, EventBus, stockage) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Aucun commit ni push git automatiques ; vérifier l'état du dépôt avant de commencer.
- Aucune logique métier dans le NotificationCenter : il transporte titre/corps/actions, il ne les interprète pas (CUI-002, ARCH-001).

## 7. Fichiers et composants concernés

- Nouveau : paquet Core `orbit/core/notifications/` (modèle, store `orbit.db`, agrégation, rétention, diffusion) ; extension SDK `orbit.sdk` (`ctx.ui.notify.toast/push`) ; migrations de `orbit.db`.
- Modifié : bootstrap (câblage), EventBus (nouveaux types d'événements), API d'administration (endpoints notifications).
- Tests : `tests/notifications/`.

## 8. Tests attendus

- **Unitaires** : validation du modèle (priorités, niveaux, champs obligatoires) ; agrégation anti-spam (12 émissions en 1 min → 1 notification groupée) ; application des priorités aux canaux ; purge selon rétention.
- **Intégration** :
  - émission par un plugin via `ctx.ui.notify` → notification persistée, événement `core.notification.created` publié, notification disponible via l'API d'administration ;
  - marquage lu (unitaire + global) → événement `core.notification.read`, compteur de non lues à jour ;
  - survie aux redémarrages : redémarrer le Core (fixture de test), les notifications et leur état lu sont conservées.
- **Cas d'échec à couvrir explicitement** : source falsifiée (un plugin tente de s'attribuer la source d'un autre plugin ou de « core ») → rejet + journalisation (CUI-1301) ; émission sans source vérifiable → rejet SDK ; `title`/`body` contenant du HTML ou du markup → stockés et traités comme texte pur, jamais rendus exécutables (CUI-1302) ; émission après Stop du plugin (contexte invalide) → `PluginUnloaded` ; dépassement de quota → agrégation, pas de perte silencieuse.

## 9. Critères d'acceptation

1. Un plugin émet une notification via le SDK ; elle est persistée dans `orbit.db`, publiée sur l'EventBus et visible via l'API d'administration.
2. La `source` est toujours l'identité vérifiée injectée par le proxy ; toute tentative de falsification est rejetée et journalisée.
3. Les trois priorités pilotent correctement les canaux (champ de sélection de canal vérifié par test).
4. L'agrégation anti-spam groupe les émissions par (source, type) et respecte les quotas.
5. Les notifications survivent au redémarrage du Core ; la rétention est configurable et testée.
6. Les événements `core.notification.created` / `core.notification.read` sont publiés et consommables.
7. Aucune documentation modifiée ; aucun commit automatique.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés, composants concernés, tests exécutés et résultats, critères validés avec preuve, risques, décisions nécessitant une intervention humaine (ex. valeurs par défaut de rétention, quotas d'agrégation).

- **VALIDATED** : critères 1–7 remplis ; modèle conforme à 13 §1 ; identité vérifiée prouvée par test.
- **PARTIAL** : diffusion temps réel branchée en 09-03 faute de 04-04, export et demandes d'action reportés, identifiés.
- **BLOCKED** : UI-EVOL-01 non tranchée dans le journal, ou stockage/SDK indisponibles.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- Les autres fichiers de `prompts/` et `prompts/reports/decisions-journal.md` (lecture seule).
- Le cycle de vie des plugins, le système de permissions et les composants des phases 04–08 hors câblage nécessaire.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas implémenter le cycle de vie des demandes d'action (pending/accepted/…) : c'est 09-02 ; se limiter au modèle et au stockage.
- La priorité est un champ **validé à l'émission**, pas une préférence d'affichage libre de l'UI : toute incohérence est un défaut.
- Ne pas confier le marquage « lu » ou la purge aux plugins : seul le Core écrit dans ses tables (ARCH-001, STOR-002).
- L'agrégation ne doit pas écraser une demande d'action critique : vérifier le comportement pour les interactives avant 09-02.
- Le texte pur (CUI-1302) concerne aussi l'export futur : stocker en texte brut, ne pas « pré-rendre ».
