# PROMPT 03-03 — Plugin de démonstration `hello-world` (validation du SDK)

| | |
|---|---|
| **Identifiant** | 03-03 |
| **Phase** | 03 — Plugin SDK |
| **Ordre** | 18 / 51 |
| **Prérequis** | 03-02 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) : toute fonctionnalité métier est un plugin, qui n'accède au Core qu'au travers du SDK (ARCH-002) et ne dépend jamais d'un autre plugin (ARCH-003, PLUGIN-CLS-003). Un plugin est un dossier autoportant dans `plugins/` (DEC-V08), décrit par un manifeste `orbit.plugin.yaml` (DEC-P03) et un point d'entrée `module` + `factory`, dont les callbacks de cycle de vie sont idempotents et bornés (PLUGIN-CLS-001/002/005). La phase 03 doit être validée par un plugin réel consommant le SDK : ce plugin sert aussi de **fixture aux tests d'intégration** et de sujet de la vertical slice (04-08).

## 2. Objectif

Écrire le plugin `hello-world` dans `examples/hello-world/` : manifeste minimal conforme à arch. 05 §5.1, classe `OrbitPlugin` implémentant les cinq callbacks, inscription d'une vue, lecture de configuration, écriture/relecture de stockage, publication d'un événement — utilisant EXCLUSIVEMENT le SDK (ARCH-002). Il doit être activable par le PluginManager de 02-06 et servir de fixture aux tests.

## 3. Prérequis à vérifier

- **03-02 VALIDATED** : socle SDK (03-01) + UiBridge/`ctx.ui.register_view` (03-02).
- Le PluginManager de 02-06 permet l'installation/activation/désactivation d'un plugin à partir d'un dossier.
- La variable `ORBIT_PLUGINS_DIR` (arch. 08 §4) est supportée par le watcher/installation.

