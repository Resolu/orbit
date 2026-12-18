# PROMPT 04-01 — Socle de l'UI Host : scaffolding, tokens et cadre global

| | |
|---|---|
| **Identifiant** | 04-01 |
| **Phase** | 04 — Core UI |
| **Ordre** | 21 / 51 |
| **Prérequis** | 03-02 VALIDATED · décisions de `prompts/reports/decisions-journal.md` disponibles (OQ-02 framework frontend : **tranchée — Vue 3 + TypeScript + Vite**, `DEC-T01` dans `documentation/technology/10-technology-decisions.md`) |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) dont l'UI est un **Developer Control Center** : thème Dark Hybrid graphite/bleu nuit, densité maîtrisée, design system prescriptif (`TOKEN-*`, `COMP-*`, `PLUGIN-*`, checklist V-01..V-37). Le Core UI est composé d'un **UI Host** (application) et, côté Core, du UiBridge (03-02) qui tient le registre des vues des plugins — l'UI Host n'interprète jamais leur contenu (CUI-002/CUI-1502). Le framework frontend du UI Host est **tranché : Vue 3 + TypeScript + Vite** (OQ-02, décision `DEC-T01` de `documentation/technology/10-technology-decisions.md`, reportée dans le journal d'architecture) : ce prompt l'applique, il ne le re-décide pas.

## 2. Objectif

Créer l'application **UI Host** dans `ui/` sur Vue 3 + TypeScript + Vite (DEC-T01) : pipeline de build, implémentation des tokens (`tokens.json` → variables CSS `--orbit-*`), cadre global LAYOUT-010 (header 48 px, sidebar 240/56, zone de contenu, scroll indépendant), bandeaux transverses, base accessibilité et invite sous 1024 px — le socle sur lequel 04-02 (composants) et 04-03 (navigation) construisent.

## 3. Prérequis à vérifier

- **03-02 VALIDATED** (l'UI Host consommera les événements de navigation du UiBridge — l'implémentation en est reportée à 04-03/04-07).
- **Décisions disponibles** : OQ-02 (framework frontend) est **tranchée — Vue 3 + TypeScript + Vite** (`DEC-T01`, `documentation/technology/10-technology-decisions.md` et journal d'architecture) ; vérifier `prompts/reports/decisions-journal.md` pour UI-OQ-01 (thème) et UI-OQ-03 (sous 1024 px) au moment de l'exécution.
- Le Core de 01-02 répond sur `/api/core/health` (utile au bandeau d'état, pas au périmètre de ce prompt).

## 4. Documents à consulter

1. `documentation/design-system/README.md` — §1 (identité), §2 (10 règles absolues), §6 (registre central des règles).
2. `documentation/design-system/tokens/tokens.json` et `documentation/design-system/tokens/README.md` — source machine des tokens, architecture deux couches (primitives/sémantique), thème Dark Hybrid (TOKEN-003/004), densités, tokens de layout (§9–§11) et contrastes (§2.11).
3. `documentation/design-system/foundations/*` — couleurs, typographie, espacements, surfaces, bordures, ombres, icônes, animations.
4. `documentation/design-system/patterns/layouts.md` — LAYOUT-010 à LAYOUT-018 (cadre, side panels, régimes de largeur, scroll).
5. `documentation/ui/02-global-layout.md` — intégralement (anatomie du cadre, header, bandeaux transverses §2.1, comportements transverses §5, CUI-201..210).
6. `documentation/ui/18-responsive-and-accessibility.md` — régimes de largeur, CUI-1801..1811 (landmarks, focus, reduced-motion, contrastes).
7. `documentation/design-system/validation/checklist.md` — V-01..V-37 (points applicables à ce socle).
8. `prompts/reports/decisions-journal.md` — entrées OQ-02 (tranchée : `DEC-T01`, voir aussi `documentation/technology/10-technology-decisions.md`), UI-OQ-01, UI-OQ-03, et toute décision impactant l'UI Host.

## 5. Tâches à réaliser

1. **Scaffolding de l'application** dans `ui/` : projet frontend **Vue 3 + TypeScript + Vite** (DEC-T01 ; outil de build Vite, structure de dossiers, lint/format, tests selon les conventions de 01-1 appliquées au frontend), servi en développement avec un proxy vers l'API du Core.
2. **Implémentation des tokens** : lecture de `design-system/tokens/tokens.json` comme source machine et génération des variables CSS `--orbit-*` (TOKEN-003) — deux couches primitives/sémantiques, seule la couche sémantique consommable par les composants (TOKEN-001) ; thème Dark Hybrid par défaut, substituable sans renommage (TOKEN-004, UI-OQ-01 : aucun sélecteur de thème en v1) ; les trois densités (compact/default/comfortable, SPACE-006, LAYOUT-014) définies au niveau des tokens.
3. **Cadre global LAYOUT-010** : shell structurel non substituable — header global 48 px (`layout.header.height`, jamais scrollant), sidebar 240/56 px (`layout.sidebar.width.*`), zone de contenu. **Scroll indépendant par zone** (LAYOUT-017) : le shell ne scrolle jamais, seul le contenu interne des zones le fait ; masques de fondu de continuation (COLOR-005). Densité et état de sidebar persistés par vue (LAYOUT-014).
4. **Header global** selon UI 02 §2 : gauche (breadcrumb/titre — slot branché en 04-03), droite : déclencheur « Search ⌘K » (SEARCH-001 — commande branchée en 04-03), **indicateur d'état du système** toujours visible même en chargement initial (`unknown` + libellé, CUI-202, AGENT-002), slots activité/notifications (rendus en phases suivantes). ≤ 7 contrôles, aucune action destructive (CUI-201).
5. **Bandeaux transverses** (UI 02 §2.1) : une seule bande à la fois sous le header — bandeau **offline** (ERR-004 : `color.feedback.warning.*`, icône `wifi-off`, actions distantes désactivées avec tooltip, cache consultable) et bandeau **démarrage** (« Orbit est démarré — N plugins en cours d'activation », disparition sans animation globale, DASH-008).
6. **Base accessibilité** : landmarks (`navigation`, `main`, `status`, CUI-1807/A11Y-012), focus ring visible `color.border.focus` 2 px jamais supprimé (A11Y-004), `prefers-reduced-motion` pris en charge sur toutes les animations (A11Y-014, ANIM-002), contrastes vérifiés contre tokens README §2.11 (A11Y-001/002, CUI-1809).
7. **Les 8 états d'interface** au niveau du shell (EMPTY-001, UX-006) : loading (skeletons de structure prévisible, EMPTY-002), empty, error, success, disabled, read-only, partial, offline — au minimum les mécanismes shell-level (chargement initial, offline, erreur de communication).
8. **Invite sous 1024 × 720** (LAYOUT-018, UI-OQ-03) : écran d'invite d'agrandissement au lieu d'un rendu cassé.
9. **Régimes de largeur** : styles des trois régimes compact (< 1280) / regular / wide (≥ 1920) au niveau du shell — sidebar collapsée par défaut en compact avec tooltips (LAYOUT-015, SIDEBAR-005), aucun élément du shell visible dans un seul régime (LAYOUT-BP-001, CUI-1801).
10. **Icônes** : intégration Lucide avec les quatre tailles standard (ICON-001/002) et le dictionnaire/déclaration pour les usages à venir (ICON-008).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** (design system inclus) ; toute correction nécessaire est proposée à la validation humaine.
- Si le framework tranché (Vue 3 + TS + Vite, DEC-T01) se révèle inadéquat : ne pas changer seul — expliquer, identifier les conséquences, proposer la correction au commanditaire (décision DEC-T01).
- Toute modification imprévue d'un composant des phases précédentes (03-02 notamment) : expliquer, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques.
- Règles : TOKEN-001..005, TYPO-SCALE-001, SPACE-001/003/006, RADIUS-001, SHADOW-001/002, LAYOUT-010..018, LAYOUT-BP-001/002, LAYOUT-Z-001, ANIM-001/002/004/005, ICON-001..008, A11Y-001..014, UX-006, CUI-201/202/204/205, EMPTY-001..008, V-01..V-09 et V-19..V-31 (points applicables au socle).
- I18N-001 : les chaînes de l'UI Host sont externalisées, anglais de référence, dès ce prompt.
- Le UI Host ne modifie jamais le DOM des vues de plugins ni ne redéfinit `--orbit-*` côté plugin (les règles PLUGIN-ISO s'appliqueront en 04-07).

## 7. Fichiers et composants concernés

- Créés : application `ui/` (scaffolding, pipeline de build, structure de dossiers), module de tokens (`tokens.json` → `--orbit-*`), composants de shell (AppShell, Header, bandeaux, invite < 1024 px), thème Dark Hybrid, base a11y.
- Non créés : catalogue de composants (04-02), navigation/recherche (04-03), pages (04-05/04-06/04-07).
- Aucune modification du backend Python hormis, si nécessaire, la configuration de servibilité de `ui/` en développement (à justifier dans le compte rendu).

## 8. Tests attendus

- **Unitaires** : génération des variables CSS depuis `tokens.json` (complétude : chaque token du JSON est exposé ; cas d'échec : token manquant → échec de build) ; persistance LAYOUT-014 (densité, état sidebar) sauvegardée et restaurée.
- **Composants shell** : le header respecte ≤ 7 contrôles ; l'indicateur d'état affiche `unknown` tant que le premier relevé n'est pas reçu (CUI-202 — cas d'échec) ; un seul bandeau à la fois (priorité offline > démarrage) ; le shell ne scrolle jamais (LAYOUT-017 — test de non-scroll de page).
- **Responsive** : les trois régimes rendent le shell complet ; à < 1024 px l'invite d'agrandissement remplace le rendu (et non un layout cassé) ; sidebar collapsée par défaut en compact.
- **A11y** : landmarks présents, focus visible tabulable sur tous les contrôles du shell, `prefers-reduced-motion` désactive les animations (test avec émulation du media query) ; contrastes des tokens ≥ 4.5:1 texte / 3:1 indicateurs (A11Y-001/002).
- **Échecs à couvrir** : perte de connexion avec le Core (bandeau offline + état offline du shell) ; données de santé invalides (état `unknown`, jamais de crash) ; tokens.json altéré (échec explicite au build).

## 9. Critères d'acceptation

1. L'application UI Host démarre dans `ui/` sur le framework tranché en 00-02 et affiche le cadre LAYOUT-010 (header 48 px, sidebar 240/56, zone de contenu).
2. Toutes les valeurs visuelles du shell passent par des tokens sémantiques `--orbit-*` générés depuis `tokens.json` (aucune valeur brute — V-01 vérifiable par scan).
3. Le scroll est indépendant par zone ; le shell ne scrolle jamais.
4. Bandeaux offline et démarrage conformes à UI 02 §2.1, un seul à la fois.
5. Landmarks, focus visible, reduced-motion et les 8 états d'interface sont implémentés au niveau du shell.
6. L'invite d'agrandissement s'affiche sous 1024 × 720.
7. Les points V-01..V-37 applicables au socle sont vérifiés et documentés dans le compte rendu (avec justification pour tout SHOULD non respecté).
8. Aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés, framework utilisé (référence à la décision du journal), tests et résultats, critères validés avec preuve (captures ou rendu), résultat de la checklist V-* applicables, risques, décisions à arbitrer.

- **VALIDATED** : socle conforme, tokens complets, cadre et a11y vérifiés, checklist applicable verte.
- **PARTIAL** : par exemple bandeaux incomplets — restes listés.
- **BLOCKED** : décision OQ-02 (`DEC-T01`) introuvable ou contredite dans les journaux, ou prérequis manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement — y compris `tokens.json`, qui est lu, jamais modifié) ; `prompts/` (hors rapports produits).
- Les composants du Core Python hors servibilité dev justifiée ; le UiBridge et le SDK (phases 03).
- Les décisions VALIDATED et les choix tranchés en 00-02 (framework, thème, responsive).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- `tokens.json` fait foi : tout écart entre le JSON et les variables CSS est un défaut (TOKEN-003) ; automatiser la vérification de synchronisation plutôt que de la faire à la main.
- Ne pas installer de librairie de composants tierce « pour aller plus vite » : le catalogue est celui du design system, implémenté en 04-02 (COMP-USE-001, CUI-1601).
- Le header de 04-01 ne doit pas pré-implémenter la recherche : poser le slot, brancher en 04-03.
- La persistance LAYOUT-014 sera réutilisée par 04-03 (onglet actif, filtres, scroll) : concevoir le stockage des préférences comme un service réutilisable, pas un ad hoc du header.
- Ne pas traiter le régime compact comme un simple rétrécissement : LAYOUT-015 impose des adaptations structurelles (sidebar collapsée, tooltips), testées explicitement.
