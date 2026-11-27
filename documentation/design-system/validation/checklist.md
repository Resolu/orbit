# Checklist de validation des interfaces

Appliquer cette checklist à toute nouvelle interface, tout composant et toute Pull Request UI. Elle est conçue pour être exécutée par un agent de revue : chaque point est vérifiable objectivement. Un échec MUST = rejet. Un échec SHOULD = justification écrite dans la PR, sinon rejet.

## 1. Cohérence visuelle

| # | Vérification | Niveau | Réf. |
|---|---|---|---|
| V-01 | Aucune couleur hors tokens sémantiques (scan des valeurs hex/rgb en dur) | MUST | TOKEN-001 |
| V-02 | Aucune police/taille/poids hors échelle typographique | MUST | TYPO-SCALE-001 |
| V-03 | Tous les espacements ∈ échelle `space.*` (pas de 10/14/18/28/36 px) | MUST | SPACE-001/003 |
| V-04 | Rayons ∈ `radius.*` ; rayon interne ≤ rayon conteneur − padding | MUST | RADIUS-001 |
| V-05 | Composants issus du catalogue ; toute création justifiée en PR | MUST | COMP-USE-001 |
| V-06 | Un seul accent dominant par vue ; pas de double bouton primaire | MUST | COLOR-002 |
| V-07 | Pas d'ombre au niveau 1, bordure+ombre aux niveaux 2+ | MUST | SHADOW-001/002 |
| V-08 | Imbrication de surfaces ≤ 2 niveaux ; pas de carte dans une carte | MUST | SURF-001/002 |
| V-09 | Icônes Lucide uniquement, tailles standard, pas d'emoji | MUST | ICON-001/002/007 |

## 2. UX

| # | Vérification | Niveau | Réf. |
|---|---|---|---|
| V-10 | Hiérarchie visuelle : un seul `type.display`/`title.xl` par vue, sauts ≥ 2 niveaux | MUST | TYPO-004/005 |
| V-11 | Les 8 états d'interface sont implémentés (loading, empty, error, success, disabled, read-only, partial, offline) | MUST | UX-006 |
| V-12 | Toute action a un feedback ≤ 200 ms ; opérations async selon le pattern | MUST | UX-002, patterns/asynchronous-operations.md |
| V-13 | Opérations irréversibles confirmées avec nom de l'objet | MUST | UX-005 |
| V-14 | Contexte de navigation préservé (scroll, filtres, sélection) | MUST | UX-004 |
| V-15 | Aucune erreur technique brute ; erreurs exploitables + action de sortie | MUST | patterns/error-handling.md |
| V-16 | Aucune modale purement informative | MUST | UX-003 |
| V-17 | Raccourcis clavier déclarés pour les actions fréquentes | MUST | UX-007 |
| V-18 | Données partielles : affichage + indicateur, pas de masquage | MUST | UX-010 |

## 3. Technique

| # | Vérification | Niveau | Réf. |
|---|---|---|---|
| V-19 | Aucun style global ajouté hors Design System (pas de CSS global de plugin) | MUST | PLUGIN-ISO-001 |
| V-20 | Dimensions issues de `layout.*` (pas de hauteur de ligne/contrôle arbitraire) | MUST | SPACE-006 |
| V-21 | Vue validée en compact / regular / wide ; rien ne casse à 1024 px | MUST | LAYOUT-BP-001 |
| V-22 | Tableaux : colonnes primary/secondary, pas de scroll horizontal par défaut ; virtualisation si > 200 lignes | MUST | LAYOUT-BP-002, DATA-001 |
| V-23 | Animations : patrons nommés uniquement, ≤ 320 ms, propriétés animables limitées | MUST | ANIM-004/005/001 |
| V-24 | Z-index issus des couches nommées uniquement | MUST | LAYOUT-Z-001 |
| V-25 | Listes temps réel : seuls les nouveaux éléments s'animent ; rafraîchissement selon pattern | SHOULD | ANIM-011, patterns/data-density.md |

## 4. Accessibilité

| # | Vérification | Niveau | Réf. |
|---|---|---|---|
| V-26 | Contrastes ≥ 4.5:1 (texte) et 3:1 (indicateurs), exceptions §2.11 uniquement | MUST | A11Y-001/002 |
| V-27 | Navigation clavier complète, focus visible, focus trap sur modales, Escape en cascade | MUST | A11Y-004/005/006/007 |
| V-28 | Noms accessibles sur tous les contrôles ; Icon Buttons avec aria-label + tooltip | MUST | A11Y-009 |
| V-29 | aria-live sur les changements asynchrones ; alternative texte aux indicateurs animés | MUST | A11Y-010/011 |
| V-30 | prefers-reduced-motion pris en charge | MUST | A11Y-014 |
| V-31 | Labels visibles permanents ; erreurs liées aux champs (`aria-describedby`) | MUST | A11Y-017/018 |

## 5. Plugins

| # | Vérification | Niveau | Réf. |
|---|---|---|---|
| V-32 | Plugin consomme l'API de design d'Orbit (tokens, composants, services UI) ; aucune définition locale de couleur/typo/spacing | MUST | PLUGIN-001 |
| V-33 | Aucune duplication d'un Core Component ; réutilisation obligatoire | MUST | PLUGIN-002 |
| V-34 | Styles isolés (scoping) ; aucune fuite vers l'hôte | MUST | PLUGIN-ISO-001 |
| V-35 | États fonctionnels rendus via Status Indicator central | MUST | COLOR-STATE-001 |
| V-36 | Routes, entrées de navigation et raccourcis du plugin déclarés dans son manifeste | MUST | PLUGIN-NAV-001 |
| V-37 | Icônes du plugin déclarées et sans collision de sens | SHOULD | ICON-008 |

## 6. Procédure

1. L'agent de développement vérifie V-01 à V-37 avant de soumettre la PR.
2. L'agent de revue exécute la checklist indépendamment (lecture du diff + rendu si disponible).
3. Tout échec MUST bloque la fusion. Tout échec SHOULD exige une justification tracée (`Exception:` + règle + raison dans la description de PR).
4. Une dérogation récurrente (≥ 3 PRs) déclenche une révision de la règle, pas une dérogation silencieuse.
