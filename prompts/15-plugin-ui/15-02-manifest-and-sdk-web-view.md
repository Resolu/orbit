# PROMPT 15-02 — Manifeste et SDK : déclaration d'une vue web

| | |
|---|---|
| **Identifiant** | 15-02 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 59 / 68 |
| **Prérequis** | 15-01 VALIDATED · 03-02 VALIDATED · 02-01 VALIDATED |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : 35 tests Python + 4 tests UI rejoués, lint vert, suite complète agent 1 697 passed, UI 420 passed) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) : toute fonctionnalité métier est un plugin, et les plugins n'accèdent au Core que par le SDK (ARCH-002). L'UI Host ne rend aujourd'hui que des descriptifs déclaratifs `orbit.view/1` (DEC-T10, DEC-J02) : le plugin décrit, le Host rend.

La phase 15 ajoute, par décision du commanditaire (2026-12-18), un second mode : une vue peut être **web**, c'est-à-dire possédée par le plugin (assets HTML/CSS/JS) et montée par le Host dans une iframe sandboxée à origine opaque. Ce prompt établit la **déclaration** de ce mode : manifeste, modèle Core, UiBridge et surface SDK. Il ne sert pas encore les assets (15-03) ni ne rend l'iframe (15-04).

La spécification `prompts/reports/15-01-plugin-web-ui-spec.md` (VALIDATED) fait foi pour les noms exacts des champs, la version du pont et les limites : la lire intégralement avant d'agir. En cas de divergence entre ce prompt et la spécification validée, la spécification fait foi et la divergence est signalée dans le compte rendu.

## 2. Objectif

Permettre à un plugin de déclarer qu'une de ses vues est rendue en mode web, avec sa page d'entrée et les capacités du pont qu'elle demande, en respectant le manifeste (MANIFEST-001), le namespace de routes (CUI-313) et la compatibilité `orbit.ui` (PLUGIN-API-003). Rétrocompatible : une vue sans déclaration reste déclarative.

## 3. Prérequis à vérifier

- 15-01 VALIDATED : `prompts/reports/15-01-plugin-web-ui-spec.md` existe et spécifie les champs.
- 03-02 VALIDATED : `ctx.ui.register_view`, `UiBridge`, `NavigationView` existent (`sdk/src/orbit/sdk/ui.py`, `core/src/orbit/core/ui/bridge.py`).
- 02-01 VALIDATED : schéma du manifeste et contrôles à l'installation (`core/src/orbit/core/manifest/`).
- Le dépôt est propre (hors `next_step.md` non suivi).

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `prompts/reports/15-01-plugin-web-ui-spec.md` — **source de vérité des noms et contrats**.
- `documentation/architecture/05-plugin-manifest.md` §2–3 (section `ui`, MANIFEST-001).
- `documentation/architecture/07-plugin-sdk.md` §3.10.
- `documentation/ui/15-plugin-ui-integration.md` §1–2.
- `documentation/design-system/plugins/isolation.md`.
- `documentation/architecture/18-versioning-and-compatibility.md`.
- Code : `core/src/orbit/core/manifest/schema/orbit-plugin-manifest.schema.json`, `core/src/orbit/core/manifest/model.py`, `core/src/orbit/core/manifest/validation.py`, `core/src/orbit/core/ui/bridge.py`, `core/src/orbit/core/ui/version.py`, `sdk/src/orbit/sdk/ui.py`, `ui/src/types/navigation.ts`, `examples/hello-world/`, `plugins/github-connector/`.

## 5. Tâches à réaliser

### 5.1 Schéma du manifeste

1. Dans `ui.navigation[]`, ajouter (additif, rétrocompatible, `apiVersion: 1` inchangé) :
   - `renderer` : enum `["declarative", "web"]`, défaut `declarative` ;
   - `web` : objet fermé `{ assets?, entry, bridge?, bridge_version?, title? }`, requis si et seulement si `renderer = "web"` (contrainte `if/then`, pas de combinaison permissive), interdit sinon.
