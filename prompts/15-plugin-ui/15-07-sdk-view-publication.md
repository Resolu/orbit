# PROMPT 15-07 — Publication de vue par le SDK, payloads et reprise

| | |
|---|---|
| **Identifiant** | 15-07 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 64 / 68 |
| **Prérequis** | 15-02 VALIDATED · 15-06 VALIDATED · 03-05 VALIDATED |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : 54 tests backend et 21 Vitest rejoués, reprise réelle incluse, typecheck/lint verts) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; les plugins n'accèdent au Core que par le SDK (ARCH-002). Le descriptif de vue `orbit.view/1` est aujourd'hui publié par un `PUT` HTTP authentifié avec le jeton loopback, c'est-à-dire par un opérateur, et non par le plugin lui-même : c'est le manque n°2 constaté par un plugin réel (`next_step.md` §3.2). Sans publication par le plugin, une vue ne peut pas refléter ses données courantes, et après un redémarrage du Core elle n'est plus servie tant qu'un opérateur ne la republie pas.

Ce prompt ajoute la surface SDK `ctx.ui.publish_view`, la gestion Core des révisions (attribuées par le Core, GET non mutant), le cycle de vie borné des payloads de résultats, et la reprise après redémarrage. La publication ne concerne que le mode **déclaratif** : une vue `renderer: web` ne publie pas de descriptif (sa page est servie par 15-03) ; elle peut en revanche enregistrer des actions (15-06).

## 2. Objectif

Rendre le plugin propriétaire de la publication de ses descriptifs : `ctx.ui.publish_view(view_id, descriptor)` à l'Initialize ou au Start, révision allouée atomiquement par le Core, payloads d'invocation bornés et purgés, reprise automatique après redémarrage tant que le plugin est actif, et documentation explicite de la sémantique.

## 3. Prérequis à vérifier

