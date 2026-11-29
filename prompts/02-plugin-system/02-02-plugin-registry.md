# PROMPT 02-02 — PluginRegistry : inventaire persistant

| | |
|---|---|
| **Identifiant** | 02-02 |
| **Phase** | 02 — Plugin System |
| **Ordre** | 11 / 51 |
| **Prérequis** | 00-03 VALIDATED · 01-06 VALIDATED · 02-01 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). Le **PluginRegistry** répond à la question « qui existe ? » : il est l'inventaire persistant des plugins installés et de leur état (arch. 11 §1). C'est un **registre** : il ne dépend que du stockage interne du Core (CORE-003) et ne charge jamais de code. La source de vérité de la présence d'un plugin est le système de fichiers (`plugins/`, DEC-V08), celle des **états et autorisations** est la base interne `data/core/orbit.db` (DEC-P09). Les états suivent le modèle de arch. 06 §1 : six états persistants (Absent, Installed, InstalledInvalid, Disabled, Active, UninstalledData) et des états transitoires d'échec (Loading, Starting, Stopping, Pausing, Resuming, Unloading, Failed, Degraded).

## 2. Objectif

Implémenter `IPluginRegistry` : persistance dans `orbit.db` via la couche de 01-06, enregistrement des plugins `Installed`/`InstalledInvalid` avec cause, gestion des états persistants et transitoires, exposition de `PluginSummary`, unicité d'identifiant (MANIFEST-002).

## 3. Prérequis à vérifier

