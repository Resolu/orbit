# PROMPT 01-04 — ConfigurationManager

| | |
|---|---|
| **Identifiant** | 01-04 |
| **Phase** | 01 — Fondations |
| **Ordre** | 7 / 51 |
| **Prérequis** | 00-03 VALIDATED · 01-02 VALIDATED · 01-03 VALIDATED · décisions de `prompts/reports/decisions-journal.md` disponibles (DEC-P06) |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). Sa configuration globale vit dans `<orbit-home>/config/orbit.toml` (TOML, DEC-P06) et celle de chaque plugin dans `data/plugins/<id>/config.toml`. Règles centrales : une configuration **invalide au démarrage empêche le démarrage** avec une erreur explicite (CFG-001) ; une configuration devenue invalide **à chaud laisse l'ancienne configuration active** avec notification d'erreur (CFG-002). Les secrets ne figurent jamais dans les fichiers de configuration (CFG-003, OQ-07 — hors périmètre ici). Le bus d'événements (01-03) sert à publier les changements de configuration.

## 2. Objectif

Implémenter le `ConfigurationManager` : chargement et validation de `config/orbit.toml` par un schéma interne pydantic versionné, fusion defaults < fichier < overrides, validation bloquante au démarrage, détection des changements à chaud avec revalidation et publication `core.config.changed` sur l'EventBus, API de souscription, et la base commune de la configuration par plugin (implémentée par plugin en phase 03).

## 3. Prérequis à vérifier

