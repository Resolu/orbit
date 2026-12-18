# 05 — Manifeste de plugin

Décision de format : **YAML, fichier `orbit.plugin.yaml`**, validé par un JSON Schema publié par le Core (VALIDATED — DEC-P03). Alternatives étudiées en §7.

## 1. Pourquoi un manifeste dédié

Le manifeste est le **contrat déclaratif** entre le plugin et le Core. Il permet au Core de valider, charger et exposer un plugin **sans exécuter son code** — condition nécessaire à la validation avant chargement (06) et à la sécurité (17). Il contient l'identité, la compatibilité, les déclarations de capacités et les besoins du plugin.

**Évolution conceptuelle (VALIDATED — DEC-P13)** : dans le modèle par contrats d'interface ([11§1.1](11-capability-system.md)), le manifeste devra à terme permettre au plugin de déclarer les contrats qu'il **réalise** (offres) et ceux dont il **dépend** (besoins), en s'adressant à des contrats plutôt qu'à des fournisseurs. Le format de cette déclaration — comme celui des contrats eux-mêmes — n'est pas défini à ce stade (OQ-12) ; la structure actuelle de déclaration des capacités reste inchangée.

## 2. Exemple complet annoté

```yaml
# ===== Identité =====
apiVersion: 1                    # Version du format de manifeste (celle du Core)
id: github-connector             # Identifiant unique, immuable, kebab-case
name: GitHub Connector
version: 1.4.2                   # SemVer du plugin (DEC-P10)
description: Synchronise les pull requests et issues GitHub dans Orbit.
author: Orbit Team <team@example.com>
homepage: https://example.com/github-connector
license: MIT

# ===== Compatibilité =====
orbit:
  min: "1.0.0"                   # Version d'Orbit minimale
  max: "2.0.0"                   # Exclusive (SemVer)
sdk:
  min: "1.2.0"                   # Version minimale de l'Orbit SDK requise

# ===== Point d'entrée =====
entry:
  module: plugin                 # Module Python importable à la racine du dossier
  factory: create_plugin         # Symbole retournant l'instance du plugin

# ===== Exécution =====
runtime:
  mode: in-process               # in-process | subprocess (09)
  # Pour subprocess :
  #   mode: subprocess
  #   python: ">=3.12"           # interpréteur requis
  #   dependencies: requirements.txt   # installées dans le venv dédié

# ===== Dépendances =====
dependencies:
  python: ">=3.12"               # en mode in-process : doit correspondre au Core
  packages:                      # en mode in-process : gérées par l'installation (08§5)
    - name: pydantic
      version: ">=2.5"
      optional: false
    - name: rich
      optional: true
  system:                        # binaires externes requis (information, non installés)
    - name: git
      reason: "git clone des dépôts suivis"

# ===== Permissions recommandées =====
# FACULTATIVES et NON RESTRICTIVES (DEC-V11) : elles sont présentées à
# l'utilisateur à l'installation comme suggestion. Elles ne pré-autorisent
# rien et ne limitent jamais les autorisations ultérieures.
permissions:
  recommended:
    - capability: tool:core.http-request        # utiliser l'outil HTTP natif
    - capability: tool:core.file-read
    - capability: event:publish:github-connector.*
    - capability: mcp:consume:external          # consommer des serveurs MCP externes

# ===== Capacités exposées =====
capabilities:
  - kind: api                    # type de capacité standard (04§5)
    name: pulls
    version: "1"
    description: API REST des pull requests suivies
  - kind: tool
    name: github.list-prs
    description: Liste les PR des dépôts configurés
    inputSchema: schemas/capabilities/github.list-prs.schema.json
  - kind: mcp
    name: github-mcp             # expose tools/resources/prompts MCP (13)
  - kind: generic
    name: pr-feed                # capacité générique inter-plugins (11)
    version: "2"
    contract: schemas/capabilities/pr-feed.v2.schema.json

# ===== Vues d'interface (design system) =====
ui:
  entry: "orbit://plugins/github-connector/"   # Route racine du plugin
  navigation:
    - id: github-connector.pulls
      label: Pull requests
      icon: git-pull-request     # Icône Lucide (ICON-001)
      section: integrations
      route: /plugins/github-connector/pulls
      permission: plugin.github-connector.view   # requise pour l'affichage (CUI-318, UI-EVOL-03)
  # ≤ 3 vues : pas de section de navigation dédiée (PLUGIN-NAV-002)
  notifications:
    - id: github-connector.review-requested
      targets: ["/plugins/github-connector/pulls"]   # cibles déclarées uniquement (CUI-1317, UI-EVOL-03)

# ===== Configuration =====
config:
  schema: schemas/config.schema.json
  defaults:
    poll_interval_seconds: 30
    repositories: []

# ===== Outils recommandés (informationnels) =====
recommends:
  tools:
    - tool:core.http-request
    - tool:core.file-read
```

