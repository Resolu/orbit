# Patterns — Gestion des erreurs

Catégorisation, formulation et stratégie de reprise. États visuels : voir patterns/empty-states.md (EMPTY-004, EMPTY-008). Les erreurs sont rendues avec la triade `color.feedback.error.*` (COLOR-003) et le glyphe croix (COLOR-STATE-002).

## 1. Catégorisation

Quatre catégories, chacune avec un canal d'affichage imposé :

| Catégorie | Définition | Canal principal |
|---|---|---|
| Validation de formulaire | Entrée utilisateur invalide, détectée côté client ou serveur | Message inline sous le champ (voir ERR-005) |
| Erreur métier | Rejet par le domaine (quota, permission, conflit, état invalide) | Alerte inline dans la zone concernée ou toast d'erreur |
| Erreur réseau | Timeout, DNS, connexion perdue | État offline de la vue (ERR-003) |
| Erreur interne | Exception non prévue, crash, réponse malformée | Toast d'erreur + Error Boundary si crash de rendu (ERR-006) |

- **ERR-001 (MUST)** — Toute erreur est classée dans l'une des quatre catégories et affichée par le canal de sa catégorie. Une erreur interne n'est jamais affichée comme erreur métier (« Invalid request » pour un crash est un défaut) : la catégorie détermine le message et la sortie de secours.

## 2. Formulation des messages

Toute erreur affichée suit la structure en trois parties :

1. **Titre court** (`type.body.md`, weight 600, `color.feedback.error.fg`) : ce qui a échoué, avec l'objet nommé. Ex. « Deployment failed ».
2. **Description exploitable** (`type.body.sm`, `text.primary`) : la cause côté utilisateur et ce qui est affecté. Ex. « Port 8080 is already in use by process orbit-dev. The agent was not started. »
3. **Action de sortie** : au moins une, sous forme de bouton(s) — retry (primaire), « View logs » ou « Contact support » (secondary).

- **ERR-002 (MUST)** — Tout message d'erreur comporte titre court + description exploitable + au moins une action de sortie (retry, voir les logs, ou contacter). Un message qui se limite au titre est un défaut. La description décrit la situation en langage domaine, jamais en langage machine (« ECONNREFUSED 127.0.0.1:5432 » n'est pas une description).

## 3. Interdiction de l'erreur technique brute

- **ERR-003 (MUST)** — Jamais d'erreur technique brute à l'utilisateur (stacktrace, code d'exception, payload JSON) comme message principal. Si la donnée technique est utile au diagnostic (Orbit s'adresse à des développeurs), elle est repliée dans un Code Block (`background.inset`, `type.mono.md`, TYPO-001) derrière un toggle « Technical details » (déplié par défaut : non ; état persisté par session). Le texte informatif du Code Block reste sélectionnable (TYPO-010). Le code d'erreur court (ex. `ORB-4021`) peut figurer en `type.caption`, `text.muted`, pour référence au support.

## 4. Erreurs réseau

- **ERR-004 (MUST)** — Une perte de réseau fait passer la vue en état offline (EMPTY-008) : bandeau `color.feedback.warning.*` + données en cache consultables + Connection Status visible (indicateur permanent dans le header global : point `color.state.offline` + libellé, COLOR-STATE-002). La reconnexion est automatique avec backoff exponentiel : 1 s, 2 s, 4 s, 8 s, 16 s, plafonné à 60 s, réinitialisé au succès. Chaque tentative réussie retire le bandeau et déclenche un rafraîchissement des données (DASH-008). L'utilisateur voit l'état de la reconnexion dans le Connection Status (« Reconnecting in 8s »), sans modale (UX-003).
- **ERR-005 (MUST)** — Validation de formulaire : message inline sous le champ (`type.body.sm`, `color.feedback.error.fg`, apparition `duration.fast`), champ en bordure `rgba(248,81,73,0.40)` (BORD-005), focus déplacé vers le premier champ invalide au submit. Erreur métier non-bloquante : toast d'erreur (`z.toast`, durée 8 s minimum pour laisser lire, action « View logs » si pertinente) + l'état persistant est reflété dans la vue (badge d'erreur sur l'objet concerné). Les opérations en file d'attente pendant une coupure (envois, mutations) sont conservées et rejouées à la reconnexion, avec statut visible « 2 operations queued ».

## 5. Erreurs de plugin

- **ERR-006 (MUST)** — Le crash d'un plugin n'abîme jamais le reste de l'application : chaque zone de contribution de plugin est enveloppée d'un Error Boundary. Le message d'erreur est strictement limité à la zone du plugin (l'encart affiche l'état error standard EMPTY-004), jamais une modale globale ni un crash de la vue hôte. Il propose un bouton « Recharger le plugin » (retry) et « View plugin logs ». Le reste de la vue (shell, autres plugins, données du core) reste pleinement interactif pendant l'affichage de l'erreur.
- **ERR-007 (MUST)** — Un plugin ne capte jamais les erreurs du core ni celles d'un autre plugin, et ne remplace pas les canaux d'erreur globaux (Connection Status, toasts du core). Il émet ses erreurs via l'API de notification du core pour garantir la formulation (ERR-002) et la catégorisation (ERR-001).

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| ERR-001 | Quatre catégories, un canal d'affichage par catégorie | MUST |
| ERR-002 | Titre + description exploitable + action de sortie | MUST |
| ERR-003 | Pas d'erreur technique brute, stacktrace en Code Block replié | MUST |
| ERR-004 | Offline : bandeau, Connection Status, backoff 1-60 s | MUST |
| ERR-005 | Validation inline, erreur métier en toast + état persistant, file d'attente | MUST |
| ERR-006 | Error Boundary par plugin, erreur limitée à la zone | MUST |
| ERR-007 | Pas de capture croisée, canaux globaux du core uniquement | MUST |
