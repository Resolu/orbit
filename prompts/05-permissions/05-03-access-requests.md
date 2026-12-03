# PROMPT 05-03 — Demandes d'accès et consultation des permissions

| | |
|---|---|
| **Identifiant** | 05-03 |
| **Phase** | 05 — Système de permissions |
| **Ordre** | 31 / 51 |
| **Prérequis** | 05-02 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit applique le principe ARCH-004 (découverte ≠ autorisation) : un plugin peut **voir** toutes les capacités actives — c'est ce qui lui permet de construire une demande d'accès — mais ne peut invoquer que celles qui lui sont accordées. La demande d'accès est **asynchrone et non bloquante** (CAP-003) : le consommateur continue en mode dégradé tant que l'utilisateur n'a pas répondu. L'accord est une **décision humaine explicite** (CAP-004, PERM-002), jamais automatique par défaut ; le manifeste ne limite jamais (déclaré ≠ accordé, DEC-V11). Toute décision utilisateur est journalisée et le plugin en est notifié (CUI-804).

## 2. Objectif

Implémenter le cycle complet des demandes d'accès : `ctx.capabilities.request_access` côté SDK, état de demande visible dans la découverte, API d'administration pour accorder/refuser, notification de l'utilisateur, notification du plugin de la décision, et l'implémentation **réelle** de `ctx.permissions` (`my_grants`, `is_authorized`, `request`).

## 3. Prérequis à vérifier

