# PROMPT 09-02 — Demandes d'action (notifications interactives)

| | |
|---|---|
| **Identifiant** | 09-02 |
| **Phase** | 09 — Notifications |
| **Ordre** | 43 / 51 |
| **Prérequis** | 09-01 VALIDATED · 03-02 VALIDATED (registre de vues) · 00-03 VALIDATED · décision UI-EVOL-02 disponible dans `prompts/reports/decisions-journal.md` |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; le Core fournit les mécanismes et n'exécute jamais la logique métier des plugins. Pour les notifications interactives, cela a une conséquence stricte : les actions d'une demande d'action sont **définies par le plugin émetteur mais exécutées par lui** — le Core se contente de relayer la réponse (CUI-1308, UI-DEC-V06). Une demande ne reçoit qu'une seule réponse valide (CUI-1309) ; seuls le Core (expiration) et le plugin émetteur (annulation) quittent `Pending` sans réponse humaine (CUI-1310). Les demandes sont persistées côté Core, survivent aux redémarrages et conservent l'historique des décisions (CUI-1311, UI-DEC-P07). La cible de navigation d'une notification est une référence interne validée, jamais une URL libre (CUI-1317, UI-DEC-V07, UI-EVOL-03).

## 2. Objectif

Implémenter les demandes d'action humaines : API SDK `notify.request`, cycle de vie `pending/accepted/rejected/expired/cancelled`, unicité et idempotence de la réponse, relais de la réponse au plugin émetteur via événement/callback, expiration gérée par le Core, annulation par l'émetteur, persistance et historique, validation des cibles de navigation contre le registre de vues.

## 3. Prérequis à vérifier

