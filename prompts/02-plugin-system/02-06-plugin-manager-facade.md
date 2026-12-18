# PROMPT 02-06 — PluginManager (facade d'administration) et tests d'intégration

| | |
|---|---|
| **Identifiant** | 02-06 |
| **Phase** | 02 — Plugin System |
| **Ordre** | 15 / 51 |
| **Prérequis** | 00-03 VALIDATED · 02-05 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) dont le **PluginManager** est la facade d'administration : unique point d'entrée de contrôle pour l'UI et la CLI (arch. 03 §1, §8) — il délègue les transitions au LifecycleManager (LC-002) et ne décide jamais lui-même. Les plugins n'y accèdent jamais (ils passent par le SDK, ARCH-002). Ce prompt clôt la phase 02 : le système de plugins complet doit passer les scénarios d'intégration de bout en bout, et la phase 03 (Plugin SDK) ne commence que si cette étape est VALIDATED.

## 2. Objectif

Implémenter `IPluginManager` (liste, état, activation, désactivation, désinstallation, diagnostics), une CLI minimale de validation (`orbit plugins list/activate/deactivate`), et la **suite de tests d'intégration complète** du système de plugins : installation → activation → arrêt → désactivation → réinstallation → désinstallation → purge, scénarios d'erreur de arch. 08 §8, redémarrage d'Orbit avec conservation des états.

## 3. Prérequis à vérifier

