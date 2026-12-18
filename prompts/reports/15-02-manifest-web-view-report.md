# 15-02 — Manifeste et SDK : déclaration d'une vue web (compte rendu)

| | |
|---|---|
| **Prompt** | 15-02 (phase 15 — extensibilité de l'UI des plugins) |
| **Statut proposé** | **VALIDATED** (proposé) — tous les critères d'acceptation §9 sont couverts et testés ; validation humaine requise |
| **Décision directrice** | 2026-12-18 : modèle hybride ; `orbit.view/1` conservé par défaut, vue web opt-in dans une iframe sandboxée à origine opaque |
| **Spécification de référence** | `prompts/reports/15-01-plugin-web-ui-spec.md` (VALIDATED) — fait foi en cas de divergence |
| **Documentation** | `documentation/` **intacte** (DEC-J05) ; aucune divergence documentaire n'a été appliquée |

---

## 1. Résumé

Ce prompt établit la **déclaration** du mode web, sans servir d'assets ni rendre d'iframe :

- schéma du manifeste : `ui.navigation[].renderer` (`declarative` par défaut, `web`) et bloc fermé `web` (`assets`, `entry`, `bridge`, `bridge_version`, `title`), avec contrainte `if/then` stricte (`web` requis si et seulement si `renderer: web`) ;
- modèle Python : `WebViewDeclaration`, `NavigationItem.renderer/web`, cohérence validée à la construction ;
- validation d'installation : confinement résolu (`resolve()` + `is_relative_to`), refus des liens symboliques, du namespace `__orbit__`, des extensions hors liste blanche, des quotas, des capacités inconnues/dupliquées ou de `config.write` sans `config.read`, refus d'une majeure de pont incompatible ; avertissement si `__orbit__/bridge.js` n'est pas référencé exactement une fois ;
- `UiBridge` : cohérence manifeste ↔ inscription (`renderer`, `entry`) et payload enrichi de `renderer`/`web_entry` uniquement ;
- SDK : `WebView`, `NavigationView.renderer/web`, `UiAccess.register_view(..., renderer, web)` avec revalidation ;
- types UI et transport d'événement adaptés (une vue sans `renderer` reste déclarative) ;
- versions : `orbit.ui` **1.1.0** (MINOR additif, majeure 1 conservée), SDK **1.10.0**.

Aucun asset n'est servi, aucune session web n'est créée, aucune iframe n'est montée : ces responsabilités restent en 15-03/15-04/15-05.

## 2. Fichiers

### Créés

| Fichier | Rôle |
|---|---|
| `core/src/orbit/core/ui/web.py` | Constantes partagées : capacités du pont (ré-exportées), namespace runtime, extensions servables, quotas, versions du pont |
| `tests/unit/test_web_view_declaration.py` | Schéma, modèle et validation d'installation de la déclaration web (23 tests) |
| `tests/unit/test_ui_bridge_web.py` | Cohérence manifeste ↔ inscription, payload, revalidation SDK (12 tests) |
| `ui/tests/web-view-navigation.spec.ts` | Parsing additif du payload de navigation (4 tests Vitest) |
| `prompts/reports/15-02-manifest-web-view-report.md` | Le présent rapport |

### Modifiés

| Fichier | Changement |
|---|---|
| `core/src/orbit/core/manifest/schema/orbit-plugin-manifest.schema.json` | `renderer`, `web` (objet fermé), `allOf if/then` ; additif, `apiVersion: 1` inchangé |
| `core/src/orbit/core/manifest/model.py` | `WebViewDeclaration`, `NavigationItem.renderer/web`, `from_dict`, validateur `WEB-005` |
| `core/src/orbit/core/manifest/validation.py` | Contrôles structure (confinement, symlinks, `__orbit__`, quotas, extensions, entrée) et cohérence (capacités, majeure du pont) |
| `core/src/orbit/core/ui/bridge.py` | `RegisteredView.renderer/web_entry`, `as_payload`, cohérence `WEB-003` ; import différé de `KNOWN_STANDARD_ICONS` (cycle) |
| `core/src/orbit/core/ui/version.py` | `ORBIT_UI_VERSION = "1.1.0"`, `ORBIT_UI_MAJOR = 1` |
| `core/src/orbit/core/events/model.py` | `UiNavigationChangedData.renderer/web_entry` (sinon les champs étaient supprimés par le modèle typé) |
| `core/src/orbit/core/api/models.py`, `api/service.py` | `PluginViewRegistration.renderer/web_entry` et alimentation des deux projections (snapshot et détail plugin) |
| `core/src/orbit/core/version.py` | `ORBIT_SDK_VERSION = "1.10.0"` |
| `sdk/src/orbit/sdk/ui.py` | `BRIDGE_*`, `WebView`, validations partagées, `NavigationView`, `UiAccess.register_view` |
| `sdk/src/orbit/sdk/version.py`, `sdk/pyproject.toml`, `uv.lock` | SDK 1.10.0 |
| `sdk/src/orbit/sdk/__init__.py` | Export de `WebView` |
| `ui/src/types/navigation.ts` | `ViewRenderer`, `PluginView.renderer?/webEntry?`, `NavigationEventPayload.renderer/web_entry` |
| `ui/src/services/navigation-events.ts` | Parsing strict, défaut `declarative` pour un ancien payload |
| `ui/src/stores/navigation.ts` | Projection et hydratation du mode de rendu |
| `ui/src/services/orbit-ui.ts` | `ORBIT_UI_VERSION = "1.1.0"` |
| `ui/tests/navigation.spec.ts` | Payload de fixture complété |
| `tests/unit/test_admin_api_settings.py`, `tests/unit/test_sdk_context.py`, `ui/tests/plugin-view-isolation.spec.ts` | Assertions de version mises à jour (1.10.0 / 1.1.0) |

Aucun fichier de `documentation/` n'a été touché.

## 3. Décisions

1. **Source unique de l'ensemble des capacités : le SDK.** `BRIDGE_CAPABILITIES` est défini dans `sdk/src/orbit/sdk/ui.py`, puis ré-exporté par `core/src/orbit/core/ui/web.py`. Le prompt suggérait le module Core, mais ARCH-002 interdit au SDK d'importer le Core : la seule source réellement partageable doit vivre côté SDK (le Core importe le SDK). Il n'y a qu'une définition.
2. **`theme` est accepté dans l'ensemble fermé.** La §6.5 de la spécification traite le thème comme service de base, mais son exemple §3.2 déclare `theme` et le prompt le liste. L'accepter ne donne aucun pouvoir : `theme.get` reste toujours disponible en lecture seule (BRIDGE-009).
3. **Liste blanche MIME = §5.6 de la spécification** : `.avif` et `.ico` acceptés, `.woff`, `.ttf` et `.map` refusés (voir §5, divergences).
4. **Quota de fichiers = 2 000** (§5.8 de la spécification) et non 200.
5. **Quota calculé sur la racine d'assets de la vue** (`web.assets` résolue), pas sur un dossier `ui/` du plugin : la spécification §5.8 parle des « assets d'une vue ». Le prompt mentionne « la racine `ui/` », ambiguïté signalée.
6. **Avertissement, pas échec**, pour `__orbit__/bridge.js` non référencé exactement une fois (spec §3.2 règle 2 / §6.1) : le journal porte `WEB-SESSION-005`.
7. **`PluginView.renderer` est optionnel côté UI** : « une vue sans renderer est déclarative » est l'exigence, et cela évite de modifier des dizaines de fixtures. Le store renseigne toujours la valeur ; le parseur d'événement applique le défaut.
8. **`renderer`/`web_entry` ajoutés aussi au modèle d'événement typé et au snapshot admin** : sans cela, pydantic supprimait silencieusement les champs avant le Host (§3.3 de la spécification : chaque entrée porte son `renderer`).
9. **Validation SDK → `ValidationFailed`** : `UiAccess.register_view` convertit le `ValueError` de `NavigationView` en erreur canonique du SDK. Aucun test existant ne dépendait du `ValueError` brut.
10. **`bridge_version` = majeure textuelle** (`"1"`), comparée à `BRIDGE_MAJOR = 1` ; une valeur non numérique ou d'une autre majeure est refusée avec cause lisible (PLUGIN-API-003).

## 4. Tests exécutés et résultats exacts

| Commande | Résultat |
|---|---|
| `uv run pytest tests/unit/test_web_view_declaration.py tests/unit/test_ui_bridge_web.py -q` | **35 passed** |
| `uv run pytest tests/unit/test_manifest_model.py tests/unit/test_manifest_validation.py tests/unit/test_ui_bridge.py tests/unit/test_ui_compatibility.py tests/unit/test_admin_api_navigation.py -q` | **99 passed** |
| `npx vitest run tests/web-view-navigation.spec.ts` | **4 passed** |
| `npx vitest run tests/navigation.spec.ts` | **30 passed** |
| `npm run typecheck` | OK (aucune erreur) |
| `scripts/run-tests.sh lint` | OK (`ruff check`, `ruff format --check`, `mypy` : 173 fichiers source, aucun problème) |
| `scripts/run-tests.sh` (suite complète) | **1 697 passed, 0 failed**, 4 warnings, 545,52 s |
| `npm run test` (suite UI) | **46 fichiers, 420 tests passed** |

Honneteté sur les exécutions intermédiaires :
- premier `scripts/run-tests.sh` : 2 échecs (`test_admin_api_settings`, `test_sdk_context`) dus à des assertions de version figées sur 1.9.0 ; corrigées puis **relancées isolément (2 passed)** et couvertes par la suite complète finale ;
- premier `npm run test` : 2 échecs, dont une assertion de version 1.0.0 (corrigée) et un test de palette `navigation.spec.ts` instable sous charge ; ce dernier **passe seul** (30 passed) et la suite UI rerelancée est verte (420 passed).

## 5. Divergences prompt ↔ spécification

La spécification 15-01 fait foi ; ces points méritent votre arbitrage :

1. **Extensions autorisées.** Le prompt liste `html, js, mjs, css, json, svg, png, jpg, jpeg, gif, webp, woff, woff2, map, txt` ; la spécification §5.6 autorise en plus `.avif`/`.ico` et refuse `.woff`, `.ttf`, `.map`. J'ai appliqué §5.6.
2. **Nombre de fichiers.** Prompt : « ≤ 200 » ; spécification §5.8 : 2 000. J'ai appliqué 2 000.
3. **Racine du quota.** Prompt : « sous la racine `ui/` du plugin » ; spécification §5.8 : « assets d'une vue » (racine `web.assets`). J'ai appliqué la spécification.
4. **`theme` dans l'ensemble des capacités.** Le prompt l'inclut ; la table §6.5 le classe en service de base (sans capacité). Son exemple §3.2 le déclare pourtant. Je l'accepte sans pouvoir additionnel.

Aucune divergence n'a nécessité de modification de `documentation/` ; les propositions documentaires restent celles de la section H produite par 15-01.

## 6. Critères d'acceptation

| # | Verdict | Preuve |
|---|---|---|
| 1 | **PASS** | Vue web déclarée au manifeste et enregistrée via le SDK (`test_web_view_registration_matches_the_manifest`) ; vue sans déclaration toujours déclarative (`test_declarative_view_is_unchanged`, `test_declarative_payload_is_unchanged`, `test_navigation_view_defaults_to_declarative`). |
| 2 | **PASS** | Refus à l'installation avec cause lisible : entrée manquante (`test_entry_is_required_when_renderer_is_web`), `web` sur vue déclarative, chemins `../`/absolus/`\`, extension interdite, capacité inconnue/dupliquée, `config.write` sans `config.read`, majeure 2, fichier d'entrée absent, symlink, quota, `__orbit__`. Refus à l'inscription : `test_renderer_mismatch_is_refused`, `test_entry_mismatch_is_refused`, `test_sdk_rejects_an_inconsistent_navigation_view`. Les causes sont exposées via `ManifestIssue` → `InstalledInvalidCause`. |
| 3 | **PASS** | `test_web_view_registration_matches_the_manifest` vérifie `renderer`/`web_entry` et l'absence de `ticket`, `token`, `assets`, `bridge`, `content` dans le payload ; `as_payload` ne transporte que des métadonnées. |
| 4 | **PASS** | Une seule définition (`BRIDGE_CAPABILITIES` dans `sdk/src/orbit/sdk/ui.py`) ; `core/src/orbit/core/ui/web.py` la ré-exporte ; le SDK, la validation du manifeste et le futur pont l'importent. |
| 5 | **PASS** | `ORBIT_UI_VERSION = "1.1.0"` avec `ORBIT_UI_MAJOR = 1` (MINOR additif), `UI_VERSION` SDK et `ui/src` alignés à 1.1.0, SDK 1.10.0 (`version.py`, `pyproject.toml`, `ORBIT_SDK_VERSION`, `uv.lock`) ; `test_ui_compatibility` (majeure incompatible refusée) toujours vert. |
| 6 | **PASS** | `git status` ne montre aucun fichier de `documentation/` ; aucun commit, push, stash, checkout ou reset exécuté. |
| 7 | **PASS** | 35 tests Python nouveaux + 4 tests UI nouveaux ; suite complète **1 697 passed** ; suite UI **420 passed** ; lint vert. |

## 7. Risques et limites

- **Pas encore de service** : la validation d'installation lit les fichiers par chemin ; la garantie anti-TOCTOU (ouverture par descripteur, `O_NOFOLLOW`) appartient à 15-03. Les liens durs hors racine restent un risque local documenté (spéc. §5.5).
- **Aucun runtime de pont ni iframe** : le mode web est déclarable et navigable en métadonnées, mais il n'affiche encore rien (15-04/15-05). Le Host ne doit pas tenter de le rendre avant 15-04.
- **Pas de session ni de ticket** : aucune route `web-session` ; rien de sensible n'est transporté.
- **Copie des constantes** : la liste blanche MIME et les quotas vivent dans `core/ui/web.py` pour 15-03 ; si 15-03 les déplace, garder l'import unique.
- **Compatibilité** : `apiVersion: 1` inchangé, champs additifs ; les quatre plugins existants (hello-world, github-connector, ci-monitor, note-keeper) n'ont pas été modifiés et la suite complète reste verte.
- **Versions** : les assertions de version des tests existants ont dû être mises à jour (1.10.0, 1.1.0) ; c'est le comportement attendu d'un bump MINOR.

## 8. Points à décider

1. Arbitrer les quatre divergences du §5 (extensions, quota de fichiers, racine du quota, place de `theme`).
2. Confirmer que `PluginView.renderer` peut rester optionnel côté UI (défaut déclaratif) plutôt que requis.
3. Décider si `examples/hello-world` reçoit une seconde vue web de démonstration dès maintenant ; 15-01 ne l'impose pas, je l'ai laissée au plugin de référence 15-11 pour ne pas modifier un plugin validé.
4. Valider que l'import différé de `KNOWN_STANDARD_ICONS` dans `UiBridge._resolve_icon` est acceptable comme rupture du cycle d'import (alternative : déplacer la constante dans un module neutre).

L'agent s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.
