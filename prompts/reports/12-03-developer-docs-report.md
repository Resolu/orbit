# Rapport 12-03 — Documentation développeur

| | |
|---|---|
| **Prompt** | 12-03 — Documentation développeur |
| **Statut proposé** | **VALIDATED** (2026-12-11, décision orchestrateur ; épreuve finale réussie, frictions traitées ou reportées avec justification) |
| **Date** | 2026-12-13 |
| **Prérequis** | 12-01 et 12-02 VALIDATED ; phases 01–11 VALIDATED |

## 1. Résumé

`docs-dev/` est créé à la racine du dépôt (hors `documentation/`) : un
sommaire et neuf guides en **anglais** (langue annoncée en tête, I18N-001),
couvrant le démarrage, le manifeste, le SDK, le cycle de vie et l'UI, les
permissions, les outils et MCP, le versionnage et la mise à jour. Chaque
exemple de code est extrait d'un plugin qui s'exécute réellement
(`examples/hello-world`, `plugins/github-connector`, `plugins/ci-monitor`,
`plugins/note-keeper`).

L'épreuve finale a été faite par un plugin **entièrement nouveau**,
`plugins/note-keeper` (sujet différent des plugins de référence), écrit en ne
suivant que `docs-dev/`, puis installé/activé par le pipeline standard dans son
propre test. Les frictions ont été consignées dans
`docs-dev/validation-report.md` et la documentation corrigée.

## 2. Arborescence de `docs-dev/`

```text
docs-dev/
├── README.md               # sommaire, langue, conventions, versions de référence
├── getting-started.md      # plugin en 15 minutes, installation, activation, première vue UI, erreurs de débutant
├── manifest-reference.md   # chaque champ du manifeste, cinq contrôles, profils
├── sdk-reference.md        # PluginContext + 13 services, erreurs canoniques, règles d'usage, sync/async, après Destroy
├── ui-and-lifecycle.md     # états/transitions, Initialize/Start/Stop, tâches tracées, health, orbit.ui, ISO, NAV, V-32..V-37
├── permissions.md          # découverte ≠ autorisation, demande non bloquante, mode dégradé, révocation, DEC-V11
├── tools-and-mcp.md        # outils, schémas, dangerous, outil natif, MCP exposition et consommation
├── versioning.md           # SemVer, orbit.min/max, apiVersion, majors de capacités, dépréciation SDK
├── updating-a-plugin.md    # remplacement de dossier, migrations, coexistence, CapabilityUnavailable
└── validation-report.md    # épreuve finale : méthode, frictions, corrections, divergences signalées
```

## 3. Épreuve finale (usage réel)

- **Qui** : l'agent d'implémentation (moi), en une session. Limite honnête
  consignée : l'agent connaissait le SDK pour avoir rédigé `docs-dev/` ; la
  limite mesure donc surtout la complétude/correction de la doc plutôt que la
  découvrabilité par un parfait inconnu.
- **Quoi** : `plugins/note-keeper` — 2 outils (`notes.add`, `notes.list`),
  1 capacité générique (`note-feed@1`), 1 vue de navigation, événements,
  configuration et stockage.
- **Comment** : lecture seule de `docs-dev/`, création du plugin de zéro
  (sans copier un plugin existant), puis test d'activation propre au plugin.
- **Résultat** : `uv run pytest plugins/note-keeper/tests/test_activation.py -q --no-cov`
  → **1 passed**. Le plugin passe `Installed` → `Active` (réconciliations
  MANIFEST-001 UI/outils/générique acceptées), expose 3 capacités, puis
  `Disabled`.
- **Rejeu du guide de démarrage** : `uv run pytest tests/integration/test_hello_world_plugin.py -q`
  → 6 passed ; `orbit start` réel avec `examples/hello-world` copié →
  plugin `active` via l'API admin ; `PUT`/`GET` du descriptif `orbit.view/1`
  → HTTP 200 sur un vrai Core.

## 4. Corrections appliquées à `docs-dev/`

- `getting-started.md` : port HTTP par défaut corrigé (`8420`, surchargeable
  par `[server] port`).
- `manifest-reference.md` : exemple complet de `config.schema.json`, format
  du catalogue i18n, clarification `ui.navigation[].id` (forme nue ou
  préfixée) / `route` identique aux deux côtés.
- `ui-and-lifecycle.md` : import `HealthReport` dans l'exemple de santé,
  clarification navigation.
- `sdk-reference.md` : formulation `CapabilityUnavailable` pour
  `ctx.ui.navigate`.

Aucune correction n'a été jugée suffisamment substantielle pour rejouer
intégralement l'épreuve : les éléments corrigés sont des clarifications, pas
des procédures changées, et le plugin `note-keeper` s'active déjà.

## 5. Incohérences implémentation ↔ documentation de référence (signalées, jamais corrigées sur place)

`documentation/` n'a pas été modifiée. Détail complet dans
`docs-dev/validation-report.md` §4 :

