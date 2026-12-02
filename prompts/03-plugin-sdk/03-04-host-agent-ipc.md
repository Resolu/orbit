# PROMPT 03-04 — Host Agent et protocole IPC (`orbit.ipc/1`)

| | |
|---|---|
| **Identifiant** | 03-04 |
| **Phase** | 03 — Plugin SDK |
| **Ordre** | 19 / 51 |
| **Prérequis** | 03-03 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit exécute les plugins en in-process (défaut, DEC-V02) ou en subprocess (DEC-V03, DEC-V04) : en subprocess, le plugin tourne dans son propre venv et est hébergé par le **Host Agent**, un composant du SDK (jamais écrit par le plugin — RT-004), qui exécute son cycle de vie et expose ses capacités au Core via JSON-RPC 2.0 sur stdio (DEC-P07). Le protocole est versionné (`orbit.ipc/1`) et toute opération IPC est bornée (timeout) et authentifiée (RT-003, jeton d'identité DEC-P08). Les plugins voient la même API quel que soit leur mode (DEC-V03) : le Host Agent réutilise le SDK de 03-01. Le RuntimeManager côté Core arrive en 03-05 ; ce prompt livre le côté SDK, les schémas et un faux hôte de test.

## 2. Objectif

Implémenter le composant SDK `orbit.sdk.host` (Host Agent), le protocole IPC `orbit.ipc/1` (JSON-RPC 2.0 sur stdio, encodage Content-Length type LSP) avec ses familles de messages, la couche transport isolée et un faux hôte de test — permettant à 03-05 de brancher le RuntimeManager sans retouche du protocole.

## 3. Prérequis à vérifier

- **03-03 VALIDATED** : plugin `hello-world` fonctionnel (il servira de sujet réel aux tests de dialogue IPC).
- SDK de 03-01 : PluginContext, proxys, erreurs canoniques, services, lifecycle inventorié.
- Le journal `prompts/reports/decisions-journal.md` confirme DEC-P07 (transport stdio) et DEC-P08 (jetons d'identité) ; si ces décisions ont été tranchées autrement, s'arrêter avec **BLOCKED** et le signaler.

## 4. Documents à consulter

1. `documentation/architecture/09-runtime-and-dependencies.md` — **§4 intégralement** (architecture Host Agent, séquence de spawn, §4.1 protocole IPC v1, §4.2 ce que le Host Agent ne fait pas), §7 (alternatives de transport, couche `orbit.ipc.transport`), §1 (comparatif des deux modes).
2. `documentation/architecture/07-plugin-sdk.md` §1 (le même SDK embarque le Host Agent), §3 (contrats proxifiés), §4 (cycle de vie côté plugin).
3. `documentation/architecture/03-core-components.md` §4 (politique des proxys : identification → autorisation → encadrement → audit, appliquée côté Core par le Host Agent).
4. `documentation/architecture/17-security.md` §4 (le Host Agent n'est pas un sandbox) et `documentation/architecture/06-plugin-lifecycle.md` §3.3/§3.4 (séquences Activate/Stop à répliquer via IPC).
5. `documentation/architecture/05-plugin-manifest.md` §5.2 (plugin subprocess de référence).
6. `prompts/reports/decisions-journal.md` (entrées DEC-P07, DEC-P08, OQ éventuelles sur l'IPC).

## 5. Tâches à réaliser

1. **Composant SDK `orbit.sdk.host`** (RT-004) : module exécutable `python -m orbit.sdk.host`, fourni par le SDK, jamais écrit par le plugin. Responsabilités (09 §4) : charger le plugin (même contrat `create_plugin`), exécuter son cycle de vie, exposer ses capacités au Core via IPC.
2. **Transport** : JSON-RPC 2.0 sur stdio, encodage `Content-Length` type LSP (framing des messages). Couche transport **isolée** dans `orbit.ipc.transport` (09 §7) : interface de transport abstraite pour permettre un socket Unix plus tard sans toucher au reste.
3. **Schémas `orbit.ipc/1` versionnés** (DEC-P07) : définition formelle (JSON Schema ou équivalent typé) des messages, avec numéro de version du protocole négocié à l'init ; un message hors schéma est rejeté explicitement.
4. **Familles de messages** (09 §4.1) :
   - `lifecycle/*` : start, pause, resume, stop (avec délai de grâce) ;
   - `registry/*` : registerRoute, registerTool, registerMcp, registerView… (inscriptions relayées au Core) ;
   - `invoke/*` : appel d'une capacité enregistrée (requête Core → plugin) ;
   - `sdk/*` : opérations SDK proxifiées (storage, config, events, resources, logger) — le plugin subprocess n'accède JAMAIS directement au stockage (STOR-002) ;
   - `health/*` : heartbeat, report (policy de 16 §3) ;
   - `log/*` : transfert des logs du plugin vers le Core (identité injectée côté Core, 03 §6).
5. **Authentification du canal** (RT-003, DEC-P08) : le jeton d'identité est transmis à l'init (argv/env, cf. séquence de 09 §4) et vérifié ; tout message d'un processus dont le jeton ne correspond pas au plugin attendu est refusé.
6. **Timeouts** (RT-003) : chaque appel `invoke`/`sdk` porte un délai d'expiration ; à l'expiration, réponse d'erreur explicite (`OperationTimeout`) et incident signalé — le Core coupe même si le plugin ne répond pas.
7. **Host Agent ≠ sandbox** (09 §4.2) : documenter honnêtement (ARCH-007) que le processus a tous les droits du compte utilisateur ; le Host Agent garantit l'isolation d'erreur et de dépendances, pas la sécurité mémoire. Il ne résout pas les dépendances (08 §5) ; il vérifie seulement la cohérence de son venv au démarrage.
8. **Faux hôte de test** : un double du Core (`FakeCoreHost`) parlant `orbit.ipc/1` côté « Core », utilisable dans les tests sans RuntimeManager.
9. **Mise à jour de `hello-world` pour subprocess (fixture de test uniquement)** : un manifeste de test variant hello-world en `runtime.mode: subprocess` pour les tests de dialogue — sans changer le plugin livré en 03-03.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est proposée à la validation humaine.
- Toute modification imprévue du SDK de 03-01 ou du pipeline de 02-05 : expliquer, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques.
- Règles : RT-001 à RT-005, DEC-P07/P08, DEC-V03/V04, SDK-001..003 (identité, invalidation, sync+async y compris au-dessus de l'IPC), STOR-002, GLOB-003, ARCH-004/007, PLUGIN-CLS-004 (tâches du Host Agent inventoriées et arrêtées).
- Le protocole est versionné : tout ajout de message = version mineure documentée ; aucune rupture silencieuse de schéma.
- Aucune dépendance lourde (pas de gRPC — 09 §7) ; outils Python standards.

## 7. Fichiers et composants concernés

- Créés : paquet `orbit.sdk.host` (Host Agent), paquet `orbit.ipc` (schémas, framing, transport abstrait), faux hôte de test, schémas du protocole sous le répertoire des schémas du Core (versionnés avec `orbit.ipc/1`).
- Modifiés : fixture de test subprocess de hello-world (manifeste de test uniquement).
- Aucun composant Core modifié (le RuntimeManager est en 03-05).

## 8. Tests attendus

- **Dialogue complet** : un plugin factice (et hello-world en subprocess de test) réalise via le faux hôte : init avec jeton → `lifecycle/start` → inscriptions `registry/*` relayées → `invoke/*` d'une capacité → `sdk/storage` (écriture/lecture via le Core) → `health/heartbeat` → `lifecycle/stop` avec grâce → fin propre (fermeture stdin).
- **Timeout** : un handler qui ne répond pas → `OperationTimeout` côté Core avant le délai, incident signalé (cas d'échec obligatoire).
- **Jeton invalide** : message d'un processus dont le jeton ne correspond pas → refus explicite, connexion fermée (cas d'échec obligatoire).
- **Schéma** : message hors `orbit.ipc/1` ou champ inconnu → rejet explicite ; version de protocole non supportée → négociation en échec lisible.
- **Robustesse transport** : message mal framé (Content-Length incohérent) → rejet sans désynchronisation du canal ; gros payload borné.
- **Invalidation** : après `lifecycle/stop` + Destroy, un appel `sdk/*` renvoie `PluginUnloadedError` (SDK-002 au travers de l'IPC).
- **Échecs à couvrir** : plugin dont l'import échoue dans le Host Agent → erreur structurée au Core, pas un crash muet du processus.

## 9. Critères d'acceptation

1. `python -m orbit.sdk.host` démarre, charge un plugin par sa fabrique et dialogue en `orbit.ipc/1` avec le faux hôte de test sur un cycle complet.
2. Les six familles de messages existent, sont schématisées et versionnées ; un message hors schéma est rejeté explicitement.
3. Chaque appel est authentifié (jeton vérifié) et borné (timeout) — RT-003 vérifié par tests.
4. La couche `orbit.ipc.transport` est isolée : le protocole ne connaît pas stdio directement.
5. Les opérations SDK d'un plugin subprocess sont proxifiées via IPC (aucun accès direct au stockage).
6. Les limites du Host Agent (pas un sandbox) sont documentées dans le SDK (ARCH-007).
7. Aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés, schéma du protocole (référence des familles de messages), tests et résultats (y compris timeout, jeton invalide, hors schéma), critères validés avec preuve, risques, décisions à arbitrer.

- **VALIDATED** : protocole et Host Agent fonctionnels au travers des tests de dialogue, timeout et authentification vérifiés.
- **PARTIAL** : familles de messages incomplètes (lister celles livrées ; `registry/*` peut être partiel tant que le schéma prévoit les extensible).
- **BLOCKED** : DEC-P07/DEC-P08 non confirmées dans le journal, ou prérequis manquant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement) ; `prompts/` (hors rapports produits) ; les décisions VALIDATED.
- Le RuntimeManager et tout composant Core côté subprocess (réservés à 03-05).
- Le plugin `hello-world` livré en 03-03 (sa fixture de test subprocess est un artefact de test distinct).
- Les surfaces SDK hors `orbit.sdk.host`/`orbit.ipc`.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Framing LSP : toute erreur de framing peut désynchroniser le canal ; implémenter une re-synchronisation ou une fermeture propre explicite, jamais un silence.
- La séquence de 09 §4 retire les capacités **avant** `on_stop` côté Core (LC-006) : le schéma `registry/*` doit permettre la désinscription, sinon 03-05 ne pourra pas respecter LC-006 en subprocess.
- Le jeton d'identité en argv est visible dans la liste des processus : c'est acceptable en v1 locale (documenter), mais le noter comme limite (17) plutôt que de le nier.
- Ne pas implémenter les quotas ni le PermissionManager complet dans les proxys IPC : autorisation minimale provisoire (comme 03-01 pour `events`), contrôle complet en phase 05 — le marquer explicitement.
- Le verrou SQLite (STOR-002) : s'assurer que tout accès stockage du plugin subprocess passe par `sdk/*`, et tester qu'aucun chemin ne touche le fichier directement.
