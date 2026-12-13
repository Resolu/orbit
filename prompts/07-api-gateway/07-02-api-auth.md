# PROMPT 07-02 — Authentification et autorisation externes de l'API Gateway

| | |
|---|---|
| **Identifiant** | 07-02 |
| **Phase** | 07 — API Gateway |
| **Ordre** | 37 / 51 |
| **Prérequis** | 07-01 VALIDATED · 00-03 VALIDATED · décision OQ-05 tranchée dans `prompts/reports/decisions-journal.md` |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit opère un serveur web unique possédé par le Core (DEC-V07) : l'authentification **externe** est une surface unique, mais elle est **distincte** des permissions internes plugin ↔ capacité (12 §1) : un principal externe `http-client:<nom>` est un consommateur comme un autre dans l'AuthorizationRegistry, dont chaque route de plugin peut lui être accordée ou refusée. La politique est **refus par défaut pour les principaux externes** (API-AUTH-001) et chaque requête est journalisée : principal, route, décision, latence (12 §7). Le modèle d'utilisateurs et d'authentification de l'API HTTP est la question **OQ-05** ; le choix effectif vient du journal des décisions produit en 00-02.

## 2. Objectif

Implémenter le mécanisme d'authentification externe **tel que tranché en 00-02** (recommandation : jeton local loopback + clés API nommées révocables), l'identité des principaux `http-client:*` dans l'AuthorizationRegistry, le refus par défaut, la journalisation de chaque requête, les quotas par principal et la gestion auditable des clés.

## 3. Prérequis à vérifier

