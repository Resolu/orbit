# 19 — Questions ouvertes

Chaque question nécessite une décision **avant implémentation** de la partie concernée. Statut : **OPEN**. Pour chaque question : importance, options, recommandation.

| ID | Question | Importance | Bloque |
|---|---|---|---|
| OQ-01 | Version minimale de Python | Moyenne | SDK, fondations |
| OQ-02 | Framework frontend de l'UI Host — **TRANCHÉE (DEC-T01, voir §2)** | Haute | UiBridge, intégration design system |
| OQ-03 | Format de distribution des plugins | Moyenne | Installation, UX |
| OQ-04 | Signature cryptographique et provenance | Haute (avant écosystème tiers) | Sécurité, installation |
| OQ-05 | Authentification et modèle d'utilisateurs de l'API HTTP | Haute | API Gateway, MCP, permissions |
| OQ-06 | Persistance des événements / audit long terme | Moyenne | Event System, audit |
| OQ-07 | Gestion des secrets | Haute | SDK, sécurité, MCP |
| OQ-08 | Politique de hot-reload du code | Moyenne | Lifecycle, UX développeur |
| OQ-09 | Périmètre v1 des outils natifs | Moyenne | Tool System |
| OQ-10 | Multi-instance / multi-utilisateur | Haute (structurelle) | Identité, stockage, permissions |
| OQ-11 | Identification, nommage et gouvernance du catalogue de contrats d'interface | Haute | Capability System, SDK |
| OQ-12 | Format des contrats d'interface (expression, compatibilité, versionnage) | Haute | Capability System, manifeste, SDK |
| OQ-13 | Résolution multi-fournisseurs d'un même contrat | Haute | Capability System, permissions, UX |
| OQ-14 | Granularité des autorisations : grant par contrat ou par capacité concrète | Haute | Permissions, UX |
| OQ-15 | Périmètre et rythme d'universalisation (clients externes inclus ?) | Moyenne | Architecture globale |

---

## OQ-01 — Version minimale de Python

**Pourquoi** : conditionne le SDK (typage, asyncio APIs), le gestionnaire de dépendances et la durée de support.

**Options** : (a) 3.11 — stdlib `tomllib`, maturité maximale, support sécurité jusqu'à 10/2027 ; (b) 3.12 — améliorations perf/typage, support jusqu'à 10/2028 ; (c) 3.13 — free-threading expérimental (hors sujet), support 10/2029.

**Recommandation (PROPOSED)** : **3.12**. La fenêtre de support est meilleure et l'écosystème (pydantic 2, FastAPI, SDK MCP) est pleinement compatible ; 3.11 reste acceptable si une cible de déploiement l'impose.

## OQ-02 — UI Host : framework frontend

**Statut : TRANCHÉE** — décision du commanditaire (`DEC-T01`, journal [`documentation/technology/10-technology-decisions.md`](../technology/10-technology-decisions.md), VALIDATED) : **Vue 3 + TypeScript + Vite**, avec **Tauri 2** comme shell du client desktop (`DEC-T03`, PROPOSED). La recommandation React ci-dessous est supplantée et conservée pour l'historique.

**Pourquoi** : le design system est framework-agnostique mais le contrat `orbit.ui` (composants, tokens, navigation) doit être rendu par une application hôte. C'est la seule partie non-Python d'Orbit.

**Options** : (a) React + TS (écosystème, virtualisation, a11y) ; (b) Vue 3 (simplicité, réactivité) ; (c) Svelte (bundle, perf) ; (d) desktop natif (Tauri) embarquant un des précédents.

**Recommandation initiale (supplantée)** : React + TypeScript dans un shell desktop (Tauri ou Electron) — l'écosystème de virtualisation/tableaux (règles DATA-001, TABLE-008) et d'a11y y est le plus riche ; le design system, écrit framework-agnostiquement, s'y transpose sans friction. Découper : le contrat `orbit.ui` reste la frontière, l'UI Host peut évoluer.

## OQ-03 — Format de distribution des plugins

**Pourquoi** : le mandat valide « un dossier copié » (DEC-V08) mais pas le *mode* de distribution (archive ? dépôt git ? registre ?).

**Options** : (a) dossier brut (défaut v1, déjà validé) ; (b) archive `.orbitpkg` (zip avec manifeste racine, importé par l'UI) ; (c) dépôt Git (clonage direct) ; (d) registre de plugins (post-v1).

**Recommandation (PROPOSED)** : v1 = dossier brut + **import d'archive zip** (extraction vers `plugins/` avec vérification du manifeste avant extraction — évite l'écriture d'un plugin partiel). Le registre attend l'écosystème et la signature (OQ-04).

## OQ-04 — Signature cryptographique des plugins

**Pourquoi** : sans signature, la provenance d'un plugin est invérifiable ; critique avant toute distribution tierce (17§6).

**Options** : (a) aucune (v1 local) ; (b) empreinte SHA-256 journalisée dans l'audit (traçabilité, pas d'authenticité) ; (c) signatures GPG/cosign par éditeur + chaîne de confiance.

