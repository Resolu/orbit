# Procédure de validation manuelle — Vertical slice (Prompt 04-08)

**Produit par** : prompt 04-08 · **Date** : 2026-12-03 · **Statut** : à exécuter par le validateur humain

Cette procédure couvre **ce que l'E2E automatisé ne prouve pas** : la lecture
humaine des écrans (cohérence visuelle, libellés, confort), les manipulations
interactive du navigateur et les vérifications qui demandent un jugement
(validateur). Chaque point donne : l'**action**, le **résultat attendu**, le
**point de contrôle** (preuve à cocher).

## 0. Préparation (une seule fois)

| # | Action | Résultat attendu |
|---|---|---|
| 0.1 | Depuis la racine du dépôt : `make demo-slice` | La commande s'exécute sans erreur et se termine par « Parcours de référence : OK — les 8 étapes sont passées. » Elle démarre un vrai Core sur un `ORBIT_HOME` temporaire, lance le serveur dev Vite de l'UI, pilote un Chromium réel, puis arrête tout proprement. Le chemin du home temporaire est affiché en fin d'exécution. |
| 0.2 | Lancer la démonstration **interactive longue** : `uv run python scripts/demo_vertical_slice.py` n'est pas interactive ; pour la validation manuelle, démarrer un environnement persistant (voir §1 étape 1) | Le validateur dispose d'un Core et d'une UI ouverts dans son navigateur. |

Commande d'environnement persistant (à copier-coller depuis la racine) :

```bash
uv run python - <<'PY'
import importlib.util, socket, subprocess, sys, time
from pathlib import Path
spec = importlib.util.spec_from_file_location("h", "tests/e2e/slice_harness.py")
h = importlib.util.module_from_spec(spec); spec.loader.exec_module(h)
home, plugins = h.make_slice_home(Path("./.slice-demo").resolve())
env = h.SliceEnvironment(home, plugins)
env.core.start()
env.core.wait_plugin_state("hello-world", ("active",), timeout=60)
env.core.publish_hello_descriptor()
env.vite.start()
print("CORE:", env.core.base_url)
print("UI:  ", env.vite.url)
print("TOKEN FILE:", (home / "state" / "loopback-token"))
import atexit; atexit.register(env.down)
import signal; signal.pause()
PY
```

> Note : l'UI de développement envoie automatiquement le jeton loopback via le
> proxy Vite (écart corrigé n° 1 du compte rendu) ; aucun réglage manuel n'est
> nécessaire. Arrêt : Ctrl+C (le Core et Vite sont arrêtés proprement).

## 1. Parcours de référence — étapes 1 à 4

Ouvrir l'URL UI imprimée à l'étape 0.2 dans Chromium ou Firefox.

| # | Étape | Action | Résultat attendu | Point de contrôle |
|---|---|---|---|---|
| 1.1 | Démarrage | Ouvrir `<UI>/dashboard` | Le shell complet s'affiche : header global, sidebar (sections GENERAL / ECOSYSTEM / ACCESS / SYSTEM / PLUGINS / SETTINGS), zone de contenu ; le bandeau d'état indique « Up to date » ; aucune erreur console. | ☐ |
| 1.2 | Démarrage (API) | `curl -H "Authorization: Bearer $(cat <home>/state/loopback-token)" <CORE>/api/core/health` | JSON `"status":"running"`, 13 composants `running`, `plugin_total ≥ 1`. | ☐ |
| 1.3 | Découverte | Sidebar → PLUGINS | La section PLUGINS est présente avec l'entrée « Hello World ». | ☐ |
| 1.4 | Découverte (registre) | `<CORE>/api/core/plugins` (avec jeton) | `hello-world` apparaît avec `state:"active"`. | ☐ |
| 1.5 | Chargement | Page plugins → détail « Hello World » | État Active, onglet Overview avec zone Données (`data_dir_exists: true`, taille > 0 — données écrites au Start). | ☐ |
| 1.6 | Intégration UI | Ctrl+K → taper « Hello » | La palette propose « Hello World » (index de recherche CUI-308) ; Entrée ou clic ouvre la page du plugin. | ☐ |
| 1.7 | Page visible | Lire la page ouverte | Rendu du descriptif : titre « Hello World », indicateur d'état « Running », « Hello from Orbit! », « Activations 1 » ; aucune zone d'erreur ; le contenu vit dans un Shadow DOM (isolé du shell). | ☐ |
| 1.8 | Intégration UI (deep link) | Coller directement `<UI>/plugins/hello-world/main` dans la barre d'adresse | La page s'ouvre à l'identique (deep link résolu). | ☐ |

