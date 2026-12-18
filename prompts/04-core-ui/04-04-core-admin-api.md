# PROMPT 04-04 — API d'administration du Core consommée par l'UI

| | |
|---|---|
| **Identifiant** | 04-04 |
| **Phase** | 04 — Core UI |
| **Ordre** | 24 / 51 |
| **Prérequis** | 04-01 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit expose un **serveur web unique possédé par le Core** (DEC-V07, arch. 10 §1) : l'UI ne parle jamais aux composants du Core autrement que par cette API (les routes de plugins, `/api/plugins/…`, sont une autre famille — l'ApiGateway des plugins arrive en phase 07, ne pas la pré-implémenter). La facade d'administration est le **PluginManager** (`IPluginManager`, arch. 03 §1/§3) : seul point d'entrée d'administration pour l'UI/CLI. Le temps réel de l'UI est tranché par UI-OQ-05 : un **WebSocket d'administration unique** (`/api/core/events`) multiplexant les événements de l'EventBus filtrés pour l'UI, filtrage appliqué côté Core (option recommandée — à confirmer dans `prompts/reports/decisions-journal.md`). Toute erreur suit le format commun de arch. 10 §9 (API-ERR-001/002) ; chaque requête porte un `request_id` corrélé aux logs (arch. 03 §6).

## 2. Objectif

Implémenter les endpoints d'administration sous `/api/core/*` consommés par les pages du Core UI : liste et détail des plugins, actions de cycle de vie via le PluginManager, santé globale et par plugin, plus le WebSocket `/api/core/events` — avec format d'erreur commun, corrélation `request_id` et authentification locale minimale (jeton loopback selon la décision OQ-05 du journal).

## 3. Prérequis à vérifier

