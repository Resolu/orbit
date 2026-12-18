# PROMPT 01-06 — StorageManager et base interne du Core

| | |
|---|---|
| **Identifiant** | 01-06 |
| **Phase** | 01 — Fondations |
| **Ordre** | 9 / 51 |
| **Prérequis** | 00-03 VALIDATED · 01-02 VALIDATED · décisions de `prompts/reports/decisions-journal.md` disponibles (DEC-P05, DEC-P09) |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) dont les données sont organisées autour de deux règles VALIDATED : les **données persistantes d'un plugin sont séparées de son dossier** (DEC-V17, ARCH-006, GLOB-005) et **désinstallation ≠ perte de données** — la purge est une action explicite (DATA-001, LC-008). La source de vérité des états et registres du Core est une **base SQLite interne** `data/core/orbit.db` (DEC-P09), qui ne contient jamais de données applicatives de plugins. Le stockage des plugins est SQLite, un fichier par plugin, avec une API document/KV de haut niveau (DEC-P05) — l'exposition SDK (`ctx.storage`) arrive en phase 03.

## 2. Objectif

Implémenter le `StorageManager` : base interne du Core (`data/core/orbit.db`) avec migrations versionnées et sauvegarde préalable, provisioning et isolation des espaces de données plugins, purge explicite, purge de `tmp/` au démarrage, et une API document/KV interne réutilisable par les registres (PluginRegistry en 02-02, AuthorizationRegistry en 05-01).

## 3. Prérequis à vérifier

- Les prompts **00-03** et **01-02** sont VALIDATED : bootstrap, registre de services et résolution de `<orbit-home>` opérationnels.
- `prompts/reports/decisions-journal.md` : **DEC-P05** (SQLite) et **DEC-P09** (base interne du Core) portent un statut explicite.

Sinon : **BLOCKED**.

## 4. Documents à consulter

- `documentation/architecture/15-configuration-and-storage.md` — §1 (cinq familles de données), §3 (choix SQLite DEC-P05, API document/KV, STOR-001/002/003/004), §4 (sauvegarde et suppression, double confirmation UX hors périmètre), §5 (désinstallation/réinstallation — contexte), §6 (données internes du Core `data/core/orbit.db` : contenu, migrations versionnées), §7 (STOR-*, DATA-001).
- `documentation/architecture/02-global-architecture.md` — §3 (arborescence `data/`, rôle de chaque répertoire, GLOB-005).
- `documentation/architecture/03-core-components.md` — §1 (contrat `IStorageManager` : provision/backup/purge), §9 (CORE-003 : les registres ne dépendent que du stockage interne).
- `documentation/architecture/04-plugin-architecture.md` — §4 (tableau des ressources : `data/plugins/<id>/` durable, dossier jetable).
- `prompts/reports/development-conventions.md` — conventions de tests.

## 5. Tâches à réaliser