## 2. Désactivation, retrait en direct, réactivation

| # | Étape | Action | Résultat attendu | Point de contrôle |
|---|---|---|---|---|
| 2.1 | Retrait en direct | Rester sur la page du plugin ; dans un second terminal : `curl -X POST -H "Authorization: Bearer $(cat …loopback-token)" <CORE>/api/core/plugins/hello-world/deactivate` | **Sans recharger la page** : le contenu du plugin est remplacé par le bandeau « Hello World was deactivated… » + écran « … is disabled » avec actions « Back to plugins » / « Check the plugin » ; le shell reste interactif (CUI-1505). | ☐ |
| 2.2 | CUI-504 | Observer la sidebar et rouvrir Ctrl+K | « Hello World » a disparu de la sidebar ET de l'index de palette, en direct. | ☐ |
| 2.3 | Écran de remplacement (route directe) | Recharger `<UI>/plugins/hello-world/main` | Écran de remplacement (bandeau + écran « is disabled »), **pas** « Page not found » (UI 15 §5). | ☐ |
| 2.4 | Détail d'un plugin désactivé | Aller sur `<UI>/plugins/hello-world` | La page de détail reste consultable : état Disabled, zone Données toujours affichée (LC-008), actions « Activate » proposée. | ☐ |
| 2.5 | Réactivation | Détail → menu « More actions » → Activate | État revient Active ; la page réapparaît dans la sidebar et la palette ; l'entrée de menuActivate est passée par un état de transition visible (activating). | ☐ |

## 3. Redémarrage — LC-007 / LC-008

| # | Étape | Action | Résultat attendu | Point de contrôle |
|---|---|---|---|---|
| 3.1 | Désactivation persistée | Désactiver le plugin (détail → Deactivate), puis arrêter le Core (Ctrl+C du terminal Core si lancé via la procédure §0.2 — sinon `pkill -f "orbit.core.cli start"`), puis redémarrer Core **et** relancer la procédure §0.2 | Après redémarrage **réel du processus** : `hello-world` est `Disabled` — il n'est PAS rechargé automatiquement alors que son dossier est toujours présent (LC-007). | ☐ |
| 3.2 | Données conservées | Détail du plugin → zone Données | `data_dir_exists: true`, taille > 0 inchangée (LC-008). | ☐ |
| 3.3 | Aucune vue fantôme | Dashboard après redémarrage | La sidebar ne contient pas « Hello World » ; `GET /api/core/navigation` renvoie `views: []`, `plugins: {"hello-world":"disabled"}`. | ☐ |
| 3.4 | Activation ≠ installation | Détail → Activate | Le plugin repasse Active ; ses données sont ré-associées (taille inchangée) ; sa page réapparaît. | ☐ |

## 4. Perte du Core API (bandeau offline)

| # | Étape | Action | Résultat attendu | Point de contrôle |
|---|---|---|---|---|
| 4.1 | Perte | Arrêter le Core (processus), puis recharger la page UI | Bandeau transverse « Offline — showing cached data » visible en haut ; la navigation (données en cache) reste consultable ; pas d'écran blanc. | ☐ |
| 4.2 | Reprise | Redémarrer le Core, recharger la page | Le bandeau offline a disparu, « Up to date » revient. | ☐ |

## 5. Cas d'échec automatisés (rappel — couverts par `tests/e2e/test_vertical_slice_failures.py`)

Ces quatre cas sont **automatisés** ; le validateur peut les relancer par :

```bash
uv run pytest tests/e2e/test_vertical_slice_failures.py -q
```

- redémarrage pendant que le plugin est `Disabled` → aucun auto-start (LC-007) ;
- désinstallation puis réactivation du dossier → reconstruction propre, données conservées (LC-008) ;
- perte du Core API → bandeau offline puis reprise ;
- `on_stop` lent (plugin `slow-stop` généré par le test, override `stop_timeout_seconds = 1.0`) → timeout, arrêt forcé journalisé, état stable, Core sain, réactivation possible (LC-003).

## 6. Checklist V-01..V-37 — points à confirmer à l'œil sur les écrans de la slice

Les écrans à parcourir : Dashboard, Plugins (liste), Plugin (détail), page du
plugin (hello-world), palette de commandes, écran de remplacement, Not found
(`<UI>/does-not-exist`). Les points marqués « (auto) » sont déjà vérifiés par
les suites automatisées (références dans le compte rendu §7) ; le validateur
confirme visuellement les autres.

