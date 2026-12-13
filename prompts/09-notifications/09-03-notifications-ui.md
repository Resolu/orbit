# PROMPT 09-03 — UI des notifications

| | |
|---|---|
| **Identifiant** | 09-03 |
| **Phase** | 09 — Notifications |
| **Ordre** | 44 / 51 |
| **Prérequis** | 09-02 VALIDATED · 04-03 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; les phases 09-01 et 09-02 ont validé le `NotificationCenter` côté Core (modèle, persistance, priorités, anti-spam, cycle de vie des demandes d'action, relais des réponses). L'UI native du Core est construite sur le design system (framework frontend décidé en 00-02) et consomme l'API d'administration et le canal temps réel `/api/core/events` (04-04). Le Core n'interprète jamais la signification métier d'une notification (CUI-002) : l'UI rend ce que le NotificationCenter lui fournit, sans ajout de logique.

## 2. Objectif

Implémenter la surface UI du système de notifications : panneau de la cloche, page `/notifications` avec historique paginé et export, toasts conformes au design system, modale dédiée aux demandes `critical`, carte de demande avec compte à rebours, badge de la cloche, écrans de remplacement pour cibles invalides et réglages Paramètres > Notifications — le tout validé contre la checklist `V-01..V-37`.

## 3. Prérequis à vérifier

- 09-02 VALIDATED : cycle de vie des demandes complet côté Core, API d'administration (liste, réponse avec idempotence, annulation) et relais au plugin fonctionnels.
- 04-03 VALIDATED : navigation et routage interne (cloche du header, page `/notifications` accessible, filtres).
- 04-01/04-02 VALIDATED (tokens, composants feedback du catalogue) ; 04-04 VALIDATED (WebSocket temps réel).
- 00-03 VALIDATED. Si 14-settings (Paramètres) n'est pas encore en place, intégrer les réglages dans la structure existante de Paramètres de 04-03 et le signaler.

## 4. Documents à consulter

- `documentation/ui/13-notifications.md` — **intégralement** (centre §2, canaux §3, demandes §4, cycle §5, réglages §6, persistance §7, navigation §8, états §9, registre CUI-1301 à 1318).
- `documentation/design-system/components/feedback.md` — **Toast (TOAST-001..005)**, **Notification (NOTIF-001..003)**, Confirmation Dialog (CONFIRM-001..004), états STATE-001..004.
- `documentation/ui/14-settings.md` — §3 (Paramètres > Notifications).
- `documentation/ui/15-plugin-ui-integration.md` — écrans de remplacement pour cibles invalides et pages de plugins.
- `documentation/design-system/validation/checklist.md` — V-01 à V-37.
- `documentation/ui/02-global-layout.md` — header (cloche, badge), niveaux de surface ; `documentation/ui/18-responsive-and-accessibility.md` — compact (panneau plein écran, zones tactiles).

## 5. Tâches à réaliser

1. **Panneau de la cloche** : panneau 320 px (niveau 3, `z.panel`) listant les notifications groupées par jour (NOTIF-003, horodatages relatifs) ; états lu/non lu conformes (NOTIF-001 : tint accent + dot / surface primaire) ; actions « Tout marquer lu » et « Vider » (Vider confirmé, CONFIRM-001, et ne supprime que la consultation locale — l'historique persiste, CUI-1304) ; filtres non lues / toutes (CUI-1305) ; lien « Voir tout l'historique ».
2. **Page `/notifications`** : historique complet paginé (DATA-002), filtres (catégorie, niveau, priorité, source, état de demande — CUI-1305), groupement par jour, recherche (CUI-307), **export** de l'historique des demandes (CUI-1316, DATA-009 pour l'export volumineux) ; navigation au clic conforme NOTIF-002 : résolution de la cible par le Core (CUI-1317/1318), marquage lu.
3. **Toasts** : rendu conforme TOAST-001..005 — bas-droit, quota 3 (le plus ancien non critique remplacé), 5 s par défaut, pause au hover, triade `color.feedback.*`, `aria-live="polite"` / `role="alert"` pour error, erreur critique persistante ; les demandes `critical` produisent un toast persistant ; les notifications `low` ne produisent jamais de toast (CUI-1306/1307).
4. **Modale des demandes `critical`** (UI-DEC-P05) : modale de niveau 4 (CONFIRM-003 : overlay, focus trap, focus initial, `Escape` = mise en attente) présentant la même carte que le centre ; « Décide later » laisse la demande `pending` (pas de fermeture muette) ; la modale est réglable (13 §6) mais jamais désactivée silencieusement (CUI-1314 : le réglage lui-même affiche la parade « persistent badge + inline banner on the source plugin pages »).
5. **Carte de demande (Request Card)** : titre + source (plugin + icône, CUI-1301), corps en texte pur (CUI-1302), éventuel contenu technique en Code Block copiable (13 §4.1), actions avec styles déclarés, compte à rebours d'expiration en mono quand < 1 min (CUI-1313) ; après réponse : boutons désactivés avec état final affiché (« Accepted 2 m ago », CUI-1309) ; à expiration, rendu `expired` sans disparition de la carte (CUI-208, CUI-1313).
6. **Badge de la cloche** : compte uniquement les non lues (NOTIF-001, CUI-1303) ; fond `color.action.danger.bg` si une demande d'action critique est en attente ; disparait quand il n'y a rien (pas de « 0 » affiché, 13 §9).
7. **Navigation et cibles invalides** : au clic, résolution de la cible par le Core ; écrans de remplacement conformes à 13 §8.1 — plugin désactivé (« The plugin that sent this notification is disabled » + [Activer le plugin] si autorisé), désinstallé, page inexistante ([Aller à la vue racine du plugin]), permission insuffisante ; la notification reste consultable, marquée lue après interaction, et l'écran propose toujours un retour fonctionnel (Dashboard ou détail plugin).
8. **Réglages Paramètres > Notifications** (13 §6) : activation par plugin (avec compteur de désactivées), toasts par niveau, priorité minimale de toast, son (optionnel, désactivé par défaut), modale des demandes à attention immédiate (avec parade explicite, CUI-1314), affichage (groupement par jour, horodatage relatif) ; les réglages ne masquent jamais le centre (il reçoit toujours tout).
9. **Temps réel et états** : nouvelles notifications et changements d'état de demande arrivent par `/api/core/events` ; seuls les nouveaux éléments s'animent (ANIM-011, FEED-002) ; états loading (skeletons), empty (« No notifications », badge disparait), error (bandeau « Notifications unavailable — retry » dans le panneau, le reste de l'app continue, ERR-006), partial (EMPTY-007).
10. **Responsive et accessibilité** : compact — panneau plein écran, cartes de demande pleine largeur, boutons empilés, zones tactiles ≥ 24 px (A11Y-013) ; navigation clavier du panneau aux flèches (A11Y-008) ; `prefers-reduced-motion` (A11Y-014).
11. **Validation checklist** : passer `V-01..V-37` sur le panneau, la page, la modale et les toasts ; joindre le résultat au compte rendu.

## 6. Contraintes techniques

- CUI-1301 à CUI-1318 selon les sections ci-dessus ; TOAST-001..005, NOTIF-001..003, CONFIRM-001..004, STATE-001..004 ; COLOR-STATE-003 (aucun état/couleur locale) ; COMP-USE-001 (V-05 : composants du catalogue uniquement) ; LAYOUT-Z-001 (V-24) ; A11Y-006/008/010/013/014/015 ; CUI-106 (liens vers pages plugins) ; LAYOUT-BP-001 (V-21).
- **Interdiction de modifier `documentation/`** : toute correction ou évolution (ex. promotion d'un composant Request Card selon UI-EVOL-04) est proposée dans le compte rendu, jamais appliquée.
- Modification imprévue d'un composant d'une phase précédente (header, composants, navigation) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Aucun commit ni push git automatiques ; vérifier l'état du dépôt avant de commencer.
- L'UI n'implémente aucune règle métier d'affichage cachée : tout comportement de canal vient des champs `priority`/`category` fournis par le Core (CUI-1306) ; les règles de réglages vivent dans Paramètres, pas dispersées.

## 7. Fichiers et composants concernés

- Nouveau : composants UI des notifications (panneau, page `/notifications`, Request Card, modale de demande, toasts s'ils ne sont pas déjà au catalogue, écrans de remplacement), réglages dans Paramètres.
- Modifié : header (cloche + badge), navigation (`/notifications`), client de l'API d'administration et du WebSocket.
- Tests : unitaires des composants, E2E du cycle de notification, tests d'accessibilité.

## 8. Tests attendus

- **E2E — cycle informatif** : plugin émet une notification `normal` → toast visible, entrée dans le panneau (non lue), page `/notifications` ; clic → navigation vers la cible valide + marquage lu ; badge à jour.
- **E2E — cycle de demande critique** : `notify.request` critical → toast persistant + modale ; « Décide later » → demande toujours `pending` dans le centre ; réponse → boutons désactivés avec état final, événement `core.notification.request.resolved` visible dans l'UI ; double-clic sur un bouton → pas de double transition (idempotence côté Core, 09-02).
- **Cas d'échec à couvrir explicitement** :
  - compte à rebours atteint → rendu `expired` sans disparition de la carte, boutons désactivés ;
  - cible invalide (plugin désactivé / désinstallé / page inexistante / permission insuffisante) → les quatre écrans de remplacement de 13 §8.1, notification marquée lue et toujours consultable ;
  - « Vider » → confirmation, consultation locale vidée, historique persistant intact ;
  - désactivation de la modale critique dans les réglages → la parade CUI-1314 est affichée dans le réglage, la demande reste joignable via le centre ;
  - quota de toasts dépassé → le plus ancien non critique remplacé (TOAST-001), jamais la demande critique ;
  - perte du WebSocket → Connection Status + données figées, jamais vidées.
- **Accessibilité** : focus trap de la modale (V-27), `aria-live` (V-29), navigation clavier du panneau, contrastes (V-26), `prefers-reduced-motion` (V-30).

## 9. Critères d'acceptation

1. Le panneau de la cloche et la page `/notifications` existent, avec filtres, groupement par jour, pagination et export (CUI-1305, CUI-1316).
2. Les toasts respectent TOAST-001..005, y compris le quota et la persistance des erreurs critiques.
3. Une demande `critical` ouvre la modale dédiée ; « Décide later » laisse la demande `pending` ; la modale n'est jamais désactivée silencieusement (CUI-1314).
4. Le badge de la cloche compte les non lues et passe en danger si une demande critique est en attente (CUI-1303).
5. Les quatre écrans de remplacement de cible invalide (13 §8.1) sont implémentés et testés.
6. Les réglages Paramètres > Notifications couvrent la table de 13 §6.
7. La checklist V-01..V-37 est passée, aucun MUST échoué, résultat joint au compte rendu.
8. Aucune documentation modifiée ; aucun commit automatique.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés, composants concernés, tests exécutés et résultats, critères validés avec preuves (captures : panneau, page, modale, écrans de remplacement), résultats de checklist, risques, décisions nécessitant une intervention humaine (ex. promotion UI-EVOL-04 du Request Card dans le catalogue).

- **VALIDATED** : critères 1–8 remplis, revue visuelle conforme à 13 et au design system.
- **PARTIAL** : réglages avancés (son) ou export différé, identifiés et acceptés.
- **BLOCKED** : 09-02 ou socle UI/navigation manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- Les autres fichiers de `prompts/` ; le comportement du NotificationCenter et des demandes côté Core (09-01/09-02).
- Les pages des phases 04–08 hors header (cloche), navigation et liens croisés.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne jamais rendre `title`/`body` en HTML ou Markdown exécutable (CUI-1302, SEC-008) : le contenu d'une notification est une donnée.
- La modale critique est « démissionnable » : l'interdire en fermeture muette ou la rendre bloquante serait deux défauts opposés — suivre exactement 13 §4.2.
- Le badge compte les non lues, pas les demandes : ne pas mélanger les compteurs (CUI-1303).
- « Vider » ne purge rien côté Core : la distinction consultation locale / historique persistant est testée (CUI-1304).
- Le compte à rebours est un rendu mono `tabular-nums` (CUI-1313, TYPO-001) ; ne pas l'animer hors patrons (ANIM-*).