- 15-02 VALIDATED : `ctx.ui` étendu, `WebView` éventuel.
- 15-06 VALIDATED : registre d'actions et stockage des résultats d'invocation.
- 03-05 VALIDATED : IPC subprocess.
- `prompts/reports/15-01-plugin-web-ui-spec.md` VALIDATED : contrat exact de `publish_view` et de la reprise.
- `next_step.md` §3.2 et §4 (lecture seule).
- Dépôt propre (hors `next_step.md`).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/reports/15-01-plugin-web-ui-spec.md` § publication et payloads.
- `next_step.md` §3.2, §4 (lecture seule).
- `documentation/architecture/07-plugin-sdk.md` §3.10.
- `documentation/ui/15-plugin-ui-integration.md` §5.
- `prompts/reports/view-descriptor-spec.md` §2, §5 (source de vérité du format).
- Code : `core/src/orbit/core/ui/descriptors.py`, `core/src/orbit/core/api/plugin_ui_routes.py`, `core/src/orbit/core/sdkhost/providers.py`, `sdk/src/orbit/sdk/ui.py`, `sdk/src/orbit/sdk/_host.py`, `sdk/src/orbit/sdk/host/providers.py`, `ui/src/services/view-descriptors.ts`.

## 5. Tâches à réaliser

### 5.1 Révisions Core

1. Dans `ViewDescriptorRegistry`, ajouter `publish_from_plugin(plugin_id, view_id, descriptor)` :
   - vérifie que la vue est enregistrée au `UiBridge` et appartient au plugin ;
   - valide le descriptif (schéma + contrôles sémantiques existants) ;
   - ignore/refuse toute `revision` fournie par le plugin : le Core alloue `previous["revision"] + 1` (ou 1) **sous verrou**, atomiquement, sans conflit possible entre deux publications concurrentes ;
   - remplit `view_id` complet (`<plugin-id>.<view-id>`) et l'événement `ui.view.changed` existant ;
   - borne la taille du descriptif sérialisé (ex. 1 Mio) et le nombre de payloads (déjà ≤ 16 par schéma).
2. Vérifier et corriger si nécessaire : un `GET` du descriptif ne modifie **jamais** la révision ni le contenu (test de régression explicite). Si ce comportement était déjà correct, le documenter dans le rapport au lieu de le « corriger ».
3. Conserver le `PUT` opérateur (débogage/administration), avec sa sémantique de révision explicite, et documenter la coexistence.

### 5.2 SDK

4. `UiAccess.publish_view(view_id, descriptor)` :
   - `view_id` local (`main`), qualifié par le provider ;
   - `descriptor` sans `revision` (champ Core) : si le plugin en fournit une, `ValidationFailed` explicite ;
   - `format` requis (`orbit.view/1` supporté, `orbit.view/2` après 15-08) ;
   - disponible pendant toute la durée de vie Active (pas seulement Initialize), `require_alive` vérifié ; refusée pour une vue `renderer: web` ;
   - retourne la révision publiée et l'identifiant complet.
5. `UiProvider.publish_view(plugin_id, view_id, descriptor) -> dict` (défaut fermé).
6. Mode subprocess : relayer par IPC (`ui/publishView`), avec limite de taille, validation Core identique, erreurs canoniques. In-process : appel direct au registre.
7. Documenter dans la docstring : publier à `on_start` (ou Initialize) pour que la vue survive à un redémarrage du Core ; la vue est invalidée au Stop (LC-006), pas persistée sur disque.

### 5.3 Payloads et reprise

8. Cycle de vie des résultats d'invocation (15-06) : borne mémoire (nombre et octets), TTL (ex. 5 min) ou purge à la publication suivante de la vue, nettoyage au Stop. Documenter la règle retenue et son implication : un payload de résultat n'est pas une donnée durable.
9. Reprise après redémarrage : scénario d'intégration réel — Core redémarré avec un plugin activé → le plugin republie à son démarrage → la vue est servie sans intervention d'opérateur. Vérifier aussi qu'un plugin désactivé ne sert rien.
10. Ne pas persister le descriptif en base : l'état de vue est du runtime (source de vérité = GET servi par le plugin actif). Justifier ce choix dans le rapport (fraîcheur, pas de données périmées, pas de migration).

### 5.4 UI

11. S'assurer que le Host consomme la nouvelle révision sans double rendu ni perte d'état (événement `ui.view.changed` → GET de réconciliation), et que le rafraîchissement après action (15-06) fonctionne avec les révisions allouées par le Core.

## 6. Contraintes techniques

- Le plugin ne peut publier que pour ses propres vues ; identité vérifiée par le Core (PERM-004), jamais fournie par le plugin.
- Révision strictement croissante garantie par le Core, sans conflit ni race.
- Un `GET` reste idempotent et sans effet de bord.
- Aucune persistance disque du descriptif (sauf décision contraire justifiée et validée).
- Limites de taille et de mémoire bornées.
- `documentation/` intouchable (DEC-J05).
- Code typé, testé, sans sur-ingénierie.

## 7. Fichiers et composants concernés

- Core : `core/src/orbit/core/ui/descriptors.py`, `api/plugin_ui_routes.py` (si une route de lecture des résultats est ajoutée), `sdkhost/providers.py`, IPC éventuel.
- SDK : `sdk/src/orbit/sdk/ui.py`, `_host.py`, `host/providers.py`, `version.py`.
- UI : `ui/src/services/view-descriptors.ts`, `ui/src/components/plugin-view/PluginViewHost.vue` (réconciliation), tests.
- Tests : `tests/unit/test_view_descriptors.py`, `tests/unit/test_plugin_ui_routes.py`, `tests/unit/sdk/test_ui.py`, `tests/integration/test_view_publication.py`, `ui/tests/plugin-view-lifecycle.spec.ts`.

## 8. Tests attendus

Tests réels, exécutés :
- **Révisions** : deux publications concurrentes → révisions 1 et 2 sans conflit ; `GET` répété → révision inchangée ; publication avec `revision` fournie → refus SDK ; dépassement de taille → refus.
- **SDK** : publication en Initialize et en Active ; avant Start → erreur ; après Stop → erreur de vivacité ; vue non enregistrée → refus ; vue d'un autre plugin → refus (impossible par construction, testé).
- **Subprocess** : publication par IPC, descriptif servi, taille excessive refusée.
- **Payloads** : borne atteinte → purge selon la règle ; TTL ; purge au Stop.
- **Reprise (intégration réelle)** : redémarrage du Core, plugin actif → vue resservie ; plugin désactivé → 404.
- **UI** : réconciliation sur événement, pas de double rendu, rafraîchissement après action.
- `scripts/run-tests.sh lint` vert ; suite complète à la fin.

## 9. Critères d'acceptation

1. Un plugin publie sa vue via le SDK, sans jeton loopback, en in-process et en subprocess.
2. La révision est allouée par le Core et strictement croissante sous concurrence.
3. Le `GET` ne modifie pas la révision.
4. Les payloads et descriptifs sont bornés en taille et purgés au Stop.
5. Après redémarrage du Core avec le plugin actif, la vue est resservie sans opérateur ; avec le plugin désactivé, elle ne l'est pas.
6. `documentation/` est intacte ; aucun commit.
7. Tous les tests passent (résultats exacts dans le rapport).

## 10. Validation humaine

L'agent produit `prompts/reports/15-07-view-publication-report.md` (statut proposé, résumé, fichiers, décisions, tests exacts, AC PASS/FAIL/PARTIAL avec preuve, risques). L'orchestrateur rejoue les tests de concurrence et le scénario de reprise avant validation. L'agent s'arrête : aucun prompt ultérieur sans validation.

## 11. Ne pas modifier

- `documentation/` (divergences → section H).
- `next_step.md`.
- `prompts/README.md`, prompts validés, `prompts/reports/decisions-journal.md`.
- Le format du descriptif (15-08 s'en charge) et la sémantique du `PUT` opérateur.
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables : `publish_view` SDK, `publish_from_plugin` Core, support subprocess, gestion des payloads, reprise, tests, rapport.

Pièges :
- Deux publications simultanées ne doivent pas produire la même révision ni un conflit visible pour le plugin.
- Ne pas confondre le `view_id` local du plugin (`main`) et l'identifiant complet (`garmin.main`).
- Un plugin peut publier un descriptif énorme : borner avant sérialisation/disque.
- Ne pas laisser les résultats d'invocation croître indéfiniment.
- Ne pas relâcher le verrou pendant la lecture-modification-écriture de la révision.