- Les prompts **00-03**, **01-06** et **02-01** sont VALIDATED : couche document/KV et base interne opérationnelles ; `PluginManifest`, `ManifestValidation` et les causes de validation existent.
- Aucune décision du journal ne conditionne directement ce prompt (DEC-P09 déjà validée et utilisée en 01-06).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/03-core-components.md` — §1 (contrat/responsabilité du PluginRegistry : inventaire persistant, ne charge pas de code), §2 (collaboration : le Loader lui transmet les validations, le LifecycleManager les changements d'état), §9 (CORE-003).
- `documentation/architecture/06-plugin-lifecycle.md` — §1 (états persistants §1.1, états transitoires et d'échec §1.2, distinctions disable/stop/unload/uninstall §1.3).
- `documentation/architecture/11-capability-system.md` — §1 (positionnement des trois registres ; PluginRegistry = « qui existe ? », persistance SQLite DEC-P09 ; découplage avec les registres de capacités et d'autorisations).
- `documentation/architecture/08-plugin-installation.md` — §3 (enregistrement `Installed`/`InstalledInvalid` dans le pipeline), §6 (retrait du registre à la désinstallation, `UninstalledData`).
- `prompts/reports/development-conventions.md` — conventions de tests.

## 5. Tâches à réaliser

1. **Schéma de persistance** : table(s) du registre dans `orbit.db` **via une migration versionnée** du mécanisme de 01-06 (pas de création de table hors migration) : identité (`id`, version, nom, mode d'exécution, empreinte du dossier), état courant, cause de dernière erreur (pour `InstalledInvalid`/`Failed`), horodatages (installation, dernier changement d'état), chemin du dossier.
2. **Enregistrement des plugins** : API pour enregistrer un plugin validé (`Installed`, avec manifeste résumé) et un plugin invalide (`InstalledInvalid`, avec la cause structurée de `ManifestValidation` de 02-01) ; mise à jour à la re-validation (dossier corrigé : `InstalledInvalid` → `Installed`).
3. **Modèle d'états** : énumération complète des états de arch. 06 §1 avec distinction **états persistants** (durable, survit au redémarrage) / **états transitoires** (toujours bornés par une transition ; à la reprise après crash, tout état transitoire résiduel est résolu en état stable documenté — ex. `Loading` → `Installed` ou `Failed`, cause conservée) et **états d'échec** (`Failed` : stable, cause conservée jusqu'à action).
4. **`PluginSummary`** : vue synthétique pour l'administration (id, nom, version, état, cause éventuelle, mode d'exécution, dates) — c'est le type retourné par le futur `IPluginManager.list_plugins` (02-06).
5. **Unicité d'identifiant (MANIFEST-002)** : refus d'enregistrer un second plugin avec un `id` déjà présent (cause « identifiant en conflit ») ; cohérence avec le contrôle de 02-01 (le registre est la garantie persistante, le contrôle de 02-01 la garantie locale).
6. **Changements d'état** : API de mutation d'état **réservée au LifecycleManager** (CORE-002/LC-002 — l'API est documentée comme telle dès maintenant ; le LifecycleManager arrive en 02-04) ; chaque changement est horodaté et persisté (LC-004, moitié persistance — la publication sur l'EventBus est réalisée par 02-04).
7. **Requêtes** : liste complète (`PluginSummary`), lecture d'un plugin par id (état, cause, détails), existence d'un id ; suppression du registre à la désinstallation (dossier supprimé → retrait par 02-05, état `UninstalledData` documenté dans le modèle).
8. **Intégration** : le registre s'enregistre dans le registre de services de 01-02 ; il ne dépend que de la couche de stockage de 01-06 (CORE-003), jamais du Loader ni du LifecycleManager.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est signalée, jamais appliquée.
- **Modifications imprévues** : toute modification d'un composant des phases 01–02 (migration supplémentaire sur `orbit.db`, extension de `ManifestValidation` de 02-01) suit la procédure : expliquer, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- **Git** : état vérifié avant modification ; **aucun commit ni push automatique**.
- CORE-003 (le registre ne dépend que du stockage interne), CORE-002/LC-002 (seul le LifecycleManager mute l'état — l'API est bornée en conséquence), MANIFEST-002 (unicité d'id), LC-004 (états persistés — publication sur l'EventBus hors périmètre de ce prompt), DEC-P09.
- Le registre n'importe jamais de code de plugin et ne lit pas le contenu des dossiers (c'est le rôle du Loader, 02-03) : il ne fait que conserver ce que le pipeline lui transmet.
- Ne pas implémenter : la machine à transitions (02-04), les inscriptions de capacités (CapabilityRegistry, phase 05), les grants (AuthorizationRegistry, 05-01).

## 7. Fichiers et composants concernés

```text
core/…/plugins/registry/
├── registry.py      (IPluginRegistry : enregistrement, états, requêtes)
├── states.py        (énumération des états, modèle persistant/transitoire/échec)
└── summary.py       (PluginSummary)
core/…/storage/…     (migrations : ajout des tables du registre — via le mécanisme de 01-06)
tests/unit/…         (CRUD, états, unicité)
tests/integration/…  (persistance au redémarrage sur orbit.db réel)
```

## 8. Tests attendus

Tests unitaires (base temporaire) et d'intégration (démarrage/arrêt du Core) :

- **CRUD** : enregistrement `Installed` puis lecture via `PluginSummary` conforme ; enregistrement `InstalledInvalid` avec cause structurée relisible ; mise à jour `InstalledInvalid` → `Installed` (dossier corrigé) ; suppression du registre.
- **Persistance au redémarrage** : plugins enregistrés, états persistants (`Installed`, `Disabled`, `InstalledInvalid`) conservés après réouverture de la base / redémarrage du Core ; **états transitoires résiduels** (simulés en injectant `Loading`/`Stopping` dans la base) résolus en état stable au démarrage avec cause journalisée.
- **Unicité (MANIFEST-002)** : second enregistrement du même `id` → refus avec cause « identifiant en conflit », premier enregistrement intact.
- **Bornes d'API** : mutation d'état hors LifecycleManager refusée (la borne d'usage est vérifiée à l'API — ex. méthode marquée réservée / contrôle d'appelant documenté).
- **Cas d'échec** : base absente au démarrage → créée par migrations ; version de schéma antérieure → migration incrémentale via le mécanisme de 01-06.

## 9. Critères d'acceptation

1. Le registre persiste dans `data/core/orbit.db` exclusivement via la couche document/KV et les migrations versionnées de 01-06.
2. Les états persistants de arch. 06 §1.1 sont représentés, ainsi que les états transitoires et d'échec de §1.2, avec politique de résolution des transitoires résiduels au démarrage.
3. Un plugin invalide est enregistré `InstalledInvalid` avec la cause lisible de 02-01.
4. L'unicité d'`id` est garantie par le registre (MANIFEST-002, testé).
5. `PluginSummary` expose les informations d'administration nécessaires à 02-06.
6. Le registre ne dépend d'aucun composant hors stockage (CORE-003, vérifiable par import graph ou revue).
7. Commande unique verte ; aucune documentation modifiée ; aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés (dont la migration de schéma), composants concernés, tests exécutés et résultats (y compris persistance au redémarrage et unicité), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine.

- **VALIDATED** : registre conforme à arch. 06 §1 et 11 §1, tests verts.
- **PARTIAL** : travail partiel, restes listés.
- **BLOCKED** : prérequis manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les composants 02-01 et 01-06 hors extensions nécessaires via la procédure « modifications imprévues » (la migration de table passe toujours par le mécanisme de migrations de 01-06).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas fusionner PluginRegistry et CapabilityRegistry : ce registre répond uniquement à « qui existe ? » (arch. 11 §1) ; les capacités actives sont un autre registre (phase 05).
- La résolution des états transitoires résiduels au démarrage est indispensable : un crash pendant une transition ne doit jamais laisser Orbit démarrer avec un plugin « en cours de démarrage » fantôme.
- La mutation d'état est réservée au LifecycleManager (CORE-002) : poser la borne dès maintenant évite de déplacer la responsabilité plus tard.
- `UninstalledData` est un état persistant : le plugin n'a plus de dossier mais ses données existent — le registre doit pouvoir le représenter dès ce prompt (l'écriture de l'état vient de 02-05).
- Ne pas stocker le manifeste complet dans le registre : la version normalisée vit avec le dossier (jetable) ; le registre conserve l'identité, l'état et les résumés.