1. Prompt **05-02 VALIDATED** : PermissionManager opérationnel, refus par défaut et audit en place.
2. Registres de 05-01 VALIDATED : AuthorizationRegistry avec API d'administration (`grant`/`revoke`/`list`), AuditLog.
3. Vérifier dans `prompts/reports/decisions-journal.md` l'état d'**UI-EVOL-01** (composant NotificationCenter) : la stratégie de notification de ce prompt en dépend (voir tâche 4). Si la phase 09 n'est pas livrée, appliquer la variante dégradée.
4. Découverte (`ctx.capabilities.discover`) livrée en 03-01/05-01 disponible et capable de porter un état d'autorisation.

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/architecture/11-capability-system.md` — §3 (découverte, CAP-001), §4 (séquence complète de la demande d'accès, diagramme), §5 (invocation).
2. `documentation/architecture/12-permissions-and-authorization.md` — §5 (déclaré ≠ accordé, DEC-V11, politiques de fournisseur), §6 (API d'administration), §1 (structure d'une grant).
3. `documentation/architecture/07-plugin-sdk.md` — §3.7 (`CapabilityAccess` : `discover`, `request_access`, `is_authorized`), §3.9 (`PermissionAccess` : consultation, jamais mutation), §7 (erreurs canoniques).
4. `documentation/ui/08-permissions.md` — §4 (modale de décision : CUI-803/CUI-804) pour la sémantique des données que l'API d'administration devra servir (pas d'UI dans ce prompt).
5. `documentation/ui/13-notifications.md` — §5 et UI-EVOL-01 (dans `documentation/ui/19-open-questions.md`) pour le comportement attendu du futur NotificationCenter.

## 5. Tâches à réaliser

1. **`ctx.capabilities.request_access(capability, reason) -> AccessRequest`** (CAP-003) : asynchrone, **non bloquant** — le plugin n'attend pas la réponse ; l'appel crée une demande persistée en état `pending`, renvoie immédiatement, et le plugin consulte `is_authorized()` ou les événements pour connaître la décision ; demander deux fois la même chose par le même consommateur sans décision ne duplique pas la demande (politique à préciser : mise à jour du `reason` ou rejet explicite, à documenter).
2. **État de demande dans la découverte (CAP-001)** : `discover()` expose pour chaque capacité l'état d'autorisation de l'appelant : `authorized` / `not_authorized` / `pending_request` (et `rejected` consultable) ; la découverte reste un droit de lecture large et ne divulgue pas plus que les contrats déclarés (CAP-002).
3. **API d'administration** : endpoints internes (pour l'UI de 05-04) listant les demandes en attente et accordant/refusant via `IAuthorizationRegistry.grant`/`revoke` (12 §6) ; l'accord crée une grant `active` nommant `granted_by` et la raison de la demande ; le refus laisse la demande en état consultable.
4. **Notification de l'utilisateur — transition explicite** : si le **NotificationCenter** de la phase 09 existe (UI-EVOL-01 VALIDATED et livré), la demande est poussée via celui-ci ; sinon, implémenter la variante dégradée : publication d'un événement Core (ex. `core.access.request.created`) **et** persistance de la demande en base pour consultation ultérieure. Ce choix conditionnel doit être **explicité dans le code et le compte rendu** : la variante dégradée est un chemin provisoire que le prompt 09-02 remplacera, l'état des demandes restant de toute façon porté par l'AuthorizationRegistry (jamais par le système de notification).
5. **`ctx.permissions` réel (07 §3.9)** : `my_grants()` (vue des grants du plugin appelant), `is_authorized(capability)` (consultation ponctuelle, jamais un token long-lived — CAP-005), `request(capability, reason)` (alias de `request_access`) ; consultation **seule** : aucune méthode de mutation (SDK-004, DEC-V11).
6. **Décision journalisée et plugin notifié (CUI-804)** : accord **et** refus passent dans l'AuditLog (PERM-007) ; le plugin est notifié de la décision (événement d'accès, 11 §4 : ex. `core.grant.changed` portant consumer/capabilité/décision) ; un refus laisse le plugin en mode dégradé propre, sans erreur non traitée.

## 6. Contraintes techniques

- Règles structurantes : CAP-001 à CAP-004, PERM-002, PERM-005, SDK-004, CUI-804 (sémantique des décisions).
- Aucun mécanisme d'auto-attribution : même un plugin « recommandé » ne reçoit rien sans décision humaine (les `permissions.recommended` du manifeste ne sont que des suggestions — DEC-V11) ; cette étape ne crée pas de flux d'installation (l'écran de suggestions à l'installation relève de l'UI).
- La demande d'accès doit fonctionner pour une capacité **jamais déclarée** par le consommateur (le manifeste ne limite pas).
- **Interdiction de modifier `documentation/`** ; correction nécessaire → signalée dans le compte rendu.
- Si une tâche nécessite de modifier un composant d'une phase précédente (ex. forme de la découverte livrée en 03-01) : expliquer, identifier les conséquences, proposer la correction, demander une validation si une décision VALIDATED est remise en cause.
- **Aucun commit ni push git automatiques.**
- Les choix non tranchés (format d'AccessRequest, événements de notification) sont documentés dans le compte rendu et alignés sur `prompts/reports/decisions-journal.md` lorsqu'ils y figurent.

## 7. Fichiers et composants concernés

- Core : extension de `orbit.core.authorization` (demandes : création, listage, décision) ; endpoints d'administration (à consommer par l'UI en 05-04) ; événements EventBus.
- SDK : `ctx.capabilities.request_access`, `ctx.permissions` (implémentation réelle).
- Storage : table des demandes d'accès (état, raison, horodatages) dans `orbit.db`, avec migration.
- Pas d'UI dans ce prompt (05-04).

## 8. Tests attendus

Intégration (scénario complet) et unitaires :

1. **Scénario de bout en bout (11 §4)** : découverte → demande (`pending`) → accord par l'API d'administration → invocation réussie → révocation → invocation suivante refusée → retour en mode dégradé propre.
2. **Non-blocage (CAP-003)** : pendant une demande `pending`, le plugin continue de fonctionner ; `request_access` retourne avant toute décision humaine.
3. **État dans la découverte** : `not_authorized` avant demande, `pending_request` pendant, `authorized` après accord ; après refus, état consultable (pas de disparition de la demande).
4. **Cas d'échec** : invocation sans accord → `PermissionDenied` + audit ; demande pour une capacité inexistante → erreur typée (pas `pending`) ; décision sur une demande déjà traitée → rejet explicite.
5. **Journalisation (CUI-804)** : accord et refus produisent chacun une entrée d'audit ; le plugin reçoit la notification de décision dans les deux cas.
6. **Consultation** : `my_grants()` reflète les grants actives du plugin ; `is_authorized()` ne crée ni ne modifie rien ; aucune mutation possible via `ctx.permissions` ou `ctx.capabilities`.

## 9. Critères d'acceptation

1. Un plugin peut demander l'accès à une capacité active non autorisée et l'appel est non bloquant.
2. La découverte expose l'état d'autorisation du demandeur pour chaque capacité.
3. Un utilisateur peut accorder ou refuser une demande via l'API d'administration ; les deux décisions sont journalisées.
4. Le plugin est notifié de la décision et passe en mode dégradé propre après un refus ou une révocation.
5. `ctx.permissions.my_grants()` et `is_authorized()` sont fonctionnels et strictement en lecture.
6. Une demande peut porter sur une capacité jamais déclarée dans le manifeste du consommateur.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, composants concernés, tests exécutés et résultats (y compris le scénario complet), critères d'acceptation validés avec preuve, risques identifiés, décisions nécessitant une intervention humaine (notamment : variante de notification retenue et point de transition vers le NotificationCenter de la phase 09).

- **VALIDATED** : le scénario découverte → demande → accord → invocation → révocation passe intégralement avec audit.
- **PARTIAL** : cycle complet mais variante de notification dégradée assumée et documentée (transition vers 09 listée).
- **BLOCKED** : PermissionManager ou registres insuffisants.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et les fichiers de prompts.
- La politique d'autorisation de 05-02 (ce prompt consomme `check()`, il ne la redéfinit pas) et les interfaces des registres de 05-01.
- Aucune UI : la page `/permissions` est le prompt 05-04.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas rendre `request_access` bloquant « par commodité » : CAP-003 interdit explicitement d'attendre la décision ; le mode dégradé du plugin est la voie nominale.
- Ne pas porter l'état des demandes dans le système de notification : la demande vit dans l'AuthorizationRegistry ; la notification n'est qu'un canal d'information — sinon la demande disparaît au nettoyage des notifications.
- Un refus n'est pas un échec : côté SDK, il doit être traitable comme un état normal (07 §6) ; vérifier qu'aucun traceback ne fuit vers les logs d'erreur du plugin pour un simple refus.
- Attention au double rôle de `is_authorized()` : consultation instantanée, jamais un cache de la décision (CAP-005) — la nommer et la documenter comme telle.
- Ne pas oublier la politique de fournisseur (liste blanche d'éligibilité, 12 §5) : elle restreint l'**éligibilité à la demande**, pas les droits existants ; si elle n'est pas implémentable à ce stade, le signaler explicitement plutôt que de l'ignorer.