- 09-01 VALIDATED : `INotificationCenter`, modèle et persistance des notifications en place (les champs interactifs existent déjà).
- 03-02 VALIDATED : registre de vues (`ctx.ui.register_view`) — nécessaire à la validation des cibles (CUI-1317).
- 00-03 VALIDATED ; `prompts/reports/decisions-journal.md` contient la décision **UI-EVOL-02** (extension du contrat `orbit.ui` : demandes d'action). Vérifier aussi **UI-EVOL-03** (`ui.notifications[].targets`) : si validée, la validation des cibles s'appuie sur le champ `ui.notifications[].targets` du manifeste ; sinon, sur la déclaration programmatique des cibles au registre de vues — suivre strictement le journal, ne pas inventer.
- Si le champ `permission` des vues (UI-EVOL-03) est validé, l'appliquer lors de la résolution de cible ; sinon, ignorer cette dimension et le signaler.

## 4. Documents à consulter

- `documentation/ui/13-notifications.md` — **§4** (demandes d'action : exemple canonique, CUI-1308/1309, modale critique), **§5** (cycle de vie, CUI-1310 à 1313), **§8** (navigation depuis une notification : CUI-1317/1318, écrans de remplacement), §11 (registre des règles).
- `documentation/ui/19-open-questions.md` — **UI-EVOL-02** (contrat `notify.request`, relais), **UI-EVOL-03** (cibles déclarées au manifeste), §1 (synthèse).
- `documentation/architecture/07-plugin-sdk.md` — sous-contexte `ctx.ui` (PLUGIN-API-001 à 006), §7 (erreurs canoniques).
- `documentation/design-system/plugins/component-api.md` — contrat `notify` à étendre selon UI-EVOL-02.
- `documentation/architecture/15-configuration-and-storage.md` — §6 (persistance dans `orbit.db`).
- `documentation/ui/14-settings.md` — §3 (Paramètres > Notifications, CUI-1314) pour le comportement de remplacement.
- `prompts/reports/decisions-journal.md` — décisions UI-EVOL-01, UI-EVOL-02, UI-EVOL-03, UI-DEC-P05, UI-DEC-P07.

## 5. Tâches à réaliser

1. **API SDK `notify.request`** : implémenter `notify.request({ title, body, actions[], priority, expires_at?, context? }) → request_id` ; les actions portent `id`, `label`, `style` (primary/danger/neutral) ; la source est injectée par le proxy (CUI-1301) ; retour immédiat, non bloquant (CAP-003 par analogie : le plugin continue en mode dégradé tant qu'il n'y a pas de réponse).
2. **Cycle de vie** : machine à états `Pending → Accepted | Rejected | Expired | Cancelled` (13 §5) ; transitions réservées (CUI-1310) : la réponse humaine (via l'API d'administration), l'expiration par le Core, l'annulation par le plugin émetteur ; tout autre acteur (notamment un autre plugin) ne peut jamais modifier une demande qui n'est pas la sienne.
3. **Unicité de la réponse** : une seule réponse valide par demande (CUI-1309) ; toute réponse ultérieure — autre vue, double-clic, requête dupliquée — est rejetée avec idempotence (même `request_id` renvoie l'état déjà enregistré, sans double transition) ; les boutons côté UI seront désactivés en 09-03, mais le Core reste la barrière.
4. **Relais de la réponse** : après acceptation ou refus, le Core **n'exécute jamais l'action** (CUI-1308) : il transmet la réponse (`request_id`, `action_id`, état final, horodatage) au plugin émetteur via événement dédié et/ou callback SDK selon le contrat UI-EVOL-02 du journal ; après relais, un événement confirme « Response sent to <plugin> » ; le résultat effectif reste à la charge du plugin.
5. **Expiration** : gérée par le Core (scheduler sur `expires_at`) : passage à `Expired`, désactivation des boutons côté UI (champ d'état suffisant), badge ajusté, plugin émetteur notifié de l'expiration par événement pour son mode dégradé (CUI-1312) ; le compte à rebours d'affichage (< 1 min) est un rendu UI (CUI-1313, 09-03).
6. **Annulation** : API SDK d'annulation par le plugin émetteur uniquement → `Cancelled` ; tentative d'annulation par un autre plugin → refus + journalisation.
7. **Persistance et historique** : demandes persistées dans `orbit.db` (09-01), associées à leur plugin émetteur, survivent aux redémarrages du plugin et d'Orbit (CUI-1311) ; historique des décisions conservé : `answered_at`, `answered_by`, action choisie, consultable via l'API d'administration (détail de notification) ; les décisions humaines restent conservées jusqu'à purge explicite (CUI-1315).
8. **Validation des cibles de navigation** (CUI-1317/1318) : la cible du champ `context` est une référence interne `plugin_id` + `view_id` + paramètres bornés, jamais une URL libre ; résolution contre le registre de vues de 03-02 (et le champ `ui.notifications[].targets` si UI-EVOL-03 est validée) ; paramètres = liste bornée de valeurs simples (ids, filtres), validés, jamais de code/markup/commande (CUI-1318) ; toute cible inconnue est traitée comme invalide (écrans de remplacement rendus en 09-03), jamais suivie.
9. **Événements et API d'administration** : `core.notification.request.resolved` (UI-EVOL-01) ; endpoints de réponse (accept/reject avec idempotence), d'annulation (réservée au plugin émetteur), de listing des demandes par état ; réponse à une demande journalisée dans l'audit (PERM-007 par cohérence avec UI-EVOL-01).

## 6. Contraintes techniques

- ARCH-001 (le Core n'exécute pas l'action), ARCH-002 (tout passe par le SDK) ; CUI-1308, CUI-1309, CUI-1310, CUI-1311, CUI-1312, CUI-1317, CUI-1318 ; UI-DEC-V06/V07 ; UI-EVOL-01/02 (et 03 si validée, cf. journal) ; SDK-001, PERM-004 (identité injectée) ; UI-DEC-P07 (persistance) ; LC-004 (événements EventBus) ; PLUGIN-API-001 à 006.
- **Interdiction de modifier `documentation/`** : toute correction est proposée dans le compte rendu, jamais appliquée.
- Modification imprévue d'un composant d'une phase précédente (NotificationCenter de 09-01, registre de vues, SDK) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Aucun commit ni push git automatiques ; vérifier l'état du dépôt avant de commencer.
- Le plugin émetteur peut avoir été redémarré entre l'émission et la réponse : le relais doit gérer l'absence temporaire (file d'événements persistante ou rejeu à l'activation — suivre le contrat du journal, documenter le choix).

## 7. Fichiers et composants concernés

- Nouveau : gestion des demandes d'action dans `orbit/core/notifications/` (machine d'états, expiration, relais, validation de cibles) ; extension SDK (`notify.request`, annulation, réception de réponse) ; migrations si nécessaire.
- Modifié : API d'administration (endpoints de réponse/annulation/liste), EventBus (types d'événements), registre de vues (résolution de cibles).
- Tests : `tests/notifications/action_requests/`.

## 8. Tests attendus

- **Cycle complet** : plugin émet une demande → `Pending` persistée → réponse humaine via l'API d'administration → `Accepted`, événement `core.notification.request.resolved`, réponse relâée au plugin (callback/événement reçu par le plugin de test), historique `answered_at/answered_by` rempli.
- **Cas d'échec à couvrir explicitement** :
  - double réponse : deux réponses successives (deux vues ou double-clic) → la seconde rejetée, état inchangé, idempotence vérifiée ;
  - expiration : demande avec `expires_at` court, sans réponse → `Expired` à l'échéance, plugin émetteur notifié, boutons « invalides » côté données ;
  - annulation par un autre plugin → refus + journalisation ; annulation par l'émetteur → `Cancelled` ;
  - cible invalide : `context` pointant vers une vue inexistante, un autre plugin, une URL libre ou des paramètres non bornés → cible traitée comme invalide (jamais suivie), demande toujours consultable ;
  - survie aux redémarrages : redémarrer le Core, la demande `Pending` reste `Pending` et répondable ; historique des décisions conservé après réponse ;
  - réponse transmise à un plugin arrêté → comportement défini (file/rejeu), jamais de perte silencieuse.

## 9. Critères d'acceptation

1. `notify.request` crée une demande persistée avec `request_id` et la source vérifiée de l'émetteur.
2. Le cycle de vie suit strictement 13 §5 ; toute transition non autorisée est refusée et journalisée (test d'annulation par un autre plugin inclus).
3. Une demande ne reçoit qu'une seule réponse valide ; les réponses ultérieures sont idempotentes et sans effet.
4. Le Core n'exécute jamais l'action : la réponse est relayée au plugin émetteur et le relais est testé (preuve côté plugin de test).
5. L'expiration et l'annulation passent par les seuls acteurs autorisés ; le plugin émetteur est notifié à l'expiration.
6. Les demandes et l'historique des décisions survivent aux redémarrages du Core et du plugin.
7. Les cibles de navigation sont validées contre le registre de vues ; une URL libre est toujours rejetée.
8. Aucune documentation modifiée ; aucun commit automatique.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés, composants concernés, tests exécutés et résultats, critères validés avec preuve, risques, décisions nécessitant une intervention humaine (ex. mécanisme de relais événement vs callback, comportement du relais vers un plugin arrêté).

- **VALIDATED** : critères 1–8 remplis ; cycle complet testé de bout en bout.
- **PARTIAL** : mécanisme de relais simplifié (événement seul) accepté explicitement, ou UI-EVOL-03 appliquée partiellement selon le journal.
- **BLOCKED** : UI-EVOL-02 non tranchée, ou 09-01 non VALIDATED.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- Les autres fichiers de `prompts/` et `prompts/reports/decisions-journal.md` (lecture seule).
- L'UI (panneau, toasts, modale critique) : c'est 09-03 ; ce prompt est côté Core et SDK.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le Core n'exécute jamais l'action (CUI-1308) : toute tentation de « helper » qui interpréterait `action_id` est un défaut d'architecture (ARCH-001).
- L'idempotence doit être côté Core, pas seulement côté UI : un double-clic ou deux onglets ne doivent jamais produire deux transitions.
- La modale critique et le compte à rebours sont des rendus UI (09-03) : ne pas implémenter d'UI ici, mais s'assurer que les champs nécessaires (`request_state`, `expires_at`, `priority`) sont exacts.
- La validation de cibles dépend d'UI-EVOL-03 : suivre le journal, ne pas implémenter `ui.notifications[].targets` si la décision l'a écarté.
- L'expiration doit être exacte même après redémarrage : les `expires_at` persistés sont réévalués au démarrage du Core.
