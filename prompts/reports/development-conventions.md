# Conventions de développement — cadre technique transverse Orbit

**Produit par** : prompt 00-03 · **Date** : 2026-11-29 · **Statut** : référencé par la règle transverse n° 10 de `prompts/README.md` (ajoutée) — tous les prompts d'implémentation l'appliquent. Toute modification passe par le processus d'évolution (prompt de la phase concernée → proposition → validation).

Ce fichier décrit des **conventions**, pas des choix d'implémentation métier. Les décisions VALIDATED (voir `decisions-journal.md`) priment : en cas de conflit, ARCH-008 et le journal des décisions font foi.

## 1. Structure de dépôt (monorepo)

```text
orbit/
├── core/                   # Projet Python `orbit-core` (le Core, import `orbit.core`)
│   └── src/orbit/core/     # code source (src layout)
│       ├── plugins/        # Plugin System (registre, loader, lifecycle, watcher)
│       ├── events/         # EventBus + journal borné
│       ├── config/         # ConfigurationManager
│       ├── storage/        # StorageManager, orbit.db, migrations
│       ├── logging/        # LoggingSystem
│       ├── permissions/    # registres, PermissionManager (phase 05)
│       ├── tools/          # ToolRegistry/Manager (phase 06)
│       ├── api/            # ApiGateway (phase 04+07)
│       ├── mcp/            # McpGateway (phase 08)
│       ├── notifications/  # NotificationCenter (phase 09)
│       ├── monitoring/     # HealthMonitor (phase 10)
│       └── ui/             # UiBridge (03-02)
├── sdk/                    # Projet Python `orbit-sdk` (indépendant du core)
│   └── src/orbit/sdk/      # PluginContext, proxys, host agent, ipc
├── plugins/                # Plugins (dont hello-world, 03-03) — pas committés en runtime
├── ui/                     # Application UI Host (Vue 3 + TS + Vite, DEC-T01)
├── schemas/                # manifest (JSON Schema orbit.plugin.yaml), contracts (00-04)
├── tests/                  # tests transverses : unit/, integration/, e2e/
├── documentation/          # INTouchable (référence)
├── prompts/                # Feuille de route + rapports
└── pyproject.toml, Makefile, .gitignore, etc.
```

- Paquets **installables séparément** : `core/` et `sdk/` sont deux projets Python distincts (ARCH-002 : le SDK ne dépend jamais des modules internes du Core) ; workspace uv pour développer les deux ensemble.
- La structure fine des sous-paquets reste flexible : les prompts de phase fixent l'arborescence cible de leur périmètre ; ne pas contredire les noms ci-dessus sans mettre à jour ce fichier.
- `data/`, `config/`, `plugins/`, `logs/`, `backups/` au runtime vivent sous `ORBIT_HOME` (défaut `~/.orbit`, Windows : `%APPDATA%/orbit` — confirmation à 01-01, journal §3) — **jamais** committés.

## 2. Versions et outillage Python

| Sujet | Convention |
|---|---|
| Version Python | **3.12** minimum (DEC-V20) ; `requires-python = ">=3.12"` |
| Gestionnaire de paquets | **uv** (projets `core/` et `sdk/`, workspace) ; repli pip documenté (01-01 confirme) |
| Dépendances | Minimales et justifiées ; attendues : `fastapi`, `uvicorn`, `pydantic`, `pyyaml`, `watchfiles` (watcher), `tomlkit` ou `tomllib`+écriture ; SQLite via stdlib ; keyring (11-01) ; `mcp` (08-01, PROPOSED 13 §3.1) |
| Tests | **pytest** + **pytest-asyncio** (boucle DEC-P02) ; fixtures pour `<orbit-home>` temporaire |
| Lint / format | **ruff** (lint + format) |
| Typage | **mypy** en strict sur `core/` et `sdk/` (code typé, règle de qualité §2 des prompts) |
| Couverture | Pas de seuil magique : chaque prompt liste ses scénarios minimaux et cas d'échec — c'est la couverture, pas le pourcentage, qui est revu |
| Commande unique | `make test` à la racine : lint + typage + tests des deux paquets Python (voir §5) |

## 3. Outillage frontend (`ui/`)