| Point | À confirmer visuellement | Écran(s) |
|---|---|---|
| V-01 (MUST) | Aucune couleur hors tokens | tous |
| V-02 (MUST) | Typographie conforme à l'échelle | tous |
| V-03 (MUST) | Espacements réguliers (échelle space.*) | tous |
| V-04 (MUST) | Rayons cohérents | tous |
| V-05 (MUST) | Composants du catalogue uniquement | tous |
| V-06 (MUST) | Un seul accent par vue, pas de double bouton primaire | détail plugin, page plugin |
| V-07 (MUST) | Ombres/bordures selon le niveau de surface | tous |
| V-08 (MUST) | Pas de carte dans une carte | détail plugin |
| V-09 (MUST) | Icônes Lucide uniquement, pas d'emoji | tous |
| V-10 (MUST) | Hiérarchie typographique (un seul display par vue) | dashboard, page plugin |
| V-11 (MUST) | États loading/empty/error/offline présents | détail, dashboard, offline (§4.1) |
| V-12 (MUST) | Feedback ≤ 200 ms des actions (activate/deactivate) | détail plugin |
| V-13 (MUST) | Confirmations avec nom de l'objet (Uninstall saisit l'id) | détail plugin |
| V-14 (MUST) | Contexte de navigation préservé (retour depuis palette) | tous |
| V-15 (MUST) | Aucune erreur technique brute | page plugin désactivée, Not found |
| V-16 (MUST) | Pas de modale purement informative | tous |
| V-17 (MUST) | Raccourcis clavier déclarés (Ctrl+K, `?`) | tous |
| V-18 (MUST) | Données partielles affichées avec indicateur | dashboard (feed) |
| V-19 (MUST) | Aucun style global ajouté hors DS (auto : isolation.spec) | page plugin |
| V-20 (MUST) | Dimensions issues de layout.* | tous |
| V-21 (MUST) | Compact/regular/wide — rien ne casse à 1024 px | redimensionner la fenêtre |
| V-22 (MUST) | Tableaux : pas de scroll horizontal par défaut | liste plugins |
| V-23 (MUST) | Animations ≤ 320 ms, propriétés animables | palette, sidebar |
| V-24 (MUST) | Superpositions via couches nommées (palette, toasts) | palette |
| V-25 (SHOULD) | Listes temps réel : seuls les nouveaux éléments s'animent | dashboard (live feed) |
| V-26 (MUST) | Contrastes ≥ 4.5:1 / 3:1 (auto : a11y.spec) | tous |
| V-27 (MUST) | Navigation clavier complète, focus visible, Escape en cascade | palette, menus |
| V-28 (MUST) | Noms accessibles sur tous les contrôles (auto : a11y.spec + landmarks) | tous |
| V-29 (MUST) | aria-live sur changements asynchrones | bandeau retrait en direct (2.1), dashboard |
| V-30 (MUST) | prefers-reduced-motion respecté (auto : a11y.spec) | tous |
| V-31 (MUST) | Labels visibles permanents | dialogue d'installation |
| V-32 (MUST) | Le plugin consomme l'API de design d'Orbit (rendu déclaratif Host) | page plugin |
| V-33 (MUST) | Aucune duplication de Core Component | page plugin |
| V-34 (MUST) | Styles isolés — aucune fuite vers l'hôte (auto : isolation.spec) | page plugin |
| V-35 (MUST) | États rendus via Status Indicator | page plugin (indicateur Running) |
| V-36 (MUST) | Route/navigation déclarées dans le manifeste | page plugin |
| V-37 (SHOULD) | Icône `bot` déclarée, pas de collision de sens | sidebar, palette |

**V-25 (SHOULD, justification)** : le live feed du dashboard anime uniquement
les nouveaux éléments (implémentation 04-05, test `dashboard.spec.ts`) ; la
revalidation visuelle est demandée au validateur. **V-37 (SHOULD, justification)** :
l'icône `bot` est déclarée dans le manifeste hello-world et résolue contre le
dictionnaire Lucide (V-09) ; aucune autre icône de sens équivalent n'existe
dans la slice.

## 7. Résultat de la validation

Le validateur complète :

- Étapes §1 (démarrage → page visible) : ☐ conforme · ☐ écarts : ……………
- Étapes §2 (retrait en direct, écran de remplacement) : ☐ conforme · ☐ écarts : ……………
- Étapes §3 (LC-007 / LC-008) : ☐ conforme · ☐ écarts : ……………
- Étapes §4 (offline) : ☐ conforme · ☐ écarts : ……………
- Checklist §6 (V-01..V-37) : ☐ verte · ☐ SHOULD justifiés · ☐ MUST en échec : ……………

Décision attendue : VALIDATED (jalon de sortie de phase 04) / écarts à traiter.