## 3. Référence des champs

| Champ | Obligatoire | Type/Règles | Usage Core |
|---|---|---|---|
| `apiVersion` | oui | entier ; version du format de manifeste reconnue par le Core | Rejet si inconnue (18) |
| `id` | oui | `^[a-z][a-z0-9-]*$`, ≤ 63 car. ; **immuable** après installation | Identité du plugin (12) |
| `name` | oui | texte ≤ 100 | Affichage |
| `version` | oui | SemVer 2.0.0 | Mises à jour (08§7) |
| `description` | oui | texte ≤ 500 | Affichage |
| `author`, `homepage`, `license` | non | texte/URL | Affichage |
| `orbit.min` / `orbit.max` | oui | SemVer ; `max` exclusive | Refus de chargement si incompatible (18) |
| `sdk.min` | oui | SemVer | Refus si SDK du Core plus ancien |
| `entry.module`, `entry.factory` | oui | symboles Python | Chargement (06) |
| `runtime.mode` | non (défaut `in-process`) | enum | RuntimeManager (09) |
| `runtime.cpu_heavy` | non (défaut `false`) | booléen | Si vrai, les handlers du plugin sont exécutés via executor par défaut (règle de coopération CPU, 09 §2.1) |
| `dependencies.python` | conditionnel | spec de version | Vérification au chargement / création du venv |
| `dependencies.packages` | conditionnel | liste nom+spec, `optional` | Installation dans le venv ou vérification de l'env partagé (08§5) |
| `dependencies.system` | non | informationnel | Affiché à l'installation ; **non vérifié automatiquement en v1** (19) |
| `permissions.recommended` | non | liste de `CapabilityRef` | Suggestions à l'installation ; jamais contraignantes (DEC-V11) |
| `capabilities[]` | non | voir §4 | Enregistrement dans les registres à l'activation |
| `ui` | non | routes + navigation | Contrôle par l'UiBridge ; conforme PLUGIN-NAV-001, V-36 (DEC-V19) |
| `ui.navigation[].permission` | non | référence de permission | Vue masquée si non satisfaite (CUI-318, UI-DEC-P10 / UI-EVOL-03) ; ajout optionnel rétrocompatible (18 §2) |
| `ui.notifications[].targets` | non | liste de routes internes validées | Seules cibles utilisables par les notifications du plugin (CUI-1317, UI-EVOL-03) ; le Core refuse une cible non déclarée |
| `config.schema` | non | chemin de JSON Schema | Validation de la configuration du plugin (15) |
| `config.defaults` | non | objet | Valeurs par défaut |
| `recommends.tools` | non | liste de `CapabilityRef` | Affiché à l'activation ; l'utilisateur active ensuite (14§4) |

Règles de cohérence :

- **MANIFEST-001 (MUST)** — Les capacités `kind: api|tool|mcp|generic` déclarées doivent être effectivement enregistrées par le plugin pendant Initialize ; un écart bloquant est détecté en fin d'Initialize (rapprochement déclarations/inscriptions).
- **MANIFEST-002 (MUST)** — Deux plugins ne peuvent pas déclarer le même `id` ; le second est rejeté (08§4).
- **MANIFEST-003 (MUST)** — `orbit.max` est toujours exclu ; l'absence de `orbit.max` signifie « compatible tant que apiVersion est reconnue » (18§4).
- **MANIFEST-004 (SHOULD)** — Toute capacité a une description et, quand le type le permet, un schéma de payload.

## 4. JSON Schema (extrait du contrat de validation)

Le Core publie `schemas/manifest/orbit-plugin-manifest.schema.json` (versionné avec `apiVersion`). Extrait illustratif :

```jsonc
{
  "$id": "https://orbit.dev/schemas/manifest/v1/orbit-plugin-manifest.schema.json",
  "type": "object",
  "required": ["apiVersion", "id", "name", "version", "orbit", "entry"],
  "properties": {
    "apiVersion": { "const": 1 },
    "id": { "type": "string", "pattern": "^[a-z][a-z0-9-]{0,62}$" },
    "version": { "$ref": "#/$defs/semver" },
    "orbit": {
      "type": "object",
      "required": ["min"],
      "properties": {
        "min": { "$ref": "#/$defs/semver" },
        "max": { "$ref": "#/$defs/semver" }
      }
    },
    "entry": {
      "type": "object",
      "required": ["module", "factory"],
      "properties": {
        "module": { "type": "string", "pattern": "^[A-Za-z_][A-Za-z0-9_.]*$" },
        "factory": { "type": "string" }
      }
    },
    "runtime": {
      "type": "object",
      "properties": {
        "mode": { "enum": ["in-process", "subprocess"] },
        "cpu_heavy": { "type": "boolean" }
      }
    }
    // capabilities, ui, config, permissions : définis intégralement dans le
    // schéma complet, rédigé à l'implémentation (prompt 02-01, qui en est le livrable)
  },
  "$defs": { "semver": { "type": "string", "pattern": "^\\d+\\.\\d+\\.\\d+(-[0-9A-Za-z.-]+)?$" } },
  "additionalProperties": false
}
```

