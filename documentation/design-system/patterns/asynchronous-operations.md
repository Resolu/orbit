# Patterns — Opérations asynchrones

Classification des opérations par durée et traitement UX associé. Base : UX-002 (feedback ≤ 200 ms), UX-003 (pas de modale informative), UX-005 (confirmation des irréversibles), UX-008 (état persistant).

## 1. Classification et traitement

| Classe | Durée | Feedback | Où |
|---|---|---|---|
| Instantanée | < 200 ms | Hover/press uniquement (`duration.instant`) | Le composant lui-même |
| Courte | 200 ms – 2 s | État loading local : bouton en état loading (spinner `type` 14 px, libellé conservé), zone désactivée | Le composant déclencheur |
| Longue | 2 s – 30 s | Progression persistante dans la zone (progress bar à valeur connue, sinon indicateur déterminé) + badge d'état sur l'objet ; toast à la fin | La zone + l'objet |
| Très longue | > 30 s ou arrière-plan | Tâche visible dans le panneau d'activités ; l'utilisateur navigue librement | Panneau d'activités |
| Irréversible | Peu importe | Confirmation UX-005 avant, résultat par toast + entrée d'historique | Confirmation + historique |

- **ASYNC-001 (MUST)** — Toute opération asynchrone est classée dans l'une des cinq classes avant implémentation, et applique le traitement de sa classe. Les seuils sont fixes : 200 ms, 2 s, 30 s. Une opération dont la durée est imprévisible est traitée comme très longue dès le départ (pas de promotion de classe en cours de route avec saut de contexte).
- **ASYNC-002 (MUST)** — Jamais bloquer la navigation : aucune opération (hors confirmation UX-005) n'empêche de changer de vue, d'ouvrir un panneau ou d'utiliser le command palette. Une overlay bloquant n'existe que pour les dialogues de décision (UX-003). L'utilisateur peut toujours voir l'état de l'opération depuis n'importe quelle vue (badge header ou panneau d'activités).
- **ASYNC-003 (MUST)** — L'annulation est toujours proposée si elle est techniquement possible : bouton « Cancel » à côté de la progression (longue) ou action « Cancel » dans le panneau d'activités (très longue). Si l'annulation est impossible, le libellé le dit explicitement (« Cancellation not supported for imports ») plutôt qu'un bouton absent silencieux. Une annulation confirmée passe l'objet à l'état `cancelled` (COLOR-STATE-001), jamais à un état non défini.

## 2. Classes détaillées

### 2.1 Courte (200 ms – 2 s)

- **ASYNC-004 (MUST)** — Le déclencheur passe en état loading : spinner remplaçant l'icône du bouton, libellé conservé, bouton non re-déclenchable, `aria-busy="true"`. La zone cible ne se vide pas : contenu précédent conservé jusqu'au résultat (pas de flash vide). Durée perçue < 2 s : aucun texte de progression.

### 2.2 Longue (2 s – 30 s)

- **ASYNC-005 (MUST)** — Progression persistante dans la zone concernée : progress bar (`pattern progress` si valeur connue, `indeterminate` sinon, ANIM-012) + libellé d'étape (« Uploading snapshot 2/5 »). Un badge d'état `running` (COLOR-STATE-001) est posé sur l'objet concerné (ligne de table, item de liste). À la fin : toast de succès ou d'erreur (durée 8 s si erreur, ACTION vers le résultat) et l'objet passe à `completed`/`failed`.

### 2.3 Très longue (> 30 s, arrière-plan)

- **ASYNC-006 (MUST)** — Une opération très longue apparaît immédiatement dans le panneau d'activités (notifications) avec : icône d'état, titre de l'opération, objet, progression, temps écoulé, action Cancel si possible (ASYNC-003). Un compteur badge sur l'icône du panneau indique les tâches actives. À la fin, la tâche reste dans l'historique du panneau avec son état final (`completed`, `failed`, `cancelled`) consultable même après redémarrage de la session.

### 2.4 Irréversible

- **ASYNC-007 (MUST)** — Une opération irréversible exige une Confirmation Dialog explicite (UX-005 : nom de l'objet + verbe exact) avant déclenchement. Le résultat est annoncé par toast ET enregistré dans un historique persistant (journal de la vue ou panneau d'activités) avec horodatage (TIME-001). Un résultat d'opération irréversible n'existe jamais uniquement dans un toast.

## 3. Règle de persistance de l'état final

- **ASYNC-008 (MUST)** — L'état final de toute opération asynchrone est toujours persisté quelque part de consultable (état de l'objet, historique du panneau d'activités, ou journal de vue) — jamais uniquement dans un toast éphémère. Un toast est une annonce, pas un enregistrement (déclinaison de UX-008).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| ASYNC-001 | Cinq classes, seuils fixes 200 ms / 2 s / 30 s | MUST |
| ASYNC-002 | Jamais bloquer la navigation, état visible partout | MUST |
| ASYNC-003 | Annulation proposée si possible, explicite sinon | MUST |
| ASYNC-004 | Courte : bouton loading, contenu conservé | MUST |
| ASYNC-005 | Longue : progression dans la zone + badge + toast final | MUST |
| ASYNC-006 | Très longue : panneau d'activités, navigation libre, historique | MUST |
| ASYNC-007 | Irréversible : confirmation UX-005, toast + historique | MUST |
| ASYNC-008 | État final toujours persisté, jamais toast seul | MUST |
