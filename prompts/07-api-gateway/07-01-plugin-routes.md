# PROMPT 07-01 — Enregistrement et routage des routes de plugins

| | |
|---|---|
| **Identifiant** | 07-01 |
| **Phase** | 07 — API Gateway |
| **Ordre** | 36 / 51 |
| **Prérequis** | 03-01 VALIDATED · 05-02 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) qui opère un **serveur web unique possédé par le Core** (VALIDATED — DEC-V07) : les plugins n'hébergent jamais de serveur HTTP, ils déclarent des handlers et le Core les expose (bénéfices : surface d'authentification unique, routage et versioning cohérents, permissions et audit centralisés, aucun conflit de port). Les plugins n'accèdent au Core qu'au travers du SDK (ARCH-002) ; les routes sont des capacités `kind: api` (11) et l'autorisation à chaque invocation est déjà en place (05-02, ARCH-004). Le framework web (FastAPI recommandé) est isolé dans l'ApiGateway : le Core n'expose jamais les types du framework aux plugins (DEC-P01).

## 2. Objectif

Implémenter l'enregistrement des routes de plugins (`ctx.api.register`) et l'**ApiGateway** : table de dispatch du Core distincte du framework, résolution et routage des URLs versionnées, gestion des états (404/503), validation des entrées par les schémas déclarés, découverte OpenAPI, et garde-fou d'erreurs masquant les exceptions de plugins.

## 3. Prérequis à vérifier

