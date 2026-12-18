# PROMPT 02-04 — LifecycleManager : machine à états des plugins

| | |
|---|---|
| **Identifiant** | 02-04 |
| **Phase** | 02 — Plugin System |
| **Ordre** | 13 / 51 |
| **Prérequis** | 00-03 VALIDATED · 01-03 VALIDATED · 02-03 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). Le **LifecycleManager** est la machine à états des plugins : **seul lui exécute les transitions** (LC-002, CORE-002), une seule transition à la fois par plugin (LC-001), chaque transition a un timeout et tout échec laisse le plugin dans un état stable documenté, jamais transitoire (LC-003). Point de conception clé du Stop : **les capacités sont retirées des registres avant l'appel à `on_stop`** (LC-006) — il faut donc dès maintenant un mécanisme générique d'enregistrement/annulation des inscriptions d'un plugin, que les registres de vues, outils, routes et capacités des phases suivantes réutiliseront. **Toute compensation est faite par le Core, jamais par le plugin** (arch. 06 §6). Les changements d'état sont publiés sur l'EventBus (`plugin.<id>.state.changed`) et persistés dans le PluginRegistry (LC-004).

## 2. Objectif

Implémenter le LifecycleManager : états et transitions du diagramme de arch. 06 §2, séquence Activate (Load → Initialize → Start) et Stop avec compensation, timeouts configurables, publication/persistance des états, et le mécanisme générique d'inscriptions réversibles.

## 3. Prérequis à vérifier