| # | Constat | Proposition |
|---|---|---|
| D1 | 05 §5.1 : l'exemple minimal utilise `orbit.min: "1.0.0"` alors que le Core du dépôt est `0.1.0` → copie = `InstalledInvalid` | Indiquer un placeholder ou la version courante |
| D2 | 07 §3.10 : `ctx.ui` présenté comme aligné sur `tokens/components/icons/notify/dialogs/navigation/search/status/theme` ; l'implémentation n'expose que navigation + notifications | Préciser que le reste est `orbit.ui` côté Host/descriptif |
| D3 | 12 §3 : espace d'événements écrit `plugin.<son-id>.*` ; l'implémentation utilise `event.<plugin_id>.*` (le producteur est `plugin.<id>`) | Aligner la formulation |
| D4 | 11 §2 : référence d'exemple `tool:github-connector:github.list-prs` sans `@major` | Ajouter `@1` |
| D5 | 07 §3.8 : `connect_external` retourne une session ; l'implémentation accepte aussi `await` | Documenter les deux styles |
| D6 | 05 §3 : `ui.navigation[].icon` décrit comme identifiant Lucide ; seul le dictionnaire Core est accepté en v1, aucun champ pour déclarer une icône propre | Déjà noté dans `validation.py` ; à trancher en v2 |

## 6. Vérifications exécutées

| Vérification | Résultat |
|---|---|
| `uv run ruff check plugins/note-keeper` | All checks passed |
| `uv run ruff format --check plugins/note-keeper` | 5 files already formatted |
| `uv run pytest plugins/note-keeper/tests/test_activation.py -q --no-cov` | 1 passed |
| `uv run pytest tests/integration/test_hello_world_plugin.py -q --no-cov` | 6 passed |
| `orbit start` réel + API admin (santé du chemin de démarrage) | plugin `active` |
| `PUT`/`GET` descriptif `orbit.view/1` sur un vrai Core | HTTP 200 |
| `scripts/run-tests.sh` (suite complète) | **1624 passed** (8 min 54 s, exit 0) au second passage ; premier passage à 1 échec imputable au test de l'épreuve, corrigé (voir §7) |

Aucun code sous `core/`, `sdk/`, `ui/` ou `tests/` n'a été modifié ; `mypy`
n'est donc pas requis par ce prompt (il n'a pas été lancé sur des fichiers
inchangés).

## 7. Résultat exact de la suite globale

`scripts/run-tests.sh` (suite complète backend, profil `full`) :

- **Premier passage** : `1 failed, 1623 passed in 533.24s` — l'échec venait du
  test du plugin de l'épreuve, qui importait des helpers du Core
  (`tests/unit/test_example_plugin_conformity.py::test_plugins_import_only_the_public_sdk`,
  ARCH-002 appliqué à tout `plugins/**/*.py`). Le test a été réécrit pour ne
  parler qu'HTTP au Core (aucun import Core), et le test de conformité repasse
  seul (3 passed).
- **Second passage (final)** : `1624 passed, 4 warnings in 534.24s` (exit 0),
  log `/tmp/orbit-full-tests-2.log`.

Aucun test de la suite n'a été modifié.

## 8. Risques restants

- Pas d'épreuve par un développeur réellement externe (voir §3).
- La moitié UI de l'épreuve s'arrête à l'enregistrement de navigation : le
  descriptif a été publié manuellement pour `hello-world`, pas généré par
  `note-keeper`.
- Consommation MCP externe, mode subprocess et coexistence de majors :
  documentés mais non exercés par le plugin de l'épreuve.
- Aucune surface SDK de publication du descriptif : la « première vue UI »
  reste un flux à deux acteurs (plugin + opérateur).

## 9. Mapping des critères d'acceptation

| AC | Statut | Preuve |
|---|---|---|
| AC1 `docs-dev/` racine, neuf guides, pas de section vide | PASS | `docs-dev/README.md` + 9 guides complets |
| AC2 Aucun fichier de `documentation/` modifié | PASS | `git status --short` : aucune entrée `documentation/` |
| AC3 Démarrage rejouable → plugin minimal actif | PASS | test hello-world 6 passed ; `orbit start` réel → `active` |
| AC4 Manifeste et SDK complets (05 §3, 07 §2) | PASS | `manifest-reference.md` §1 ; `sdk-reference.md` §1–2 (13 services) |
| AC5 Règles design system récapitulées (V-32..V-37, ISO, NAV) | PASS | `ui-and-lifecycle.md` §6–8 |
| AC6 Épreuve finale : plugin nouveau fonctionnel, frictions traitées | PASS | `plugins/note-keeper`, test 1 passed, `validation-report.md` §3 |
| AC7 Chaque exemple vient d'un plugin exécutable | PASS | extraits de hello-world, github-connector, ci-monitor, note-keeper |
| AC8 Rapport : frictions, corrections, points reportés | PASS | `docs-dev/validation-report.md` + ce rapport |

## 10. État git

Aucun commit, push, stash, checkout ni reset. Les ~250 changements non
commités des phases précédentes sont préservés. Fichiers créés par 12-03 :
`docs-dev/` (10 fichiers), `plugins/note-keeper/` (dont son test), et ce
rapport.