1. Prompt **03-01 VALIDATED** : SDK avec `PluginContext` (07 §3.4 : `ctx.api`) et erreurs canoniques.
2. Prompt **05-02 VALIDATED** : PermissionManager et séquence des proxys (CORE-006) — les invocations de routes sont autorisées à chaque appel.
3. Prompt **00-03 VALIDATED** ; LifecycleManager (02-04) et PluginRegistry (02-02) opérationnels (mise à jour de la table de dispatch à chaque transition).
4. Vérifier dans `prompts/reports/decisions-journal.md` : tranchage **DEC-P01** (framework web) et **OQ-01** (Python) — le choix du framework conditionne l'implémentation du routeur racine ; appliquer le tranchage, ne pas choisir soi-même.
5. Vérifier si **03-05** (RuntimeManager, subprocess) est VALIDATED : le support IPC des routes (API-IPC-001) n'est implémenté que dans ce cas.

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/architecture/10-api-gateway.md` — §1 (principe DEC-V07), §2 (choix du framework DEC-P01, routeur racine), §3 (enregistrement API-REG-001/002), §4 (routage, schéma d'URL, 404/503), §5 (conflits), §6 (versioning API-VER-001), §7 (découverte OpenAPI), §9 (format d'erreur, API-ERR-001/002), §10 (formats communs), §11 (subprocess, API-IPC-001).
2. `documentation/architecture/09-runtime-and-dependencies.md` — §4 (Host Agent : `registerRoute` via IPC, protocole `orbit.ipc/1`).
3. `documentation/architecture/03-core-components.md` — §1/§3 (responsabilité et contrat `IApiGateway` : « ne contient pas de logique de route »), §4 (séquence des proxys).
4. `documentation/architecture/07-plugin-sdk.md` — §3.4 (`ApiRegistrar` : chemins relatifs, schémas), §7 (erreurs).
5. `documentation/architecture/05-plugin-manifest.md` — §2/§3 (capacités `kind: api`, `api-name`, MANIFEST-001).
6. `documentation/architecture/11-capability-system.md` — §2 (capacité `api`), §5 (invocation, validation des schémas des deux côtés).
7. `documentation/architecture/17-security.md` — §4 (validation des entrées avant le code plugin, pas de fuite d'erreurs).

## 5. Tâches à réaliser

1. **`ctx.api.register`** (SDK) : enregistrement de handler avec méthode, chemin **relatif**, schémas optionnels requête/réponse, summary ; uniquement pendant **Initialize** (API-REG-001 — l'appel échoue en dehors) ; doublon (méthode+chemin+version) du même plugin rejeté à l'Initialize (API-REG-002) ; l'inscription alimente le rapprochement manifeste (MANIFEST-001) et le CapabilityRegistry (`kind: api`).
2. **ApiGateway — table de dispatch du Core (API-RT-001)** : table gérée par le Core, mise à jour à chaque transition de plugin (activation/désactivation/pause/stop) ; le framework ne connaît qu'un pattern générique, la résolution `(plugin_id, api_name, major, path)` se fait dans la table — aucune manipulation de la table de routage du framework à chaud.
3. **Schéma d'URL et versioning** : `/api/plugins/{plugin_id}/{api_name}/v{major}/{...path}` ; la version majeure est dans l'URL, coexistence de `v1`/`v2` par plugin (API-VER-001) ; chaque capacité `api` versionnée est une capacité distincte dans le CapabilityRegistry (autorisation par version).
4. **Résolution et états** : plugin inexistant → `404` avec corps d'erreur standard ; plugin inactif/en pause/en cours de Stop → `503` + `Retry-After` + corps standard (`PLUGIN_INACTIVE` / `CAPABILITY_UNAVAILABLE`) ; collision avec une route Core impossible (espaces `/api/core/` vs `/api/plugins/`).
5. **Validation des entrées** : si le handler déclare des schémas, valider requête (et normaliser la réponse) **avant** d'atteindre le code plugin (17 §4) ; entrée invalide → `VALIDATION_FAILED` sans exécuter le handler.
6. **Découverte** : `GET /api/core/openapi.json` (spécification agrégée Core + plugins actifs), `GET /api/plugins` (inventaire des plugins actifs et de leurs capacités api — découverte ≠ autorisation, ARCH-004), `GET /api/plugins/<id>/openapi.json` par plugin (généré des schémas déclarés) ; inventaire public, invocation autorisée.
7. **Garde-fou d'erreurs** : exception du handler → `PLUGIN_ERROR` + `request_id` dans le corps standard ; jamais d'exception brute, jamais de stack trace ni de chemin système (API-ERR-001/002) ; les détails vont dans les logs du plugin (corrélation `request_id`, 03 §6).
8. **Subprocess (API-IPC-001)** si 03-05 est livré : enregistrement de route via IPC (`registerRoute`, 09 §4) et invocation du handler par JSON-RPC ; le handler est un invocateur distant avec `PLUGIN_UNREACHABLE` → 503 ; sinon, préparer le point d'injection et le signaler dans le compte rendu.

## 6. Contraintes techniques

- Règles structurantes : API-REG-001/002, API-RT-001, API-VER-001, API-ERR-001/002, API-IPC-001, DEC-V07, MANIFEST-001, CORE-006, ARCH-004.
- Le Core n'expose **jamais** les types du framework aux plugins : les contrats SDK (`ApiRequest`/`ApiResponse`) sont des types Orbit ; le framework est confiné dans l'ApiGateway (réserve DEC-P01).
- L'autorisation des invocations est déléguée au PermissionManager (05-02) : l'ApiGateway n'évalue pas lui-même les grants ; dans ce prompt, les routes de plugins sont appelables par les principaux internes selon les grants existantes ; l'authentification des clients externes est le prompt 07-02 (la laisser en état cohérent, refus par défaut pour les principaux externes dès maintenant — API-AUTH-001).
- **Interdiction de modifier `documentation/`** ; correction nécessaire → signalée dans le compte rendu.
- Si une tâche nécessite de modifier un composant d'une phase précédente (ex. serveur HTTP minimal de 01-02, proxys de 05-02, rapprochement manifeste) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander une validation si une décision VALIDATED est remise en cause.
- **Aucun commit ni push git automatiques.**
- Le framework web effectif suit le tranchage DEC-P01 de `prompts/reports/decisions-journal.md` ; en l'absence de tranchage, s'arrêter avec BLOCKED plutôt que d'implémenter sur la recommandation non validée.

## 7. Fichiers et composants concernés

- Core : `orbit.core.api_gateway` (ApiGateway, table de dispatch, garde-fou, découverte) ; intégration LifecycleManager (mise à jour de la table aux transitions) ; serveur HTTP de 01-02 étendu (framework tranché en 00-02).
- SDK : `ctx.api.register` réel (remplacement du stub de 03-01 si applicable).
- Storage : rien de nouveau attendu (la table de dispatch est reconstruite des inscriptions) ; documenter si une persistance est introduite.
- Tests : suite API Gateway (enregistrement, routage, erreurs, découverte).

## 8. Tests attendus

Unitaires et d'intégration, au minimum :

1. **Enregistrement** : `register` pendant Initialize → route exposée ; `register` hors Initialize → échec typé (API-REG-001) ; doublon méthode+chemin+version → rejet à l'Initialize (API-REG-002) et plugin en échec avec cause claire.
2. **Routage et conflits** : deux plugins avec le même chemin relatif coexistent (préfixe par plugin) ; `v1` et `v2` coexistent pour la même capacité (API-VER-001) ; résolution incorrecte → 404.
3. **États du fournisseur** : plugin inexistant → `404` standard ; plugin arrêté/en pause → `503` + `Retry-After` + code canonique ; en cours de Stop → 503 immédiat (retrait de la table avant `on_stop`, LC-006).
4. **Validation** : payload non conforme au schéma déclaré → `VALIDATION_FAILED`, handler non exécuté (prouver l'absence d'appel) ; sans schéma déclaré → passage direct (comportement documenté).
5. **Masquage des exceptions** : handler qui lève → réponse `PLUGIN_ERROR` + `request_id`, **aucune** stack trace ni chemin système dans le corps (test : sérialiser la réponse et grep) ; `request_id` retrouvable dans les logs.
6. **Découverte** : `/api/core/openapi.json` agrège Core + plugins actifs ; `/api/plugins` liste les plugins actifs ; openapi par plugin reflète les schémas déclarés.
7. **Versioning de capacité** : autorisation par version — une grant sur `api:...:pulls@1` ne couvre pas `@2`.
8. **Subprocess** (si 03-05 livré) : enregistrement via IPC, invocation distante, défaillance du processus → `PLUGIN_UNREACHABLE` → 503.

## 9. Critères d'acceptation

1. Un plugin enregistre des routes pendant Initialize et elles sont servies sous `/api/plugins/{plugin_id}/{api_name}/v{major}/...`.
2. La table de dispatch est distincte de la table du framework et se met à jour à chaque transition de plugin.
3. 404 et 503 (avec `Retry-After` et corps d'erreur standard) sont produits selon l'état du plugin fournisseur.
4. Les entrées sont validées contre les schémas déclarés avant le handler.
5. La découverte OpenAPI (agrégée et par plugin) reflète les routes actives et ne confond pas découverte et autorisation.
6. Aucune exception de plugin ne transite brute vers le client (API-ERR-001/002).
7. Aucun type du framework n'apparaît dans les contrats SDK.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, composants concernés, framework web retenu (référence au tranchage DEC-P01 du journal), tests exécutés et résultats (y compris cas d'échec volontaires), critères d'acceptation validés avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. support subprocess différé si 03-05 non livré, politique de Retry-After).

- **VALIDATED** : enregistrement, routage versionné, 404/503, validation, découverte et masquage d'erreurs conformes et testés.
- **PARTIAL** : subprocess différé (03-05 non livré) ou restes identifiés, listés.
- **BLOCKED** : tranchage DEC-P01 absent, SDK ou LifecycleManager insuffisant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et les fichiers de prompts.
- Le PermissionManager (05-02) et les registres (05-01) : consommation uniquement.
- L'authentification externe : implémentée en 07-02 (ne pas anticiper de mécanisme de clés dans ce prompt).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas monter les routes plugins dans la table du framework à chaque activation : c'est précisément ce qu'API-RT-001 interdit (le motif du framework est fixe, la résolution est Core).
- La version dans l'URL est la version **majeure de la capacité api**, pas la version du plugin : ne pas confondre les deux (18 §2.2) — `v1`/`v2` coexistent, les grants sont par version.
- Le retrait des routes au Stop doit précéder `on_stop` (LC-006) : un client doit voir 503/404 immédiatement, jamais une exécution à moitié arrêtée.
- Le garde-fou d'erreurs s'applique **aussi** aux erreurs de validation et de framework : tout corps d'erreur passe par le format commun de 10 §9 ; un traceback par défaut du framework qui fuirait est un échec du critère 6.
- `/api/core/*` et `/api/plugins/*` sont des espaces disjoints : vérifier qu'un plugin ne peut pas enregistrer un chemin qui remonte hors de son préfixe (chemin relatif, normalisation de `..`).
- Ne pas oublier `Retry-After` sur les 503 : les tests doivent le vérifier explicitement.