- **04-01 VALIDATED** (le scaffold UI doit pouvoir consommer l'API).
- Phase 02 VALIDATED : `IPluginManager` (02-06), LifecycleManager (02-04), PluginRegistry (02-02) opérationnels.
- Le serveur HTTP de 01-02 (`/api/core/health` minimal) est en place.
- **Décisions disponibles** : `prompts/reports/decisions-journal.md` tranche OQ-05 (authentification — jeton loopback local) et UI-OQ-05 (temps réel — WebSocket unique recommandé). Si UI-OQ-05 n'est pas tranchée vers l'option (a) : s'arrêter avec **BLOCKED** sur la partie WebSocket et le signaler.

## 4. Documents à consulter

1. `documentation/architecture/03-core-components.md` §1 (IPluginManager) et §3 (contrats : list_plugins, get_state, activate, deactivate, uninstall, diagnostics).
2. `documentation/architecture/10-api-gateway.md` — §4 (routage : routes internes du Core sous `/api/core/…`), §8 (authentification : jeton local loopback, refus par défaut pour les principaux externes, OQ-05), §9 (**format commun d'erreur** et codes canoniques), §10 (formats communs : JSON UTF-8, ISO 8601 UTC — TIME-001, pagination).
3. `documentation/architecture/06-plugin-lifecycle.md` §1 (états persistants/transitoires — payload des listes), §4 (timeouts des transitions — les actions sont asynchrones).
4. `documentation/ui/02-global-layout.md` §5/§5.1 (temps réel UI, CUI-207 : mises à jour ciblées, jamais de re-render global) et `documentation/ui/19-open-questions.md` §2 (UI-OQ-05).
5. `documentation/architecture/16-monitoring-and-errors.md` §7 (exposition de l'état de santé : `/api/core/health`, `/api/core/plugins/<id>/health`).
6. `documentation/architecture/03-core-components.md` §6 (corrélation des logs : request_id) et `documentation/ui/12-logs.md` (consommation des corrélateurs côté UI).
7. `prompts/reports/decisions-journal.md` — entrées OQ-05, UI-OQ-05, et toute décision touchant l'auth locale.

## 5. Tâches à réaliser

1. **Endpoints plugins** :
   - `GET /api/core/plugins` — liste des plugins avec états (états persistants et transitoires de 06 §1), versions, mode d'exécution, santé ; format de réponse documenté (schéma versionné) ;
   - `GET /api/core/plugins/{id}` — détail : état, diagnostics (PluginDiagnostics de 02-06), inscriptions (capacités, vues — depuis le registre de 03-02), données (tailles, 15 §4) ;
   - `POST /api/core/plugins/{id}/activate|deactivate|stop|uninstall` — délégation au PluginManager (aucune décision de transition dans l'API — CORE-002) ; résultats **asynchrones** : retour immédiat avec l'identifiant de la transition (handle) + suivi par le WebSocket ; `uninstall` porte `purge_data` (LC-008) ;
   - `GET /api/core/plugins/{id}/health` — santé + historique borné (16 §7).
2. **Santé** : `GET /api/core/health` — état global (étend le minimal de 01-02 : composants, nombre de plugins par état, uptime), horodatage ISO 8601 UTC (TIME-001).
3. **Format d'erreur commun** (10 §9, API-ERR-001/002) : corps `{error: {code, message, plugin_id?, request_id, details?}}` avec les codes canoniques (`NOT_FOUND`, `PLUGIN_INACTIVE`, `CAPABILITY_UNAVAILABLE`, `UNAUTHENTICATED`, `PERMISSION_DENIED`, `VALIDATION_FAILED`, `RATE_LIMITED`, `PLUGIN_ERROR`, `TIMEOUT`, `INTERNAL`) ; jamais d'exception brute, jamais de stack trace ni de chemin système ; middleware transverse appliqué à toutes les routes `/api/core/*`.
4. **Corrélation** : `request_id` généré à chaque requête, propagé dans les logs (arch. 03 §6) et renvoyé dans les erreurs et les en-têtes de réponse.
5. **WebSocket `/api/core/events`** (UI-OQ-05 option a) : connexion unique multiplexant les événements de l'EventBus (01-03) filtrés pour l'UI — cycles de vie (`plugin.<id>.state.changed`, LC-004), changements de navigation (contrat de 03-02), santé (`plugin.<id>.health.changed`), configuration (`core.config.changed`) ; filtrage appliqué **côté Core** (17 §1) ; reconnexion gérée (CONN-003), heartbeat de connexion, réconciliation complète au reconnect (état rattrapé par un GET, pas un replay infini) ; throttle/anti-spam des compteurs (CUI-210, STREAM-002).
6. **Authentification locale minimale** (OQ-05, version minimale) : jeton loopback émis par le Core au démarrage, requis par l'UI ; refus par défaut pour tout principal non local (API-AUTH-001) ; chaque requête journalisée (principal, route, décision — 12 §7). Version minimale uniquement : pas de clés nommées ni d'écran de gestion (phases 05/07).
7. **Documenter l'API** : schémas de requête/réponse (pydantic) + référence des codes d'erreur, servis (ex. `/api/core/openapi.json` — 10 §7) pour que les prompts UI suivants consomment un contrat figé.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est proposée à la validation humaine.
- Toute modification imprévue d'un composant des phases précédentes (01-02, 01-03, 02-02, 02-04, 02-06, 03-02) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques.
- Règles : API-ERR-001/002, API-AUTH-001, API-RT-001 (table de dispatch Core distincte du framework), DEC-V07, CORE-001/002/006, LC-001..008, GLOB-002 (le Core est le seul serveur HTTP), TIME-001, I18N-001 (messages d'erreur en anglais), CUI-207/210, STREAM-002.
- Aucune route plugin sous `/api/plugins/…` dans ce prompt (phase 07) ; l'espace `/api/core/` reste disjoint (10 §5).
- Le WebSocket ne contourne pas ARCH-004 : il expose des événements, jamais des décisions d'autorisation précalculées.

## 7. Fichiers et composants concernés

- Créés : module d'API d'administration du Core (routes `/api/core/*`, middlewares erreur/corrélation, auth loopback), gestionnaire WebSocket `/api/core/events`, schémas pydantic + doc d'API.
- Modifiés : serveur HTTP de 01-02 (montage des routes core) ; éventuellement EventBus (01-03) pour un abonné dédié UI — à justifier.
- Côté UI : client API typé consommé par 04-05/04-06/04-07 (dans `ui/`).

## 8. Tests attendus

- **Endpoints** : liste/détail avec états exacts (fixture hello-world : Installed → Active → Disabled) ; diagnostics accessibles ; actions activate/deactivate/stop/uninstall déclenchent les transitions via le PluginManager (vérifier la délégation, pas de raccourci direct au LifecycleManager) ; `uninstall(purge_data: false)` conserve les données (LC-008).
- **Erreurs normalisées** : plugin inconnu → 404 `NOT_FOUND` ; action sur plugin en transition → erreur explicite (LC-001) ; action inconnue → 404/405 ; **cas d'échec** : lever une exception interne volontairement → réponse `INTERNAL` + `request_id`, sans stack trace ni chemin système (API-ERR-002, vérifié par assertion sur le corps).
- **Corrélation** : le `request_id` de la réponse se retrouve dans les logs de la requête (test d'intégration logging).
- **WebSocket** : abonnement → activation d'un plugin → événement `plugin.<id>.state.changed` reçu ; reconnexion → réconciliation complète (pas de perte silencieuse) ; filtrage Core vérifié (un événement non destiné à l'UI n'est pas transmis) ; heartbeat/fermeture propre.
- **Auth** : requête sans jeton → 401 `UNAUTHENTICATED` ; jeton invalide → idem ; l'UI de dev avec jeton → 200.
- **Temps** : horodatages ISO 8601 UTC (TIME-001) ; pagination `limit`/`cursor` sur les listes (10 §10).

## 9. Critères d'acceptation

1. Les endpoints `/api/core/plugins*` et `/api/core/health` répondent conformément aux contrats documentés, alimentés par le PluginManager.
2. Toutes les erreurs suivent le format commun de 10 §9 avec les codes canoniques, sans fuite d'exception (API-ERR-001/002).
3. Chaque requête porte un `request_id` corrélé aux logs.
4. Le WebSocket `/api/core/events` multiplexe les événements de l'EventBus filtrés côté Core, avec reconnexion et réconciliation.
5. L'authentification locale minimale (jeton loopback, OQ-05) est en place, refus par défaut documenté.
6. Les actions asynchrones retournent un handle et le suivi se fait par événement, conformément à LC-004.
7. L'API est documentée (schémas + codes) et consommable par un client typé de l'UI.
8. Aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés, référence du contrat d'API (endpoints, payloads, codes), tests et résultats (y compris les erreurs déclenchées volontairement), critères validés avec preuve, risques, décisions à arbitrer (ex. évolution du jeton loopback).

- **VALIDATED** : endpoints + WebSocket conformes, erreurs normalisées, auth minimale fonctionnelle, tests verts.
- **PARTIAL** : par exemple WebSocket livré mais réconciliation partielle — restes listés.
- **BLOCKED** : décision UI-OQ-05 absente ou contradictoire, ou prérequis manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement) ; `prompts/` (hors rapports produits) ; les décisions VALIDATED.
- L'espace `/api/plugins/…` et tout mécanisme de l'ApiGateway des plugins (phase 07) ; les registres de permissions (phase 05).
- Le UI Host au-delà du client API typé (les pages sont 04-05 et suivantes).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Les actions de cycle de vie sont asynchrones (timeouts de 06 §4 : Initialize 30 s, Stop 20 s…) : ne jamais bloquer la requête HTTP sur la fin d'une transition — sinon les timeouts HTTP masqueront les échecs de transition.
- Ne pas exposer de données des plugins au-delà de ce que les pages du Core UI consomment (CUI-1502) : le détail plugin expose les données de navigation des vues, pas leur contenu.
- Le filtrage côté Core du WebSocket est une exigence de sécurité (17 §1) : même en v1 sans permissions, ne pas construire un broadcast naïf qui deviendrait un trou en phase 05.
- La réconciliation après reconnexion doit reposer sur un état interrogeable (GET), pas sur un historique d'événements rejoué : sinon CUI-207 produira des incohérences d'affichage.
- Ne pas dupliquer l'état des plugins côté API : la source est le PluginRegistry (02-02), l'API est une projection — sinon les états divergeront de LC-004.
