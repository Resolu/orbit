# Plugins — Intégration au Design System

## 1. Principe fondamental

**Orbit possède le Design System. Les plugins le consomment.**

Un plugin ne doit jamais donner l'impression d'être une application étrangère intégrée. Sauf besoin métier documenté (voir §4), une interface de plugin est indiscernable d'une interface native.

- **PLUGIN-001 (MUST)** — Un plugin ne définit jamais : palette, typographies, espacements, rayons, ombres, composants communs, conventions UX. Il consomme les tokens sémantiques et les composants d'Orbit exclusivement.
- **PLUGIN-002 (MUST)** — Un plugin n'implémente pas un composant déjà présent dans le catalogue. Si un composant manque, il est demandé en évolution du Design System (process §5), pas recréé localement.
- **PLUGIN-003 (MUST)** — Un plugin peut créer des composants spécifiques à son domaine (ex. un graphe de workflow), construits à partir des fondations (tokens + primitives du DS).

## 2. Architecture à cinq niveaux

| Niveau | Contenu | Propriétaire | Peut être consommé par |
|---|---|---|---|
| 1. Design Tokens | `tokens.json`, variables CSS `--orbit-*` | Orbit (core) | Tout le monde |
| 2. Core Components | Catalogue de composants/* | Orbit (core) | Orbit + plugins |
| 3. Shared Components | Composants transverses non génériques mais mutualisés (ex. Ref Display, Consumer Access List, Request Card — `components/shared.md`), promus depuis les plugins | Orbit (revue des plugins) | Orbit + plugins |
| 4. Plugin Components | Composants spécifiques à un domaine de plugin | Plugin | Le plugin seul |
| 5. Plugin Layouts | Agencements de vues du plugin, construits sur les patterns/layouts d'Orbit | Plugin | Le plugin seul |

Règles de montée : un Plugin Component utilisé par ≥ 2 plugins ou par le core est candidat à la promotion en Shared Component (revue design + core). Un Shared Component respecte les mêmes exigences qu'un Core Component (états, a11y, tokens).

- **PLUGIN-ARCH-001 (MUST)** — Un Plugin Component n'importe pas un autre Plugin Component d'un plugin tiers. Le partage passe obligatoirement par le niveau 3.
- **PLUGIN-ARCH-002 (MUST)** — Un plugin accède au niveau 1 et 2 uniquement via l'API de design (plugins/component-api.md), jamais enimportant les feuilles de style du core directement.

## 3. Cycle de vie d'une interface de plugin

1. Le plugin déclare ses vues dans son manifeste : routes, entrées de navigation (icône Lucide + libellé), raccourcis, permissions UI.
2. Le plugin construit ses vues avec Core Components + ses Plugin Components.
3. Le plugin déclare ses exceptions éventuelles (voir §4) au moment de la PR.
4. La PR est validée par `validation/checklist.md` (section Plugins, V-32 à V-37).

- **PLUGIN-NAV-001 (MUST)** — Toutes les entrées de navigation d'un plugin passent par le système de navigation d'Orbit (navigation enregistrée), jamais par des mécanismes propres (historique maison, ancres globales).
- **PLUGIN-NAV-002 (MUST)** — Un plugin obtient une section de navigation secondaire si son domaine a ≥ 3 vues ; sinon ses vues sont regroupées en tabs dans une vue unique. Décision par défaut, dérogation documentée.

## 4. Besoins visuels particuliers

Certains domaines ont des besoins réels hors catalogue : graphes de workflow, timelines gantt, diff de code, visualisations de logs avancées.

Procédure obligatoire :
1. Vérifier qu'aucun composant existant ne couvre le besoin (core puis shared).
2. Construire le Plugin Component avec les fondations (tokens, densités, typographie, a11y).
3. Documenter l'exception dans le plugin : `Exception: <règle> — <raison> — <portée>`.
4. La dérogation est revue en PR (V-32) et réévaluée à chaque version majeure du plugin.

- **PLUGIN-EXC-001 (MUST)** — Toute exception est explicite, tracée dans le code du plugin (`Exception:`) et réfère à la règle contournée. Une exception non documentée est un défaut bloquant.
- **PLUGIN-EXC-002 (SHOULD)** — Une exception est locale au composant qui la justifie ; elle ne devient jamais une feuille de style générale du plugin.

## 5. Contribution au Design System

- Un besoin récurrent de composant fait l'objet d'une proposition au core (issue de type `design-system`), avec les cas d'usage concrets du plugin.
- Le core décide : rejet (le composant reste local), promotion Shared, ou intégration Core.
- **PLUGIN-CONTRIB-001 (SHOULD)** — Un plugin n'attend pas la promotion pour livrer : il livre avec son Plugin Component, puis migre quand la promotion est effective.

## 6. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| PLUGIN-001 | Interdiction de redéfinir les fondations | MUST |
| PLUGIN-002 | Pas de duplication de composant | MUST |
| PLUGIN-003 | Composants de domaine autorisés sur fondations | MUST |
| PLUGIN-ARCH-001 | Pas d'import inter-plugins | MUST |
| PLUGIN-ARCH-002 | Accès via API de design uniquement | MUST |
| PLUGIN-NAV-001 | Navigation via le système d'Orbit | MUST |
| PLUGIN-NAV-002 | Section de navigation à partir de 3 vues | MUST |
| PLUGIN-EXC-001 | Exceptions tracées | MUST |
| PLUGIN-EXC-002 | Exceptions locales | SHOULD |
| PLUGIN-CONTRIB-001 | Livrer puis migrer | SHOULD |