1. **Base interne du Core** : création et ouverture de `<orbit-home>/data/core/orbit.db` (SQLite, mode WAL recommandé, journalisation), avec un **mécanisme de migrations versionnées internes** : table de métadonnées (version appliquée), migrations ordonnées et idempotentes, exécution **après sauvegarde préalable** de la base (copie via la SQLite backup API), échec de migration = échec de démarrage explicite (l'état de la base n'est jamais ambigu). Le schéma initial couvre d'emblée les tables des registres futurs (arch. 15 §6) **ainsi que les tables du NotificationCenter — notifications et demandes d'action (UI-EVOL-01, UI-DEC-P07 ; absentes de arch. 15 §6 en l'état, correction proposée A2 dans `prompts/reports/documentation-corrections.md`) — et des préférences UI (LAYOUT-014, décision DEC-J03 : `/api/core/preferences` servi en 04-04)**.
2. **API document/KV interne** : couche réutilisable au-dessus de SQLite pour la base interne — collections nommées, documents typés (JSON sérialisé), get/set/delete/query (filtre simple, limite, curseur), transactions atomiques. Elle servira au PluginRegistry (02-02), puis à l'AuthorizationRegistry (05-01) : la contracter dès maintenant comme service du registre de 01-02 (CORE-003 : les registres ne dépendent que de cette couche).
3. **Provisioning des espaces plugins (STOR-001)** : `provision(plugin_id)` crée/isole `data/plugins/<id>/` (sous-répertoires `tmp/` créés à la demande) ; opérations atomiques et rejouables ; retour d'un descripteur de l'espace (chemins, taille).
4. **Isolation** : toute API de cette couche refuse explicitement tout chemin hors de l'espace du plugin concerné (échappement de chemin : `..`, chemins absolus, liens symboliques sortants) — tentative refusée **et journalisée** (STOR-001). À ce stade, l'isolation vaut pour les usages internes du Core ; l'application côté SDK viendra avec les proxys (phase 03).
5. **Purge explicite (DATA-001, LC-008)** : `purge(plugin_id)` supprime `data/plugins/<id>/` ; l'API exige un flag de confirmation explicite au niveau du code appelant (la double confirmation UX arrive avec l'UI, phase 04) ; la purge est journalisée. La purge ne s'applique jamais à `data/core/`.
6. **Purge de `tmp/` (STOR-004)** : les répertoires `data/plugins/*/tmp/` sont purgés **à chaque démarrage d'Orbit** (avant que les composants/plugins démarrent) ; comportement documenté pour les fichiers verrouillés (passage suivant, avertissement journalisé).
7. **Sauvegarde** : `backup(plugin_id)` (copie cohérente de `storage.db` via la SQLite backup API) et sauvegarde de la base interne ; cibles de sauvegarde sous `<orbit-home>/backups/` (répertoire hors `data/`, documenté).
8. **Accès concurrent (STOR-002)** : garanties mono-processus documentées et vérifiées — un seul accès SQLite par fichier dans le processus ; les futures connexions subprocess passeront par l'IPC (phase 03, prompt 03-05), jamais par un accès direct au fichier.
9. **Intégration** : enregistrement dans le registre de services de 01-02, position dans la séquence de démarrage conformément à arch. 02 §4.1 (après configuration et logs, avant les composants consommateurs).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est signalée, jamais appliquée.
- **Modifications imprévues** : si un composant de phase précédente doit être ajusté (01-02/01-04/01-05), expliquer pourquoi, identifier les conséquences, proposer la correction, et demander une validation humaine si une décision VALIDATED est remise en cause.
- **Git** : état vérifié avant modification ; **aucun commit ni push automatique**.
- STOR-001 (isolation + journalisation des tentatives d'échappement), STOR-002 (mono-processus), STOR-004 (tmp purgeable au démarrage), DATA-001/LC-008 (données conservées, purge explicite), DEC-P05/DEC-P09, CORE-003, ARCH-006, GLOB-005.
- Ne pas implémenter : `ctx.storage` et les proxys SDK (phase 03), l'écran de double confirmation (phase 04), les registres eux-mêmes (02-02, 05-01), les secrets chiffrés (OQ-07, phase 11).
- La base interne ne contient jamais de données applicatives de plugins (arch. 15 §6).

## 7. Fichiers et composants concernés

```text
core/…/storage/
├── manager.py        (IStorageManager : provision, isolation, purge, tmp, backup)
├── core_db.py        (orbit.db : ouverture, migrations versionnées, sauvegarde)
└── kv.py             (API document/KV interne, transactions)
tests/unit/…          (kv, migrations, isolation, purge)
tests/integration/…   (cycle de démarrage Core avec purge tmp, sauvegarde)
```

Espaces de données (jamais committés) : `<orbit-home>/data/core/orbit.db`, `data/plugins/<id>/`, `<orbit-home>/backups/`.

## 8. Tests attendus

Tests unitaires et d'intégration (répertoires temporaires par test) :

- **KV interne** : get/set/delete/query nominaux ; transaction atomique (rollback en cas d'échec mid-transaction) ; curseur/pagination.
- **Migrations** : base neuve → toutes les migrations appliquées, version à jour ; base ancienne (version simulée) → migration incrémentale ; **échec de migration → démarrage refusé, base inchangée et sauvegarde préalable présente** ; rejouabilité idempotente.
- **Provisioning** : création de l'espace d'un plugin ; provision répété idempotent ; descripteur retourné correct.
- **Isolation (STOR-001)** : tentative d'accès à `data/plugins/<autre-id>/`, chemins `..`, chemin absolu, lien symbolique sortant → refus + journalisation de la tentative.
- **Purge (DATA-001)** : purge sans confirmation → refus ; purge avec confirmation → `data/plugins/<id>/` supprimé, `data/core/` intact ; purge journalisée.
- **tmp (STOR-004)** : fichiers placés dans `tmp/` avant démarrage → purgés au démarrage d'Orbit ; fichier verrouillé → avertissement, démarrage non bloqué.
- **Sauvegarde** : backup d'une base contenant des données → copie cohérente restaurable.
- **Cas d'échec** : `data/core/` non inscriptible → erreur explicite de démarrage ; base corrompue volontairement → diagnostic clair, pas de migration partielle.

## 9. Critères d'acceptation

1. `data/core/orbit.db` est créée au démarrage avec un mécanisme de migrations versionnées (sauvegarde préalable, échec bloquant explicite).
2. L'API document/KV interne est disponible, transactionnelle et testée, prête pour les registres (CORE-003).
3. `provision(plugin_id)` isole `data/plugins/<id>/` et les échappements de chemin sont refusés et journalisés (STOR-001).
4. La purge est une action explicite distincte, journalisée, limitée à l'espace du plugin (DATA-001).
5. `data/plugins/*/tmp/` est purgé à chaque démarrage (STOR-004, testé).
6. La sauvegarde par la SQLite backup API fonctionne pour la base interne et les bases de plugins.
7. Les garanties mono-processus (STOR-002) sont documentées.
8. Commande unique verte ; aucune documentation modifiée ; aucun commit ni push.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé (VALIDATED / PARTIAL / BLOCKED), résumé des changements, fichiers créés/modifiés/supprimés, composants concernés, tests exécutés et résultats (y compris échec de migration et tentative d'échappement), critères d'acceptation avec preuve, risques identifiés, décisions nécessitant une intervention humaine.

- **VALIDATED** : StorageManager conforme à arch. 15 §3–6, tests verts y compris cas d'échec.
- **PARTIAL** : travail partiel, restes listés.
- **BLOCKED** : prérequis manquant ou décisions DEC-P05/DEC-P09 contestées.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les composants 01-02/01-04/01-05 hors points de branchement nécessaires (procédure « modifications imprévues » sinon).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas transformer la couche KV interne en accès SQL brut pour les registres : les registres de 02-02 et 05-01 s'appuient dessus, mais le contrat document/KV reste le seul exposé (échange du moteur possible, arch. 15 §3.1).
- Les migrations internes touchent la source de vérité des états : jamais de migration destructive sans sauvegarde préalable vérifiée.
- La purge (DATA-001) est irréversible : exiger le flag explicite dès l'API interne, pour que la future UI ne puisse pas « hériter » d'une purge facile.
- Attention aux liens symboliques dans les espaces plugins : l'isolation doit être validée sur les chemins résolus, pas seulement lexicaux.
- `data/plugins/<id>/` doit être créée même pour un plugin `InstalledInvalid` : les données existent dès l'installation (elles survivent au dossier).