`additionalProperties: false` en v1 : un champ inconnu fait échouer la validation (un manifeste silencieusement ignoré est pire qu'un rejet explicite). Les évolutions passent par `apiVersion: 2`.

## 5. Exemples minimaux

### 5.1 Plugin minimal in-process

```yaml
apiVersion: 1
id: hello-world
name: Hello World
version: 0.1.0
description: Plugin d'exemple minimal.
orbit:
  min: "1.0.0"
sdk:
  min: "1.0.0"
entry:
  module: plugin
  factory: create_plugin
```

### 5.2 Plugin subprocess avec venv (DEC-V03, DEC-V04)

```yaml
apiVersion: 1
id: heavy-ml
name: Heavy ML Models
version: 2.0.0
description: Inférence locale nécessitant torch (incompatible avec l'env partagé).
orbit:
  min: "1.0.0"
  max: "2.0.0"
sdk:
  min: "1.0.0"
entry:
  module: plugin
  factory: create_plugin
runtime:
  mode: subprocess
  python: ">=3.12"
dependencies:
  packages:
    - name: torch
      version: ">=2.2"
capabilities:
  - kind: tool
    name: ml.classify
    inputSchema: schemas/capabilities/ml-classify.schema.json
```

Le code s'exécute dans le venv du plugin, communiquant avec le Core via le Host Agent JSON-RPC (09§4) ; le contrat d'exposition reste identique.

## 6. Validation du manifeste

Effectuée par le PluginLoader **avant tout import de code**, en cinq contrôles successifs :

1. **Syntaxe** : YAML valide, conforme au JSON Schema de `apiVersion`.
2. **Identité** : `id` unique dans le PluginRegistry ; pas de conflit.
3. **Compatibilité** : version d'Orbit courante ∈ `[orbit.min, orbit.max)` ; `sdk.min` ≤ version du SDK fournie.
4. **Structure** : fichiers obligatoires présents (entry module, schémas référencés) ; pas de symbole dans un dossier interdit.
5. **Cohérence** : références internes résolues (chemins de schémas existants, icônes déclarées, permissions bien formées).

Un échec de validation place le plugin dans l'état *Installé — invalide* : il est répertorié mais non activable, avec la cause affichée (08§4).

## 7. Alternatives de format étudiées (VALIDATED — DEC-P03)

| Critère | YAML | JSON | TOML (pyproject-like) |
|---|---|---|---|
| Lisibilité manifeste riche (imbrication, listes) | Excellente | Moyenne (verbosité, pas de commentaires) | Moyenne (imbrication pénible) |
| Commentaires | Oui | Non | Oui |
| Validation formelle | JSON Schema | JSON Schema | Pas de standard unique mature |
| Écosystème Python | yaml/pysafe omniprésent | stdlib | tomllib (stdlib 3.11+) |
| Risque | Types surprises (booléens `yes/no`) | Aucun | Construction des tableaux imbriqués |

Décision : YAML avec **JSON Schema strict**, parseur YAML en mode safe et normalisation des types (le schéma re-valide les types après parse, ce qui neutralise les surprises YAML). TOML reste le choix pour les *fichiers de configuration* utilisateur (15), où sa simplicité plat est un avantage — la séparation manifeste (YAML, riche, écrit une fois) / configuration (TOML, plat, édité souvent) est assumée.

## 8. Évolution du manifeste

- Le champ `apiVersion` verrouille le format : le Core d'Orbit N lit les manifestes `apiVersion ≤ N` et **refuse les versions supérieures** avec un message explicite.
- Ajouts rétrocompatibles en v1 (champs optionnels) ; toute rupture passe en v2 avec un traducteur v1→v2 côté Core pendant au moins une version majeure (18§5).

## 9. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| MANIFEST-001 | Déclarations de capacités = inscriptions effectives | MUST | PROPOSED |
| MANIFEST-002 | Identifiant unique, rejet des doublons | MUST | PROPOSED |
| MANIFEST-003 | `orbit.max` exclu ; sans max, compatibilité par apiVersion | MUST | PROPOSED |
| MANIFEST-004 | Description et schéma pour toute capacité | SHOULD | PROPOSED |
| MANIFEST-005 | Validation complète avant tout import de code | MUST | PROPOSED |