- Les prompts **00-03**, **01-02** et **01-03** sont VALIDATED : bootstrap, registre de services, résolution de `<orbit-home>` et EventBus opérationnels.
- `prompts/reports/decisions-journal.md` : **DEC-P06** (TOML + validation pydantic) porte un statut explicite.

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/15-configuration-and-storage.md` — §1 (cinq familles de données), §2 (format et emplacements DEC-P06, exemple `orbit.toml`, validation par schéma, cycle de vie de la configuration), §7 (CFG-001 à CFG-003).
- `documentation/architecture/02-global-architecture.md` — §3 (arborescence `<orbit-home>`), §4.1 (position de la configuration dans la séquence de démarrage).
- `documentation/architecture/03-core-components.md` — §1 (contrat `IConfigurationManager` en pseudo-code, responsabilités/« ne fait pas »), §9 (règles CORE-*).
- `documentation/architecture/05-plugin-manifest.md` — §3 (champ `config.schema`/`config.defaults` : contexte de la future config par plugin).
- `prompts/reports/development-conventions.md` — conventions de tests.

## 5. Tâches à réaliser

1. **Schéma interne versionné** : modèles pydantic de la configuration globale d'Orbit (sections `server`, `plugins`, `events`, `logs` au minimum, conformes à l'exemple de arch. 15 §2.1), avec valeurs par défaut pour chaque champ, version du schéma explicite et évolution réfléchie (ajouts rétrocompatibles ; rupture = nouvelle version).
2. **Chargement et fusion** : lecture de `<orbit-home>/config/orbit.toml` (parseur stdlib `tomllib`), fusion en couches : **defaults du schéma < fichier `orbit.toml` < overrides** (section `plugins.overrides.<id>` telle que documentée). La fusion est explicite et journalisée en mode debug.
3. **Validation au démarrage (CFG-001)** : fichier absent → démarrer avec les defaults (config facultative) ; fichier présent mais invalide (syntaxe TOML, champ inconnu, valeur hors contrainte) → **pas de démarrage**, erreur explicite listant chaque violation (chemin, valeur, règle violée). L'échec passe par le garde-fou de démarrage de 01-02 (état `failed`, code de sortie non nul).
4. **Détection des changements à chaud** : surveillance du fichier (polling léger ou watcher, selon disponibilité — documenter le choix), avec anti-rebond ; à chaque modification : relecture, revalidation, et —
   - configuration valide : remplacement de la configuration active, publication `core.config.changed` sur l'EventBus (payload : sections modifiées, ancienne/nouvelle valeur) ;
   - configuration invalide (CFG-002) : **l'ancienne configuration reste active**, erreur journalisée + notification par événement dédié (ex. `core.config.invalid`) ; le fichier invalide n'est jamais réécrit par le Core.
5. **API de souscription** : `subscribe(scope, callback) -> Unsubscribe` conforme au contrat de arch. 03 §1 (scope global ou par section à v1) ; callbacks appelés après publication de l'événement, avec garde-fou (exception d'un callback isolée).
6. **Base de la configuration par plugin** : mécanisme générique de résolution et de validation d'une configuration par plugin (`data/plugins/<id>/config.toml` + schéma + defaults fournis par le plugin) — la fusion reprend les mêmes couches (defaults < fichier < overrides globaux, arch. 15 §2.1). **L'intégration par plugin (lecture via `ctx.config`, écriture SDK) est implémentée en phase 03** : livrer ici le mécanisme et ses tests, sans branchement SDK.
7. **Intégration au registre de services** : le ConfigurationManager s'enregistre dans 01-02 et sa séquence de démarrage est mise à jour pour qu'aucun composant ne lise la configuration avant validation (CFG-001). Les constantes de défaut de 01-02 (port serveur, timeouts) sont remplacées par la lecture de la configuration — c'est une modification prévue de 01-02, à signaler comme telle dans le compte rendu.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est signalée, jamais appliquée.
- **Modifications imprévues** : l'adaptation de 01-02 (constantes → configuration) est prévue et doit être décrite dans le compte rendu ; toute autre modification d'un composant de phase précédente suit la procédure : expliquer, conséquences, correction proposée, validation humaine si une décision VALIDATED est remise en cause.
- **Git** : état vérifié avant modification ; **aucun commit ni push automatique**.
- CFG-001 (invalide ⇒ pas de démarrage, erreur explicite), CFG-002 (à chaud invalide ⇒ ancienne config conservée + notification), CFG-003 (pas de secrets dans les fichiers de configuration — ne pas créer de section secrets), CORE-001, DEC-P06 (TOML + pydantic).
- Le ConfigurationManager ne stocke aucune donnée applicative (arch. 03 §1) : c'est le rôle du StorageManager (01-06).
- Le dossier `config/` appartient au Core ; le Core n'écrit jamais dans `orbit.toml` à ce stade (l'édition via UI viendra en phase 04).

## 7. Fichiers et composants concernés

```text
core/…/config/
├── manager.py      (IConfigurationManager : chargement, fusion, revalidation)
├── schema.py       (schémas pydantic versionnés de la config globale)
└── watch.py        (détection des changements, anti-rebond)
tests/unit/…        (fusion, validation, souscription)
tests/integration/… (cycle complet avec EventBus et démarrage Core)
<orbit-home>/config/orbit.toml   (créé par les tests, jamais committé)
```

## 8. Tests attendus

Tests unitaires et d'intégration (fichiers TOML temporaires par test) :

- **Validation au démarrage** : fichier absent → defaults ; fichier valide → valeurs lues ; **syntaxe TOML cassée → pas de démarrage, erreur listant la violation** ; champ inconnu → refus ; valeur hors contrainte (ex. port hors plage) → refus (CFG-001).
- **Fusion** : priorité defaults < fichier < overrides vérifiée champ par champ, y compris overrides par plugin (`plugins.overrides.<id>`).
- **Changement à chaud valide** : modification du fichier → configuration active mise à jour, événement `core.config.changed` publié (payload vérifié), callbacks de souscription appelés.
- **Changement à chaud invalide (CFG-002)** : introduction d'une erreur dans le fichier → ancienne configuration toujours active, notification/événement d'erreur émis, aucun crash, fichier non réécrit.
- **Souscription** : désabonnement effectif ; callback en échec isolé (les autres reçoivent l'événement).
- **Cas d'échec** : fichier non lisible (permissions) → erreur explicite ; revalidation pendant la lecture (anti-rebond) → pas de revalidation partielle.

## 9. Critères d'acceptation

1. `config/orbit.toml` est chargé, fusionné (defaults < fichier < overrides) et validé par un schéma pydantic versionné.
2. Une configuration invalide au démarrage empêche le démarrage avec une erreur listant chaque violation (CFG-001, testé).
3. Un changement à chaud valide est détecté, revalidé et publié (`core.config.changed` sur l'EventBus).
4. Un changement à chaud invalide laisse l'ancienne configuration active avec notification d'erreur (CFG-002, testé).
5. L'API de souscription fonctionne et les callbacks sont isolés des échecs entre eux.
6. Le mécanisme de configuration par plugin (defaults/schéma/fichier) est en place et testé, sans branchement SDK (phase 03).
7. Le bootstrap de 01-02 consomme la configuration au lieu de constantes codées en dur.
8. Commande unique verte ; aucune documentation modifiée ; aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés (dont l'adaptation de 01-02), composants concernés, tests exécutés et résultats (y compris CFG-001 et CFG-002), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine.

- **VALIDATED** : configuration conforme à arch. 15 §2, CFG-001/CFG-002 testés.
- **PARTIAL** : travail partiel, restes listés.
- **BLOCKED** : prérequis manquant ou décision DEC-P06 contestée.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Le bus (01-03) et le stockage (01-06) — le ConfigurationManager n'utilise que l'EventBus et le système de fichiers.
- Tout fichier `config/orbit.toml` réel d'un utilisateur : les tests utilisent des répertoires temporaires.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas confondre « fichier absent » (OK, defaults) et « fichier invalide » (CFG-001, blocage) : les deux cas doivent être testés séparément.
- La détection à chaud doit être robuste aux écritures partielles de l'éditeur (anti-rebond) : sans elle, une revalidation sur un fichier à moitié écrit produirait des faux CFG-002.
- Ne pas implémenter `ctx.config` ni la relecture par les plugins : c'est le contrat SDK de la phase 03 (arch. 15 §2.3).
- Les valeurs par défaut (port 8420, timeouts, buffer d'événements) doivent rester cohérentes avec les exemples de arch. 15 §2.1 et les défauts de arch. 06 §4 pour les timeouts de cycle de vie (utilisés en 02-04).
- Éviter toute écriture du Core dans `config/` à ce stade : l'édition via l'UI arrive en phase 04 et introduira des règles propres.