2. Champs exacts (contrat §3.2 de `prompts/reports/15-01-plugin-web-ui-spec.md`, qui fait foi) :
   - `assets` : racine des assets, relative au dossier du plugin, défaut `web`, segments `[A-Za-z0-9._-]+`, pas de `..`, `.`, `\\`, NUL, longueur ≤ 128 ;
   - `entry` : chemin relatif **sous** `assets`, suffixe `.html`, ≤ 1 Mio ;
   - `bridge` : tableau unique de **capacités** de l'enum fermé du §6.5 de la spécification (`theme`, `navigate`, `notify`, `dialogs`, `events`, `actions`, `api`, `config.read`, `config.write`, `clipboard`) ; `config.write` exige `config.read` ;
   - `bridge_version` : chaîne `"1"` par défaut (majeure du pont) ;
   - `title` : texte ≤ 120, nom accessible de l'iframe (défaut = `label`).
3. `additionalProperties: false` partout ; ne pas modifier les champs existants.

### 5.2 Modèle Python

5. Ajouter `WebViewDeclaration` (`assets: str = "web"`, `entry`, `bridge: tuple[str, ...] = ()`, `bridge_version: str = "1"`, `title: str | None = None`) et enrichir `NavigationItem` (`renderer: str = "declarative"`, `web: WebViewDeclaration | None = None`).
6. Mettre à jour `PluginManifest.from_dict` ; valider à la construction : `renderer = "web"` ⇔ `web is not None` ; une vue déclarative avec `web` est refusée.
7. Exposer une constante de l'ensemble des capacités du pont dans un module partagé (ex. `core/src/orbit/core/ui/web.py`), importable par la validation du manifeste, le SDK et le futur pont (15-04/15-05) : une seule source pour l'ensemble fermé.

### 5.3 Validation à l'installation et au chargement

8. `validation.py` (contrôles de 02-01) : pour chaque vue web,
   - `assets` et `entry` résolus sous la racine du plugin (`Path.resolve()` + `is_relative_to`), sans lien symbolique dans la racine ni sous elle ; `entry` sous `assets` ; interdiction d'un dossier de premier niveau `__orbit__` (namespace réservé au runtime) ;
   - le fichier existe et est un fichier régulier ;
   - l'ensemble des assets sous la racine `ui/` du plugin respecte le quota (constante partagée avec 15-03, ex. 20 Mio, nombre de fichiers ≤ 200) ;
   - les extensions sont dans la liste blanche de 15-03 (html, js, mjs, css, json, svg, png, jpg, jpeg, gif, webp, woff, woff2, map, txt) ;
   - chaque capacité `bridge` est connue et unique ; `config.write` sans `config.read` ou une capacité inconnue rend le plugin `InstalledInvalid` avec une cause lisible ; `bridge_version` incompatible majeure → refus ; avertissement si `entry` ne référence pas `__orbit__/bridge.js` exactement une fois.
9. Les vues déclaratives existantes restent valides sans modification (test de non-régression).

### 5.4 UiBridge et SDK

10. `UiBridge.register_view` : vérifier la cohérence manifeste ↔ inscription (`renderer`, `entry` identiques à la déclaration quand elle existe ; rien pour le rendu déclaratif) ; `RegisteredView.as_payload` transporte `renderer` et `web_entry` (le Host en a besoin pour choisir le composant), **jamais** le jeton ou un contenu d'asset.
11. `sdk/src/orbit/sdk/ui.py` : `NavigationView` gagne `renderer: str = "declarative"` et `web: WebView | None = None` (dataclass `WebView(assets, entry, bridge, bridge_version, title)`), avec validation (mêmes contraintes), et `UiAccess.register_view(..., renderer="declarative", web=None)`.
12. Versionner : `ORBIT_UI_VERSION` → **1.1.0** (MINOR, additif), `ORBIT_UI_MAJOR` reste 1 ; version SDK → **1.10.0** ; aligner `ORBIT_SDK_VERSION` et les constantes de version de l'UI si elles existent. Justifier dans le rapport.

### 5.5 Types UI

13. `ui/src/types/navigation.ts` (et les mocks/fixtures) : ajouter `renderer: 'declarative' | 'web'` et `webEntry?: string` au type `PluginView` ; adapter la navigation sans changer le comportement actuel (une vue sans `renderer` est déclarative). Le choix du composant de rendu est fait en 15-04.

## 6. Contraintes techniques