| Sujet | Convention |
|---|---|
| Base | Vue 3 + TypeScript + Vite (DEC-T01, STRICT) — pas d'autre framework |
| Gestion d'état | **Pinia** (choix idiomatif Vue 3, `technology/04 §5`) |
| Composants | Catalogue du design system implémenté en composants Vue natifs ; **aucun composant visuel tiers** (COMP-USE-001, CUI-1601). ⚠ RESTE-OPEN (journal §3) : autorisation des **primitives headless** (comportement/a11y sans rendu) — à trancher avant 04-02 ; en attendant, aucune dépendance UI |
| Icônes | **Lucide** exclusivement (ICON-001) |
| Tokens | Pipeline `design-system/tokens/tokens.json` → variables CSS `--orbit-*` (TOKEN-003) ; token manquant = échec de build ; le fichier n'est jamais modifié (TOKEN-003, `04-01` §12) |
| Tests | **Vitest** (unitaires composants) ; **Playwright** pour les tests E2E de la vertical slice (04-08) |
| Lint / format | ESLint + Prettier (config TypeScript strict) |
| Gestionnaire de paquets JS | **pnpm** |
| API client | Types dérivés des schémas pydantic / OpenAPI (`technology/04 §1`) |

## 4. Conventions de code et de commits

- **Langue du code** : identifiants, commentaires et docstrings en **anglais** (I18N-001 impose l'anglais pour les chaînes UI ; l'anglais partout dans le code évite deux conventions). Documentation projet et comptes rendus : français.
- **Style** : ruff/ESLint font foi ; gestion explicite des erreurs (pas d'exception avalée), logs pertinents (pas de print), interfaces publiques documentées (docstring + type hints), pas de sur-ingénierie.
- **TDD** chaque fois que pertinent : les prompts de phase listent les scénarios minimaux et cas d'échec — les écrire d'abord quand le comportement est précisé par la documentation.
- **Commits** : Conventional Commits en anglais (`feat(core): ...`, `fix(sdk): ...`, `docs(prompts): ...`, `test(ui): ...`), un commit par unité cohérente. Aucun commit automatique par Vibe : les commits sont réalisés **après validation humaine** de chaque prompt (règle transverse n° 7).
- **Branches** : travail sur branche courte par prompt ou directement sur la branche courante selon la préférence du commanditaire ; pas de push sans validation.

## 5. Définition de « terminé » (chaque prompt)

Une étape est considérée comme terminée quand **toutes** les conditions suivantes sont réunies :

1. **Code** : les tâches listées par le prompt sont réalisées, périmètre strict (règle transverse n° 2) ;
2. **Tests** : les tests attendus par le prompt passent (`make test` + tests frontend le cas échéant), y compris les cas d'échec listés ;
3. **Doc des interfaces publiques** : docstrings/type hints à jour pour tout ce qui est exposé ;
4. **Conformité** : vérification contre les règles citées par le prompt (ARCH-*, règles de phase, design system pour l'UI avec checklist V-* quand applicable) ;
5. **Compte rendu** : statut proposé + les 9 points obligatoires (README §3), puis **arrêt et attente de validation humaine** (règle n° 1) ;
6. Après validation humaine : mise à jour du tableau de suivi (`prompts/README.md` §7), commit.

« Terminé » ≠ VALIDATED : seul le commanditaire valide.

## 6. Points de vigilance transverses (rappel)

- Découverte ≠ autorisation (ARCH-004) : pas de cache d'autorisation, jamais.
- Le Core ne contient aucun métier (ARCH-001) ; les vérifications de sécurité sont **toujours** côté Core (CUI-004) — l'UI masque, ne décide jamais.
- Permissions ≠ sandbox (ARCH-007) : ne jamais implémenter de « garantie » de sécurité in-process au-delà de ce que la documentation assume.
- Erreurs : le format commun API-ERR-001/002 (inspiré RFC 9457, `request_id`, codes canoniques) s'applique à toute l'API ; aucune stack trace ni chemin système dans les réponses (API-ERR-002, SEC-004 : secrets masqués dans les logs).
- Horodatages ISO 8601 UTC (TIME-001) ; événements au format DEC-T15 (`{seq, type, ts, payload}`).
- `documentation/` : jamais modifiée — corrections via `documentation-corrections.md` après validation (DEC-J05).