Sinon : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/architecture/05-plugin-manifest.md` §5.1 (plugin minimal in-process : exemple `hello-world`), §3 (référence des champs), §6 (validation).
2. `documentation/architecture/04-plugin-architecture.md` §2 (structure du dossier), §3 (point d'entrée et les cinq callbacks, PLUGIN-CLS-*), §4 (ressources), §5/§6 (expose/consomme).
3. `documentation/architecture/07-plugin-sdk.md` §2 (PluginContext), §3 (services), §4 (cycle de vie côté plugin), §6 (règles d'usage).
4. `documentation/architecture/08-plugin-installation.md` §3 (pipeline d'installation), §4 (répertoire des plugins, `ORBIT_PLUGINS_DIR`).
5. `prompts/README.md` §6 (vertical slice : rôle attendu de hello-world aux étapes 2 à 6).
6. `documentation/design-system/plugins/component-api.md` §2 (capacité `navigation` : champs de `register`).
7. `documentation/architecture/15-configuration-and-storage.md` §2.2–2.3 (config du plugin) et §3 (API de stockage).

## 5. Tâches à réaliser

1. **Dossier du plugin** `examples/hello-world/` conforme à la structure de 04 §2 : `orbit.plugin.yaml`, `plugin.py`, `orbit_plugin/` (paquet interne avec la classe), `assets/` (au moins l'icône déclarée), `schemas/config.schema.json` (schéma de la config de démonstration). Pas de `.orbit/` créé à la main (STRUCT-002).
2. **Manifeste** `orbit.plugin.yaml` : base de l'exemple minimal de 05 §5.1 — `apiVersion: 1`, `id: hello-world`, `name`, `version: 0.1.0`, `description`, `orbit.min`, `sdk.min`, `entry: { module: plugin, factory: create_plugin }` — complété par :
   - bloc `ui` : une vue déclarée (`id: main`, label, icône Lucide déclarée, route `/plugins/hello-world/main`, `section` absente = `default`), conforme PLUGIN-NAV-001 et V-36 ;
   - bloc `config` : `schema` + `defaults` (au moins un champ lisible, ex. `greeting`);
   - aucune `capabilities[]`, aucune `permissions.recommended`, `runtime.mode` par défaut (in-process) — en deçà des phases concernées.
3. **Code du plugin** `plugin.py` : fabrique `create_plugin()` et classe `HelloWorldPlugin(OrbitPlugin)` implémentant les cinq callbacks de 07 §4 :
   - `on_initialize` : enregistrements uniquement (vue via `ctx.ui.register_view`) — pas de travail utile (04 §3) ;
   - `on_start` : lit la config (`ctx.config.get`), écrit puis relit une entrée de stockage (`ctx.storage.set`/`get`), publie un événement (`ctx.events.publish` dans l'espace autorisé du plugin), logge via `ctx.logger` ; utilise `ctx.lifecycle.create_task` pour une tâche de fond bénigne annulable ;
   - `on_pause`/`on_resume`/`on_stop` : suspension et arrêt propres, idempotents, tâche annulée (PLUGIN-CLS-002/004).
4. **Configuration de développement** : documenter et fournir le moyen de pointer `ORBIT_PLUGINS_DIR` sur `examples/` (ex. cible de dev/fixture dans la config locale ou variable d'environnement documentée dans le README des examples) — sans modifier `config/orbit.toml` par défaut du Core.
5. **Fixture de tests** : le plugin est consommé par les tests d'intégration comme exemple de bout en bout (activation via PluginManager, inscriptions visibles au registre, désactivation propre) ; prévoir les fixtures pytest correspondantes.
6. **Vérification ARCH-002** : le code du plugin n'importe que `orbit.sdk` (aucun `orbit.core.*`, aucun import croisé) — vérifié par le test de non-import de 03-01.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** et les autres fichiers de `prompts/`.
- Toute modification imprévue du Core ou du SDK de 03-01/03-02 (ex. un contrat manquant à l'usage) : expliquer, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques.
- Règles : STRUCT-001/002/003, PLUGIN-CLS-001..005, MANIFEST-001..005 (validation à l'installation), ARCH-002/003, SDK-001..003, INSTALL-001/002, LC-007 (désactivation ≠ arrêt), I18N-001 (chaînes du plugin en anglais, externalisées).
- Le plugin ne contient AUCUNE logique qu'un vrai plugin ne pourrait pas écrire : pas d'accès direct au filesystem au-delà de `ctx.resources`, pas de route API, pas d'outil (hors périmètre des phases concernées).
- Le plugin doit rester minimal : c'est un témoin de contrat, pas une démonstration riche.

## 7. Fichiers et composants concernés

- Créés : `examples/hello-world/orbit.plugin.yaml`, `examples/hello-world/plugin.py`, `examples/hello-world/orbit_plugin/…`, `examples/hello-world/schemas/config.schema.json`, `examples/hello-world/assets/…`, README court du dossier `examples/`.
- Créés : fixtures et tests d'intégration consommant le plugin (dans la suite de tests de 02-06).
- Modifiés : rien d'autre.

## 8. Tests attendus

- **Installation** : le dossier `examples/hello-world` placé dans le répertoire des plugins est découvert, validé (MANIFEST-*) et enregistré `Installed` ; échec attendu si le manifeste est volontairement corrompu (cause affichée).
- **Cycle de vie complet** : activate → `Loading` → `Starting` → `Active` ; inscriptions visibles (vue au registre UiBridge avec `view_id` confirmé) ; désactivation → `Disabled` puis redémarrage d'Orbit → le plugin reste `Disabled` (LC-007) ; uninstall → `Absent`, données conservées (LC-008).
- **Services SDK** : la config est lue depuis `data/plugins/hello-world/config.toml` avec les defaults fusionnés ; l'entrée de stockage écrite au Start est relue après désactivation/réactivation (persistance) ; l'événement publié est reçu par un abonné de test ; les logs portent `plugin_id=hello-world` injecté.
- **Échecs à couvrir** : vue non déclarée au manifeste (refus, MANIFEST-001) ; événement publié hors espace autorisé (rejet explicite) ; config invalide au schéma (plugin non démarré, cause affichée) ; export d'un symbole erroné dans `entry.factory` (échec de Load propre, état `Failed` stable, LC-003).
- **Frontière** : le test de non-import ARCH-002 s'applique au plugin.

## 9. Critères d'acceptation

1. `examples/hello-world/` respecte la structure de 04 §2 et le manifeste de 05 §5.1 complété, validé sans warning bloquant.
2. Le plugin s'active et se désactive via le PluginManager de 02-06 sans aucune retouche du Core.
3. Vue, config, stockage, événement et logs sont fonctionnels et vérifiés par tests ; les données survivent à la désactivation (LC-008).
4. Le plugin n'importe que `orbit.sdk` (ARCH-002) et sert de fixture aux tests d'intégration.
5. Le mécanisme `ORBIT_PLUGINS_DIR → examples/` est documenté et fonctionne.
6. Aucune documentation ni fichier hors liste modifié.

## 10. Validation humaine

Le compte retenu dans le compte rendu : statut proposé, résumé, fichiers créés, tests exécutés et résultats (y compris les scénarios d'échec déclenchés volontairement), critères validés avec preuve, risques, éventuelles retouches du Core/SDK nécessaires (justifiées).

- **VALIDATED** : plugin fonctionnel de bout en bout, tests verts, frontière SDK respectée.
- **PARTIAL** : fonctionnalités incomplètes listées (ex. `on_pause` simplifié) — avec justification.
- **BLOCKED** : prérequis manquant ou contrat SDK incompatible non résolu.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement) ; `prompts/` (hors rapports produits) ; les décisions VALIDATED.
- Le Core, le SDK et la suite de tests existants, hormis l'ajout des fixtures de tests listées en §5.5.
- Aucun autre exemple ou composant hors de la liste.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas écrire d'état dans le dossier du plugin : la règle d'or de 04 §4 (« le dossier du plugin est jetable, l'espace de données est durable ») doit être illustrée, pas violée.
- L'icône choisie doit exister dans le dictionnaire Lucide et être déclarée au manifeste (V-37) ; sinon l'installation produira un warning qui faussera la vertical slice.
- L'événement publié doit rester dans le périmètre d'autorisation temporaire de 03-01 (espace `event:hello-world.*`) : un événement hors espace rejeté ferait échouer le Start du plugin pour une mauvaise raison.
- Ne pas anticiper la phase 05 : les permissions recommandées au manifeste sont facultatives et non contraignantes (DEC-V11) — mieux vaut ne pas les déclarer ici.
- La vertical slice (04-08) exige que la désactivation persiste après redémarrage : tester explicitement ce point dès maintenant plutôt que de le découvrir en fin de phase 04.