- `documentation/` reste intouchable (DEC-J05) ; les divergences vont en section H.
- Aucun code de plugin n'est importé par le Core ; ce prompt ne transporte que des métadonnées (SEC-006).
- Refus par défaut : une capacité de pont non déclarée ne sera jamais exposée (l'application est en 15-05, mais la validation de l'ensemble fermé est ici).
- Chemins : résolution et confinement obligatoires (`is_relative_to` après `resolve`), pas de comparaison de chaînes.
- Compatibilité : aucune régression pour les plugins existants (hello-world, github-connector, ci-monitor, note-keeper).
- Code typé, erreurs canoniques, logs utiles, pas de sur-ingénierie.

## 7. Fichiers et composants concernés

- `core/src/orbit/core/manifest/schema/orbit-plugin-manifest.schema.json`
- `core/src/orbit/core/manifest/model.py`, `validation.py`
- `core/src/orbit/core/ui/bridge.py`, `version.py`, nouveau `core/src/orbit/core/ui/web.py`
- `sdk/src/orbit/sdk/ui.py`, `sdk/src/orbit/sdk/version.py`
- `ui/src/types/navigation.ts` + fixtures
- Tests : `tests/unit/test_manifest_*.py`, `tests/unit/test_ui_bridge.py` (ou équivalents existants), `tests/unit/sdk/test_ui.py`, fixtures de plugins.
- `examples/hello-world/` peut recevoir une seconde vue web de démonstration si 15-01 le prévoit (sinon laisser au plugin de référence 15-11).

## 8. Tests attendus

Tests réels, exécutés :
- **Schéma/manifeste** : vue web valide ; `entry` manquant quand `renderer=web` (refus) ; `web` présent quand déclaratif (refus) ; chemin `../`, absolu, `\\`, extension interdite, capacité de pont inconnue, doublon, `config.write` sans `config.read` (refus avec cause) ; vue déclarative inchangée (ok).
- **Modèle/validation** : fichier d'entrée absent, lien symbolique sortant, quota dépassé (refus) ; résolution d'un chemin valide (ok).
- **UiBridge** : l'inscription web exige le manifeste correspondant ; le payload contient `renderer`/`web_entry` et rien de sensible ; une vue déclarative produit le payload actuel.
- **SDK** : `register_view` web appelle le provider avec les bons champs ; validation des mêmes erreurs côté SDK ; un plugin déclaratif n'est pas impacté.
- **Non-régression** : tests de manifeste, UiBridge et SDK existants verts.
- `scripts/run-tests.sh lint` vert (ruff, format, mypy) ; suite complète à la fin.

## 9. Critères d'acceptation

1. Une vue web se déclare au manifeste et s'enregistre via le SDK ; une vue sans déclaration reste déclarative.
2. Les champs invalides sont refusés à l'installation (cause lisible, état `InstalledInvalid`) et à l'inscription, jamais silencieusement ignorés.
3. Le payload de navigation transporte `renderer` et `web_entry`, et jamais un secret ou un contenu d'asset.
4. L'ensemble des capacités du pont a une source unique partagée.
5. Les versions sont bumpées et justifiées (orbit.ui 1.1.0, SDK 1.10.0) et la compatibilité majeure est vérifiée.
6. `documentation/` est intacte ; aucun commit n'est fait.
7. Tous les tests nouveaux et de non-régression passent (résultats exacts dans le rapport).

## 10. Validation humaine

L'agent produit `prompts/reports/15-02-manifest-web-view-report.md` (statut proposé, résumé, fichiers, décisions, tests exacts, AC PASS/FAIL/PARTIAL avec preuve, risques, points à décider). L'orchestrateur relit et rejoue les tests avant de valider. L'agent s'arrête ensuite : aucun prompt ultérieur sans validation.

## 11. Ne pas modifier

- `documentation/` (toute divergence va en section H du rapport des corrections).
- `next_step.md`.
- `prompts/README.md`, les prompts déjà validés, `prompts/reports/decisions-journal.md`.
- Le contrat `orbit.view/1` (ce prompt ne touche pas au descriptif déclaratif).
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables : schéma et modèle étendus, validation d'installation, UiBridge et SDK, types UI, tests, rapport `15-02-manifest-web-view-report.md`.

Points de vigilance :
- ne pas confondre « renderer web » et « assets servis » : ici on ne sert encore rien, on déclare ;
- l'ajout doit être strictement additif (plugins existants inchangés) ;
- valider la cohérence manifeste ↔ `register_view` (MANIFEST-001) plutôt que de faire confiance au plugin ;
- ne jamais exposer la liste des capacités du pont dans un payload public si la spécification 15-01 la juge sensible (suivre la spec).