**Recommandation (PROPOSED)** : (b) en v1 (empreinte de chaque installation dans l'AuditLog), (c) en v2 si un écosystème tiers émerge. Ne pas bloquer v1 sur une infrastructure de clés.

## OQ-05 — Authentification et utilisateurs de l'API HTTP

**Pourquoi** : définit les principaux externes (`http-client:*`, `mcp-client:*`), donc les grants ; décide si Orbit est mono-utilisateur local ou exposé.

**Options** : (a) loopback only, jeton local généré au premier lancement ; (b) clés d'API nommées gérées dans l'UI ; (c) OAuth2/OIDC (délégation à un IdP).

**Recommandation (PROPOSED)** : v1 = (a) + (b) simples (jeton local + clés nommées par consommateur, révocables dans l'UI). (c) post-v1 si exposition réseau. Le modèle de principaux (12§1) est déjà conçu pour accueillir les trois sans restructuration.

## OQ-06 — Persistance des événements

**Pourquoi** : le bus mémoire (DEC-P04) perd les événements au crash ; certains usages (rejeu, analyse) nécessiteraient un historique complet.

**Options** : (a) bus mémoire + journal borné (recommandé v1) ; (b) persistance sélective par type d'événement (SQLite) ; (c) broker externe (Redis/NATS).

**Recommandation (PROPOSED)** : (a) en v1, avec l'interface `IEventBus` conçue pour (b). (c) seulement si des déploiements multi-processus apparaissent (liés à OQ-10).

## OQ-07 — Gestion des secrets

**Pourquoi** : les plugins ont besoin de tokens (GitHub, Jira) ; leur stockage conditionne la confiance dans tout l'écosystème (17§4).

**Options** : (a) fichiers chiffrés par le Core (clé dérivée d'un secret machine) ; (b) integration keyring OS (macOS Keychain, Windows Credential Manager, secret-service) ; (c) coffre externe (Vault) — hors échelle v1.

**Recommandation (PROPOSED)** : (b) via keyring OS avec repli (a) chiffré. API SDK `ctx.secrets` déjà définie (07§3.3) — l'implémentation peut changer sans casser les plugins.

## OQ-08 — Politique de hot-reload du code

**Pourquoi** : le mandat impose de détecter la modification d'un dossier (DEC-V09) mais pas la sémantique exacte du rechargement de code ; le rechargement de module Python à chaud est notoirement fragile (06§3.2).

**Options** : (a) reload = stop gracieux → unload → reload complet du dossier (choix actuel, 08§7) ; (b) rechargement de modules en place (importlib.reload) — fragile, états résiduels ; (c) reload manuel seulement (l'utilisateur désactive/réactive).

**Recommandation (PROPOSED)** : (a), avec un mode développeur (option) qui accélère le cycle (timeouts courts, arrêt forcé immédiat). Ne pas implémenter (b).

## OQ-09 — Périmètre v1 des outils natifs

**Pourquoi** : chaque outil natif est une surface d'attaque et un engagement de compatibilité (18).

**Options** : (a) minimal : dates, JSON/CSV/XML, infos système, HTTP sortant ; (b) moyen : + fichiers (sandboxés sur `data/` et répertoires autorisés), compression ; (c) large : + exécution de commandes.

**Recommandation (PROPOSED)** : (b). L'exécution de commandes (c) est indispensable à terme (mandat) mais `risk: dangerous` : l'implémenter tôt avec autorisation explicite + audit, désactivée par défaut.

## OQ-10 — Multi-instance et multi-utilisateur

**Pourquoi** : structurel — un Orbit par utilisateur/machine (hypothèse actuelle) ou un service partagé change l'identité des principaux, le stockage des grants et le modèle de déploiement.

**Options** : (a) un Orbit par utilisateur (hypothèse v1) ; (b) un Orbit partagé multi-utilisateurs (nécessite auth complète OQ-05, cloisonnement des données et des permissions par utilisateur) ; (c) multi-instances coordonnées.

**Recommandation (PROPOSED)** : (a) pour v1, en documentant explicitement l'hypothèse. Les principaux (12§1) sont préfixés de sorte qu'une évolution multi-utilisateurs passe par un champ `realm` dans les ids de principaux sans redéfinition du modèle.

## OQ-11 — Gouvernance du catalogue de contrats d'interface

**Pourquoi** : le principe des contrats d'interface (DEC-P13, ARCH-009, [11§1.1](11-capability-system.md)) suppose un ensemble de contrats standardisés connus du Core. Qui les définit, comment sont-ils identifiés et nommés, comment évoluent-ils ?

**Options** : (a) contrats définis par le Core uniquement (famille fermée) ; (b) contrats Core + contrats déclarés par des plugins (registre ouvert, risque de fragmentation) ; (c) catalogue de contrats versionné, distribué avec le SDK.

**Recommandation (PROPOSED)** : les contrats techniques génériques appartiennent au Core (fournisseur par défaut) ; les contrats fonctionnels émergent d'abord comme capacités `generic` (11§2) puis sont standardisés si plusieurs fournisseurs apparaissent. L'identification et le nommage des contrats se décident avec le format (OQ-12).

## OQ-12 — Format des contrats d'interface

**Pourquoi** : un contrat doit être exprimé formellement pour permettre la découverte, la mise en relation et la vérification de compatibilité lors de la substitution de fournisseurs. C'est un objet distinct du manifeste (05).

**Options** : à étudier — aucune décision à ce stade. Le format devra décrire l'usage d'une fonctionnalité indépendamment de tout fournisseur, et permettre de vérifier qu'une capacité réalise un contrat donné.

**Recommandation (PROPOSED)** : différer à l'étape de conception technique dédiée. Contraintes à satisfaire : compatibilité vérifiable (lien avec 18), indépendance du mode d'exécution (in-process/subprocess), gouvernance claire (OQ-11).

## OQ-13 — Résolution multi-fournisseurs d'un même contrat

**Pourquoi** : plusieurs fournisseurs peuvent réaliser un même contrat (CAP-008) ; le Core doit mettre en relation consommateurs et fournisseurs compatibles — notamment pour remplacer un fournisseur par défaut du Core (stockage, outils natifs…).

**Options** : (a) choix explicite de l'utilisateur par consommation ; (b) politique globale ou par contrat ; (c) priorités déclarées ; (d) négociation de compatibilité automatique.

**Recommandation (PROPOSED)** : décision utilisateur par défaut (cohérente avec le modèle d'autorisation, 12§3), politiques optionnelles pour l'automatisation. Le mécanisme technique de résolution n'est pas défini à ce stade.

## OQ-14 — Granularité des autorisations

**Pourquoi** : le consommateur s'adresse à un contrat sans connaître le fournisseur (CAP-007), alors que la grant actuelle porte sur (consommateur × fournisseur × capacité) (12§1).

**Options** : (a) grant par contrat — couvre toute capacité compatible ; (b) grant par capacité concrète résolue par le Core ; (c) grant par contrat, avec notification (ou confirmation) de l'utilisateur à la substitution du fournisseur.

**Recommandation (PROPOSED)** : (c) — concilie transparence de la substitution et contrôle humain ; à étudier avec l'UX des demandes d'accès (11§4). Quelle que soit l'option, vérification à chaque invocation sur la capacité effectivement invoquée (CAP-009, PERM-003).

## OQ-15 — Périmètre et rythme de l'universalisation

**Pourquoi** : le principe des contrats s'applique à toute consommation interne (plugins ↔ services du Core, plugins ↔ plugins). Restent ouverts : le rythme d'application aux services existants, et l'extension aux consommateurs externes (clients API HTTP, clients MCP).

**Options** : (a) universalisation interne complète dès v1 ; (b) migration progressive, service par service ; (c) extension aux clients externes (dépend d'OQ-05).

**Recommandation (PROPOSED)** : documenter le principe comme universel (c'est le cas dans cette documentation) et décider du rythme d'application service par service lors de la conception technique ; l'extension aux clients externes est postérieure à OQ-05. Vérifier service par service que l'indirection paie son coût (principe P6, 01§3).

## Autres points mineurs relevés

| Point | Statut | Note |
|---|---|---|
| Emplacement du home Orbit sous Windows | OPEN mineur | défaut proposé `%APPDATA%/orbit` ; à confirmer |
| Accès SQL direct dans le SDK (v2) | OPEN mineur | l'API document/KV (15§3.2) doit d'abord éprouver ses limites |
| Migrations de données déclarées au manifeste | PROPOSED v2 | v1 : le plugin gère ses migrations dans Initialize (08§7) |
| Webhooks sortants, hooks CLI : nouveaux types de capacité | PROPOSED post-v1 | le mécanisme `generic` (11) les accueille sans modification du Core |
| Politique de quotas par défaut (valeurs exactes) | OPEN mineur | à calibrer en usage réel, mécanisme déjà défini (12§8) |
| Justification service par service de l'indirection par contrats (principe P6) | PROPOSED | à traiter lors de la conception de chaque contrat (OQ-12, OQ-15) |