- Les prompts **00-03**, **01-03**, **02-02** et **02-03** sont VALIDATED : EventBus (publication `plugin.<id>.state.changed`), PluginRegistry (persistance des états) et PluginLoader (load/unload) opérationnels.
- `prompts/reports/decisions-journal.md` disponible : vérifier le statut de **OQ-08** (politique de hot-reload — recommandation (a) : reload = stop gracieux → unload → reload complet ; le rechargement de modules en place n'est jamais implémenté).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/06-plugin-lifecycle.md` — **intégralement** : §1 (états persistants/transitoires/d'échec, distinctions disable/stop), §2 (machine à états et règles LC-001..004), §3.1 (les dix étapes du cycle de vie), §3.3 (séquence Activate), §3.4 (séquence Stop avec compensation), §4 (timeouts de référence), §5 (désactivation vs arrêt vs déchargement vs désinstallation), §6 (cas d'échec pendant les transitions — compensation par le Core), §7 (automatismes), §9 (règles LC-*).
- `documentation/architecture/03-core-components.md` — §1 (contrat `ILifecycle`, CORE-002), §5 (événements `plugin.<id>.state.changed`).
- `documentation/architecture/05-plugin-manifest.md` — §3 (MANIFEST-001 : rapprochement déclarations/inscriptions en fin d'Initialize).
- `prompts/reports/development-conventions.md` — conventions de tests.

## 5. Tâches à réaliser

1. **Machine à états** : implémenter les états et transitions du diagramme de arch. 06 §2 (`Absent`, `Installed`, `InstalledInvalid`, `Disabled`, `Active`, `UninstalledData` ; transitoires `Loading`, `Starting`, `Stopping`, `Pausing`, `Resuming`, `Unloading` ; échec `Failed` stable avec cause). Toute transition non répertoriée est refusée.
2. **Unicité de transition (LC-001)** : une seule transition à la fois par plugin ; demande concurrente → rejet explicite (`TransitionInProgress`) ou mise en file selon la politique retenue (documenter le choix et le justifier dans le compte rendu).
3. **Monopole des mutations (LC-002, CORE-002)** : seul le LifecycleManager exécute les transitions et mute l'état ; le PluginRegistry est alimenté par lui (mise à jour de l'API « réservée LifecycleManager » de 02-02).
4. **Timeouts (arch. 06 §4)** : défauts de référence (Initialize 30 s, Start 60 s, Pause/Resume 15 s, Stop gracieux 20 s, Stop forcé +10 s puis abandon) ; configurables **par plugin** (via la configuration, mécanisme de 01-04) ; à l'expiration, la transition échoue et le plugin passe `Failed` sauf compensation réussie (LC-005).
5. **Mécanisme générique d'inscriptions réversibles** : registre par activation d'un plugin — chaque inscription effectuée pendant Initialize (route, outil, vue, capacité, souscription) est enregistrée avec son **annulateur** ; API générique `register(registration, undo)` côté LifecycleManager, destinée aux registres des phases suivantes (vues 03-02, outils 06-01, routes 07-01, capacités 05-01). Le rapprochement déclarations/inscriptions de fin d'Initialize s'appuie dessus (MANIFEST-001 : un écart bloquant est détecté).
6. **Séquence Activate (arch. 06 §3.3)** : Load (via 02-03) → création du contexte minimal (l'identité du plugin ; les proxys SDK complets viennent en phase 03) → `on_initialize(ctx)` avec timeout et rapprochement MANIFEST-001 → `on_start(ctx)` avec timeout → marquer `Active` et publier `plugin.started`. Échec à n'importe quel point → compensation Core (inscriptions annulées, code déchargé) → `Failed` avec cause, jamais d'état « actif à moitié » (arch. 06 §6).
7. **Séquence Stop avec compensation (arch. 06 §3.4)** : publication `plugin.stopping` → **retrait des capacités des registres AVANT `on_stop`** (LC-006 — via le mécanisme du point 5) → `on_stop(ctx)` avec timeout → timeout = arrêt forcé (tâches annulées, threads signalés, incident journalisé) → invalidation du contexte (Destroy : toute opération SDK ultérieure échoue `PluginUnloaded`) → publication `plugin.stopped {graceful: bool}` → Unload (02-03).
8. **Compensation par le Core uniquement** (arch. 06 §6) : en cas d'échec, le plugin en erreur n'est jamais sollicité pour nettoyer ; la table des cas d'échec de arch. 06 §6 est implémentée (états résultants et politiques de récupération).
9. **Distinction stop / deactivate (LC-007)** : `stop` ramène vers `Installed` (chargeable) ; `deactivate` = Stop + Unload + état durable `Disabled` persisté (survit au redémarrage, pas de redémarrage automatique) ; `activate` depuis `Disabled` et depuis `Installed` ; transitions Pause/Resume implémentées (états `Pausing`/`Paused`/`Resuming`).
10. **Publication et persistance (LC-004)** : chaque changement d'état → événement `plugin.<id>.state.changed` sur l'EventBus (payload : ancien état, nouvel état, cause éventuelle) + persistance via le PluginRegistry.
11. **`Failed` stable** : cause conservée ; transitions de sortie documentées (`Failed` → `Installed` après reset, `Failed` → `Disabled` en disable forcé, arch. 06 §2).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est signalée, jamais appliquée.
- **Modifications imprévues** : toute modification d'un composant des phases 01–02 (ex. extension de l'API du registre de 02-02, extension du loader de 02-03) suit la procédure : expliquer, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- **Git** : état vérifié avant modification ; **aucun commit ni push automatique**.
- LC-001 à LC-007, CORE-002, LC-006 (retrait des capacités avant `on_stop`), LC-009 (les changements de dossier pendant une transition sont différés — mécanisme du watcher en 02-05 ; le LifecycleManager expose l'information « transition en cours » nécessaire).
- Le LifecycleManager ne connaît pas le contenu métier des plugins (arch. 03 §1) : il orchestre des callbacks génériques.
- Ne pas implémenter : les registres de capacités/outils/routes/vues (phases 05–07), le HealthMonitor et les redémarrages automatiques (phase 10), le watcher (02-05), le PluginManager (02-06), le mode subprocess (03-05).

## 7. Fichiers et composants concernés

```text
core/…/plugins/lifecycle/
├── manager.py       (ILifecycle : request_transition, orchestration des étapes)
├── machine.py       (états, transitions autorisées, LC-001)
├── timeouts.py      (défauts arch. 06 §4, configuration par plugin)
└── registrations.py (mécanisme générique d'inscriptions réversibles)
tests/unit/…         (machine à états, timeouts, compensation)
tests/integration/…  (cycles complets avec plugins factices, EventBus, registry)
```

## 8. Tests attendus

Tests unitaires et d'intégration (plugins factices avec hooks instrumentés) :

- **Cycle complet** : `Installed` → activate → `Active` (hooks appelés dans l'ordre Load → Initialize → Start) ; stop → `Stopping` → `Installed` ; deactivate → `Disabled` persistant ; activate depuis `Disabled`.
- **Timeout Initialize** : hook qui dépasse le timeout → `Failed` avec cause, **inscriptions partielles annulées** (aucun état à moitié exposé).
- **Exception `on_start` avec compensation** : inscriptions d'Initialize annulées, instance déchargée, `Failed` avec cause ; le plugin n'est jamais actif partiellement.
- **LC-006** : pendant un stop, le retrait des inscriptions est vérifié **avant** l'appel de `on_stop` (hook factice qui constate que ses inscriptions ne sont plus visibles).
- **Transitions concurrentes** : deux `activate` simultanés → le second rejeté `TransitionInProgress` (ou mis en file selon la politique, comportement testé).
- **État persisté et publié (LC-004)** : chaque changement d'état visible dans le PluginRegistry et sur l'EventBus (payload vérifié) ; après redémarrage du Core, un plugin `Disabled` reste `Disabled` (LC-007).
- **Timeout stop** : `on_stop` interminable → arrêt forcé au délai, incident journalisé, `plugin.stopped {graceful: false}`.
- **Cas d'échec** : activation d'un plugin `InstalledInvalid` → refus avec cause ; transition inconnue → refus ; `Failed` → reset vers `Installed` après correction.

## 9. Critères d'acceptation

1. Toutes les transitions du diagramme de arch. 06 §2 sont implémentées et les transitions hors diagramme sont refusées.
2. Une seule transition à la fois par plugin (LC-001, testé) ; seul le LifecycleManager mute l'état (LC-002/CORE-002).
3. Les timeouts de référence de arch. 06 §4 s'appliquent et sont configurables par plugin.
4. La séquence Activate et la séquence Stop avec compensation suivent arch. 06 §3.3/§3.4, y compris le retrait des capacités avant `on_stop` (LC-006, testé).
5. Toute compensation est effectuée par le Core, jamais par le plugin en échec (arch. 06 §6).
6. Chaque changement d'état est publié sur l'EventBus (`plugin.<id>.state.changed`) et persisté (LC-004, testé).
7. La distinction stop/deactivate est opérationnelle et persistée (LC-007, testé).
8. Le mécanisme générique d'inscriptions réversibles est en place, documenté et prêt pour les registres des phases suivantes.
9. Commande unique verte ; aucune documentation modifiée ; aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés, composants concernés, tests exécutés et résultats (y compris timeout Initialize, exception on_start avec compensation, transitions concurrentes, persistance), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. politique retenue pour les demandes concurrentes : rejet vs mise en file).

- **VALIDATED** : machine à états conforme à arch. 06, tests verts y compris cas d'échec.
- **PARTIAL** : travail partiel, restes listés.
- **BLOCKED** : prérequis manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les composants 01-* et 02-01..02-03 hors points de branchement nécessaires (procédure « modifications imprévues » sinon).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le mécanisme d'inscriptions réversibles est l'infrastructure centrale des phases suivantes : son API doit être générique (inscription + annulateur), pas spécialisée par type de capacité — sinon ARCH-005 sera violé dès la première extension.
- Ne jamais appeler un hook du plugin pendant une compensation : le plugin en échec ne nettoie pas (arch. 06 §6) ; les annulateurs sont du code Core.
- Un timeout d'Initialize suivi d'un succès tardif du hook (course) doit rester inoffensif : les inscriptions tardives d'un contexte invalidé échouent proprement.
- L'état `Degraded` (actif avec capacités en échec) est représenté dans le modèle mais son alimentation vient du HealthMonitor (phase 10) : ne pas l'implémenter.
- Attention aux transitions déclenchées pendant l'arrêt du Core (Orbit qui s'arrête pendant un activate) : les transitions en cours sont terminées ou compensées avant l'arrêt du registre — à couvrir par un test.