- Les prompts **00-03**, **01-01** à **01-06** et **02-01** à **02-05** sont VALIDATED : fondations (bootstrap, bus, configuration, logs, stockage) et système de plugins (manifeste, registre, loader, lifecycle, installation) opérationnels.
- Aucune décision du journal ne conditionne directement ce prompt (OQ-02/UI hors périmètre : la CLI est volontairement minimale).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/03-core-components.md` — §1 (contrat `IPluginManager` en pseudo-code : `list_plugins`, `get_state`, `activate`, `deactivate`, `uninstall`, `diagnostics` ; responsabilité : facade, ne décide pas des transitions), §8 (PluginManager = seul point d'entrée d'administration).
- `documentation/architecture/06-plugin-lifecycle.md` — §3.3 (séquence Activate — le PluginManager délègue au LifecycleManager), §5 (désactivation vs arrêt vs déchargement vs désinstallation, `uninstall(purge_data)`).
- `documentation/architecture/08-plugin-installation.md` — §6 (désinstallation : séquence complète, données conservées, message explicite), §8 (**scénarios d'erreur** — base des tests d'intégration).
- `documentation/architecture/02-global-architecture.md` — §6 (principes d'organisation : facade, dépendances unidirectionnelles).
- `prompts/reports/development-conventions.md` — conventions de tests, commande unique.

## 5. Tâches à réaliser

1. **Contrat `IPluginManager`** : implémentation de la facade conformément au pseudo-code de arch. 03 §1 — `list_plugins() -> list[PluginSummary]`, `get_state(plugin_id) -> PluginState`, `activate(plugin_id) -> Result` (async, avec timeout), `deactivate(plugin_id) -> Result`, `uninstall(plugin_id, *, purge_data: bool) -> Result`, `diagnostics(plugin_id) -> PluginDiagnostics`. Toute opération délègue : activation/désactivation/désinstallation au LifecycleManager (02-04), lecture au PluginRegistry (02-02) — aucune logique de transition dans la facade.
2. **Sémantique `uninstall(purge_data)`** : `purge_data=false` (défaut) → stop + unload + retrait du registre + **données conservées** (état `UninstalledData`, message explicite pour l'utilisateur, LC-008) ; `purge_data=true` → purge additionnelle via le StorageManager (01-06) après confirmation explicite portée par l'API (la double confirmation UX arrive avec l'UI, phase 04).
3. **Diagnostics (`PluginDiagnostics`)** : état courant, cause de dernière erreur (`InstalledInvalid`/`Failed`), dernière transition (horodatage, résultat), inscriptions actives du plugin (via le mécanisme d'inscriptions réversibles de 02-04), derniers événements le concernant (registre borné de l'EventBus, 01-03), avertissements de chargement (effets de bord à l'import, 02-03), marqueur de déchargement partiel éventuel (02-03).
4. **CLI minimale** : sous-commandes `orbit plugins list`, `orbit plugins activate <id>`, `orbit plugins deactivate <id>` (et `orbit plugins diagnostics <id>` si utile) — sortie texte lisible, codes de retour explicites ; la CLI est un **moyen de validation sans UI**, pas la surface d'administration définitive (l'UI arrive en phase 04) ; elle s'appuie sur le `orbit` CLI de 01-02.
5. **Tests d'intégration — cycle complet** (plugins factices dans un répertoire `plugins/` temporaire, `<orbit-home>` temporaire) :
   - install → activate → stop → disable → reinstall → uninstall → purge, chaque étape vérifiée (états registre, événements EventBus, contenu `data/plugins/<id>/`) ;
   - scénarios d'erreur de arch. 08 §8 (manifeste corrompu, id en conflit, dépendance en conflit, suppression pendant transition, remplacement incompatible) rejoués de bout en bout via la facade ;
   - **redémarrage d'Orbit** avec conservation des états : plugins `Disabled` restent `Disabled`, `Active` réactivés selon la politique, `UninstalledData` conservé, données intactes.
6. **Bornes d'architecture vérifiées** : la facade n'est accessible à aucun plugin (ARCH-002 — la future surface SDK ne l'exposera pas) ; aucun import direct entre plugins (ARCH-003) ; la découvrabilité des capacités reste vide à ce stade (registres de capacités : phase 05).
7. **Documentation d'interface** : contrats publics (`IPluginManager`, `PluginDiagnostics`, types de résultat) documentés — condition de la définition de « terminé » de `development-conventions.md`.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est signalée, jamais appliquée.
- **Modifications imprévues** : toute modification d'un composant des phases 01–02 (ex. ajustement d'une API de 02-04 révélée par les tests d'intégration) suit la procédure : expliquer pourquoi, identifier les conséquences, proposer la correction, et demander une validation humaine si une décision VALIDATED est remise en cause.
- **Git** : état vérifié avant modification ; **aucun commit ni push automatique**.
- LC-002 (la facade délègue, ne mute pas), LC-008/DATA-001 (données conservées, purge séparée et confirmée), ARCH-002/003, CORE-003, DEC-V10 (installation ≠ activation).
- La CLI ne contourne jamais la facade : elle est son premier client.
- Ne pas implémenter : endpoints HTTP d'administration (`/api/core/plugins/*`, phase 04 prompt 04-04), WebSocket d'événements (04-04), UI, registres de capacités/outils (05+), SDK (03-01).

## 7. Fichiers et composants concernés

```text
core/…/plugins/manager/
├── manager.py       (IPluginManager : facade d'administration)
├── results.py       (Result, PluginDiagnostics)
core/…/cli.py        (extension : sous-commandes orbit plugins)
tests/integration/…  (suite d'intégration complète du système de plugins)
tests/e2e/…          (scénario CLI : list/activate/deactivate sur Core démarré)
```

## 8. Tests attendus

- **Tests d'intégration** (cœur de ce prompt) :
  - **Cycle de vie complet** : install → activate (`Active`, hooks appelés) → stop (`Installed`, code déchargé) → activate de nouveau → deactivate (`Disabled`) → redémarrage Orbit (état conservé) → activate → suppression du dossier (`UninstalledData`, données conservées) → réinstallation du même id (repart de zéro côté registre, données ré-associées selon arch. 15 §5) → uninstall → purge explicite (`data/plugins/<id>/` supprimé).
  - **Scénarios d'erreur de arch. 08 §8** : chacun rejoué via la facade, avec vérification de l'état final et de la cause affichée dans les diagnostics.
  - **Transitions concurrentes via la facade** : double `activate` → comportement LC-001 observable et cohérent.
  - **Échec de plugin** : plugin qui échoue à `on_start` → `Failed` avec cause, inscriptions compensées, diagnostics complets.
- **Tests E2E CLI** : `orbit plugins list` reflète le registre ; `activate`/`deactivate` sur un plugin factice modifient l'état persistant ; codes de retour non nuls en cas d'erreur.
- **Cas d'échec à couvrir** : `uninstall(purge_data=true)` sans confirmation → refus ; `activate` d'un plugin inexistant → erreur explicite ; `deactivate` d'un plugin déjà désactivé → idempotence ou erreur documentée.

## 9. Critères d'acceptation

1. `IPluginManager` expose exactement la surface d'administration de arch. 03 §1 et délègue toutes les transitions au LifecycleManager.
2. La CLI `orbit plugins list/activate/deactivate` fonctionne contre un Core démarré et reflète les états persistants.
3. Les diagnostics retournent état, cause de dernière erreur, inscriptions actives et avertissements de chargement.
4. Le cycle complet install → activate → stop → disable → reinstall → uninstall → purge passe dans les tests d'intégration.
5. Tous les scénarios d'erreur de arch. 08 §8 passent avec états finaux et causes corrects.
6. Un redémarrage d'Orbit conserve les états persistants (`Disabled`, `UninstalledData`, données).
7. Les contrats publics sont documentés et la commande unique de vérification passe.
8. Aucune documentation modifiée ; aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés, composants concernés (facade, CLI, suite d'intégration), tests exécutés et résultats (cycle complet, scénarios d'erreur, redémarrage), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine.

- **VALIDATED** : facade opérationnelle, suite d'intégration complète verte — **c'est la condition de sortie de la phase 02 ; la phase 03 ne commence que si cette étape est VALIDATED**.
- **PARTIAL** : travail partiel, restes listés — la phase 03 reste bloquée.
- **BLOCKED** : prérequis manquant ou scénario d'intégration impossible.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les composants 01-* et 02-01..02-05 hors points de branchement nécessaires (procédure « modifications imprévues » sinon).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- La facade ne doit jamais devenir un second LifecycleManager : toute logique de transition découverte dans les tests d'intégration doit remonter dans 02-04 (procédure « modifications imprévues »), pas s'accumuler dans la facade.
- Le redémarrage avec conservation des états est le scénario le plus révélateur : états transitoires résiduels (02-02), `Disabled` durable (LC-007) et données conservées (LC-008) doivent être vérifiés ensemble.
- La réinstallation du même id repart de zéro côté registre mais peut ré-associer les anciennes données après confirmation (arch. 15 §5) : à ce stade, modéliser la ré-association au niveau registre ; l'écran utilisateur arrive en phase 04.
- La CLI est temporaire : ne pas y investir de sur-ingénierie (pas de format de sortie configurable, pas d'options avancées) — l'UI et l'API d'administration (04-04) la remplaceront comme surfaces principales.
- Un plugin factice resté actif à la fin d'un test peut masquer des fuites (threads, files) : chaque test d'intégration vérifie l'absence de résidus après arrêt.