1. Prompt **07-01 VALIDATED** : ApiGateway fonctionnel (routage, garde-fou, découverte).
2. Prompts **05-01/05-02 VALIDATED** (transitifs par 07-01) : AuthorizationRegistry (grants par principal), PermissionManager (check à chaque invocation), AuditLog, quotas.
3. **Décision OQ-05** : vérifier dans `prompts/reports/decisions-journal.md` que le mécanisme d'authentification est explicitement tranché (statut VALIDATED avec option retenue). Si la décision est DEFERRED/RESTE-OPEN : s'arrêter avec **BLOCKED** et demander le tranchage.
4. Vérifier les décisions associées dans le journal : **OQ-10** (mono-utilisateur v1), UI-OQ-02 (pas d'écran de connexion), et toute décision sur les secrets (**OQ-07**) si les clés sont stockées via le SecretStore.

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/architecture/10-api-gateway.md` — §8 (authentification et permissions : tableau des appelants, séparation externe/interne, journalisation), §4 (routes concernées), §9 (corps d'erreur standard).
2. `documentation/architecture/12-permissions-and-authorization.md` — §1 (principaux `http-client:<nom>`), §3 (politique par défaut : client HTTP externe → refus), §6 (grants et API d'administration), §7 (audit), §8 (quotas).
3. `documentation/architecture/17-security.md` — §4 (contrôles : refus par défaut, vérification à chaque invocation, pas de fuite d'erreurs), §7 (anti-usurpation, délégation).
4. `documentation/architecture/19-open-questions.md` — OQ-05 (options et recommandation : jeton local + clés nommées ; OAuth post-v1) et OQ-10 (mono-utilisateur).
5. `prompts/reports/decisions-journal.md` — tranchage OQ-05 (mécanisme retenu) et décisions associées.
6. `documentation/ui/09-api.md` — §6 (section « Authentification et principaux externes » : données que l'UI de 07-03 consommera) et §8/CUI-905 (gestion des clés = écriture confirmée et auditable).
7. `documentation/ui/17-security-and-permissions.md` — §3 (sessions : jeton local de l'UI, pas d'écran de connexion en v1).

## 5. Tâches à réaliser

1. **Mécanisme d'authentification selon OQ-05 tranché** — recommandation de la documentation (options a+b) :
   - **Jeton local** : émis par le Core au premier lancement, réservé au loopback, utilisé par l'UI (aucun écran de connexion en v1) ;
   - **Clés API nommées** : par consommateur externe, créées/révoquées via l'API d'administration, stockées hors configuration (jamais en clair dans `orbit.toml` — 17 §4, SEC-004 ; si OQ-07 tranché, via le mécanisme de secrets retenu), présentées une seule fois à la création (jamais relues en clair).
2. **Principaux `http-client:<nom>`** : chaque requête authentifiée est identifiée par un principal enregistré dans l'AuthorizationRegistry ; authentification (qui es-tu) et autorisation (as-tu le droit) sont deux étapes distinctes ; un client authentifié sans grant est refusé avec `PERMISSION_DENIED` (API-AUTH-001 : refus par défaut).
3. **Autorisation à chaque requête** : chaque appel d'une route de plugin (et des routes d'administration sensibles) passe par le check du PermissionManager au principal résolu — sans cache, révocation immédiatement effective (PERM-003/005) ; l'UI locale dispose des accès de base selon la politique de 12 §3.
4. **Journalisation de chaque requête** : principal, route, décision (autorisé/refusé), latence — dans l'AuditLog pour les décisions (12 §7) et en logs corrélés (`request_id`) pour le diagnostic ; les refus d'authentification sont aussi journalisés.
5. **Quotas par principal (12 §8)** : quota de fréquence et de taille par `http-client:*`, dépassement → `RATE_LIMITED` (corps standard, 10 §9) + journalisation ; les quotas restent un mécanisme de stabilité, pas de sécurité.
6. **Gestion des clés via l'API d'administration** : création, listage (sans révéler les valeurs), révocation ; chaque opération est auditable (qui, quand, quelle clé) ; la révocation est immédiate (prochaine requête → `UNAUTHENTICATED`).
7. **Séparation nette auth externe / permissions internes** : documenter et tester que l'identité externe ne « traverse » pas le modèle interne (un client HTTP n'hérite d'aucune grant de plugin ; si un plugin veut agir pour un utilisateur externe, c'est l'utilisateur qui délègue, 17 §7).

## 6. Contraintes techniques

- Règles structurantes : API-AUTH-001, API-ERR-001/002, PERM-001/002/003/005/007, SEC-004, DEC-V07.
- Les secrets de clés ne figurent jamais dans les logs, les manifestes ou la configuration en clair (17 §4) ; masquage systématique dans le LoggingSystem.
- Les codes d'erreur canoniques `UNAUTHENTICATED`, `PERMISSION_DENIED`, `RATE_LIMITED` suivent le format standard de 10 §9 avec `request_id`.
- **Interdiction de modifier `documentation/`** ; correction nécessaire → signalée dans le compte rendu.
- Si une tâche nécessite de modifier un composant d'une phase précédente (ex. ApiGateway de 07-01, AuthorizationRegistry de 05-01, gestion des secrets si 11-01 non encore livré) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander une validation si une décision VALIDATED est remise en cause. Si le stockage chiffré des clés dépend du prompt 11-01, utiliser un stockage local provisoire **explicitement signalé** comme à migrer, jamais un stockage en clair.
- **Aucun commit ni push git automatiques.**
- Tout écart entre la recommandation OQ-05 de la documentation et le tranchage de 00-02 se résout en faveur du journal ; l'écart est signalé dans le compte rendu.

## 7. Fichiers et composants concernés

- Core : middleware/couche d'authentification de l'ApiGateway (07-01, étendu) ; gestion des clés (API d'administration) ; intégration AuthorizationRegistry/PermissionManager/AuditLog.
- Storage : table des clés (métadonnées + valeur sécurisée) avec migration ; quotas par principal.
- UI : rien dans ce prompt (07-03 consommera l'API de gestion des clés).
- Tests : suite auth API (authentifié, refusé, révoqué, quotas, audit).

## 8. Tests attendus

Unitaires et d'intégration, au minimum :

1. **Accès autorisé** : client externe avec jeton/clé valide + grant sur la route → 200 ; sans grant → `PERMISSION_DENIED` (403) même authentifié (API-AUTH-001).
2. **Refus d'authentification** : pas d'identifiants, identifiants invalides, clé inconnue → `UNAUTHENTICATED` (401) ; chaque tentative est journalisée.
3. **Révocation immédiate** : clé révoquée → la requête **suivante** échoue en `UNAUTHENTICATED`, sans délai de propagation ; grant révoquée → `PERMISSION_DENIED` immédiat.
4. **Quotas** : dépassement du quota d'un principal → `RATE_LIMITED` + journalisation ; les autres principaux ne sont pas affectés.
5. **Audit** : chaque requête (autorisée ou refusée) produit une entrée avec principal, route, décision, latence ; la création/révocation de clé est auditable.
6. **Séparation des modèles** : un `http-client:*` ne peut pas invoquer de capacité inter-plugins réservée aux plugins ; un plugin ne peut pas créer de clé ni de principal externe.
7. **Secrets** : aucune valeur de clé en clair dans les logs, la configuration ou une réponse d'API (test : grep des sorties) ; révélation à la création uniquement.
8. **Format d'erreur** : tous les refus suivent le corps standard de 10 §9 avec `request_id`.

## 9. Critères d'acceptation

1. Le mécanisme d'authentification livré correspond exactement au tranchage OQ-05 de `prompts/reports/decisions-journal.md`.
2. Un client externe authentifié sans grant est refusé (`PERMISSION_DENIED`) ; un client sans identifiants est refusé (`UNAUTHENTICATED`) — refus par défaut vérifié.
3. Les principaux `http-client:<nom>` existent dans l'AuthorizationRegistry et leurs grants sont gérées par les mêmes API d'administration que les autres.
4. Chaque requête est journalisée (principal, route, décision, latence) et les décisions figurent dans l'AuditLog.
5. Les quotas par principal produisent `RATE_LIMITED` sans pénaliser les autres principaux.
6. Les clés sont créées et révoquées via l'API d'administration, de façon auditable, révélation unique à la création, révocation immédiate.
7. Aucune valeur de secret n'apparaît en clair dans logs, config ou réponses.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, composants concernés, mécanisme d'auth implémenté (référence au tranchage OQ-05), tests exécutés et résultats, critères d'acceptation validés avec preuve, risques identifiés, décisions nécessitant une intervention humaine (ex. stockage des clés provisoire en attente de 11-01, valeur des quotas par défaut).

- **VALIDATED** : mécanisme conforme au tranchage OQ-05, refus par défaut et révocation immédiate prouvés par tests, audit complet.
- **PARTIAL** : restes identifiés (ex. stockage chiffré des clés différé vers 11-01, explicitement listé).
- **BLOCKED** : décision OQ-05 absente, ApiGateway ou registres insuffisants.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et les fichiers de prompts.
- `prompts/reports/decisions-journal.md` (lecture seule pour ce prompt).
- Le mécanisme de permissions internes (05-01/05-02) : consommation uniquement ; aucune grant créée automatiquement par l'auth.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas fusionner « authentifié » et « autorisé » : l'erreur la plus fréquente est de traiter une clé valide comme un droit — le refus par défaut (API-AUTH-001) s'applique après authentification réussie.
- Le jeton local est réservé au **loopback** : vérifier que toute écoute non-loopback refuse le jeton local et n'accepte que les clés nommées (sinon le jeton contourne le modèle de grants).
- Révocation = état du principal/grant, pas suppression de ligne : les entrées d'audit et l'historique doivent rester consultables après révocation.
- Ne pas implémenter OAuth/OIDC « au cas où » : hors périmètre v1 (OQ-05) ; l'architecture doit simplement ne pas l'exclure.
- La latence journalisée doit être mesurée côté Core (avant/après autorisation) : ne pas polluer l'audit avec des métriques UI.
- Si 11-01 (secrets chiffrés) n'est pas encore livré, le stockage des clés doit être signalé comme provisoire dans le compte rendu — jamais présenté comme final.
