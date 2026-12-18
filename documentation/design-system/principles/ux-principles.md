# Principes UX

Utilisateurs : développeurs et profils techniques, sessions longues, forte sollicitation parallèle (agents, builds, PRs, tickets). Objectif : productivité et faible charge cognitive.

- **UX-001 (MUST)** — Toute action fréquentée (≥ 1 fois par session) est accessible en ≤ 2 interactions depuis n'importe quelle vue : navigation directe, recherche globale, ou raccourci clavier.
- **UX-002 (MUST)** — Feedback immédiat : toute action déclenche un retour visuel en ≤ 200 ms (ID canonique ; ANIM-006 est un renvoi vers cette règle). Les opérations asynchrones suivent patterns/asynchronous-operations.md.
- **UX-003 (MUST)** — Aucune interruption modale pour informer. Les dialogues modaux sont réservés aux décisions (confirmation, choix bloquant) et aux erreurs bloquantes. L'information passe par toast, badge ou panneau.
- **UX-004 (MUST)** — Le contexte de navigation est préservé : revenir sur une vue restaure le scroll, la sélection, les filtres et les tabs actifs (persistance en session, voir patterns/layouts.md).
- **UX-005 (MUST)** — Les opérations irréversibles (supprimer un agent, annuler un déploiement, réinitialiser une config) exigent une Confirmation Dialog explicite avec le nom de l'objet en question et le verbe exact de l'action. Voir components/feedback.md.
- **UX-006 (MUST)** — Tout écran prévoit explicitement les huit états d'interface : loading, empty, error, success, disabled, read-only, partial data, offline (définitions dans patterns/empty-states.md et patterns/error-handling.md).
- **UX-007 (MUST)** — Les raccourcis clavier suivent la convention de patterns/keyboard-and-search.md ; une action disponible via bouton dans une vue principale a un raccourci si elle est fréquente.
- **UX-008 (MUST)** — Une opération longue (≥ 2 s attendues) affiche une progression ou un état persistant dans un lieu prévisible (badge, barre, panneau d'activités) — jamais uniquement dans un toast éphémère.
- **UX-009 (SHOULD)** — Les actions destructives ne sont pas placées à côté des actions constructives ; dans un menu, elles sont séparées par un divider et en bas de liste.
- **UX-010 (MUST)** — Une donnée en échec partiel ne masque pas les données valides : affichage partiel + indicateur d'état (voir partial data).
- **UX-011 (SHOULD)** — Le drag-and-drop est un raccourci, jamais le seul chemin : toute action réalisable par drag est aussi réalisable via menu ou bouton.
- **UX-012 (MUST)** — L'utilisateur est prévenu avant de perdre un travail non sauvegardé (formulaire modifié, brouillon) : modale de confirmation à la fermeture.
- **UX-013 (SHOULD)** — Le nombre de choix simultanés par zone est limité à 7 actions primaires/secondaires ; le surplus va dans un menu « plus d'actions » (`more-horizontal`).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| UX-001 | 2 interactions max pour les actions fréquentes | MUST |
| UX-002 | Feedback ≤ 200 ms | MUST |
| UX-003 | Modales = décisions, pas information | MUST |
| UX-004 | Préservation du contexte de navigation | MUST |
| UX-005 | Confirmation des opérations irréversibles | MUST |
| UX-006 | Huit états d'interface explicites | MUST |
| UX-007 | Raccourcis clavier conventionnés | MUST |
| UX-008 | Opérations longues : état persistant | MUST |
| UX-009 | Actions destructives isolées | SHOULD |
| UX-010 | Données partielles : pas de masquage | MUST |
| UX-011 | Drag-and-drop = raccourci seulement | SHOULD |
| UX-012 | Protection du travail non sauvegardé | MUST |
| UX-013 | Max 7 actions par zone | SHOULD |
