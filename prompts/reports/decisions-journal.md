# Journal consolidé des décisions — Orbit

**Produit et tenu à jour par** : prompts 00-02 et 00-03 · **Dernière mise à jour** : 2026-11-29 · **Autorité** : ce journal référence et consolide les décisions ; en cas de contradiction, ARCH-008 s'applique (le journal d'architecture fait foi sur ses propres entrées).

**Contexte** : l'audit 00-01 a établi que toutes les questions ouvertes initiales (OQ-01..15, UI-OQ-01..05, UI-EVOL-01..05, TQ-01..10, DEC-P01..13) avaient déjà été arbitrées par le commanditaire le **2026-11-28** et enregistrées dans les journaux des documentations. Ce fichier consolide ces arbitrages (§1), enregistre les décisions nouvelles prises le 2026-11-29 à la suite de l'audit (§2), liste les décisions restées ouvertes avec leur échéance (§3) et pointe les corrections documentaires proposées (§4). Chaque prompt vérifie ici les décisions dont il dépend avant d'agir.

---

## 1. Décisions héritées — VALIDATED (commanditaire, 2026-11-28)

### 1.1 Architecture — DEC-P (recommandations validées en bloc)

| ID | Décision | Source |
|---|---|---|
| DEC-P01 | Framework web : FastAPI (ASGI, Uvicorn) | arch. README §4.1, 10 §2 |
| DEC-P02 | Modèle d'exécution : asyncio, boucle unique ; handlers sync via executor avec timeout | arch. 09 §2 |
| DEC-P03 | Manifeste YAML (`orbit.plugin.yaml`) validé par JSON Schema | arch. 05 |
| DEC-P04 | Bus d'événements : pub/sub mémoire, typé, hiérarchique, sans broker en v1 | arch. 03 §5 |
| DEC-P05 | Stockage : SQLite managé par le Core, un fichier par plugin, API document/KV dans le SDK | arch. 15 §3 |
| DEC-P06 | Configuration TOML (`config/orbit.toml` + par plugin), schémas au manifeste, validation pydantic | arch. 15 §2 |
| DEC-P07 | IPC subprocess : JSON-RPC 2.0 sur stdio (`orbit.ipc/1`), Host Agent fourni par le SDK | arch. 09 §4 |
| DEC-P08 | Identité des plugins : id immuable + jeton d'identité émis par le Core, injecté par les proxys | arch. 12 §4, 17 §7 |
| DEC-P09 | Persistance des registres/permissions : base SQLite interne `data/core/orbit.db`, source de vérité unique | arch. 11, 15 §6 |
| DEC-P10 | Versionnage SemVer 2.0.0 (Core, SDK, plugins, contrats) + plages de compatibilité au manifeste | arch. 18 |
| DEC-P11 | Surveillance : heartbeat plugin + mesure de lag asyncio (best-effort in-process) | arch. 16 |
| DEC-P12 | Outils natifs via le contrat standard des outils de plugin (fournisseur virtuel `core`) | arch. 14 |
| DEC-P13 | Contrats d'interface : toute consommation passe par un contrat standardisé, le Core assure l'intermédiation | arch. 01, 11 §1.1 |

### 1.2 Architecture — OQ tranchées (DEC-V20..V32)

| ID | Question | Décision (option retenue) |
|---|---|---|
| OQ-01 (DEC-V20) | Version minimale de Python | **Python 3.12** (Core, SDK, plugins) |
| OQ-02 (DEC-T01) | Framework frontend de l'UI Host | **Vue 3 + TypeScript + Vite** (voir 1.4) |
| OQ-03 (DEC-V21) | Distribution des plugins v1 | **Dossier brut + import d'archive zip** (manifeste vérifié avant extraction) ; registre post-v1 |
| OQ-04 (DEC-V22) | Signature/provenance v1 | **Empreinte SHA-256 journalisée** dans l'AuditLog ; installation sans provenance vérifiable uniquement en mode dev, avec avertissement ; signatures éditeur v2 |
| OQ-05 (DEC-V23) | Authentification API v1 | **Jeton local** (loopback, généré au premier lancement) + **clés d'API nommées** révocables dans l'UI ; OAuth2/OIDC post-v1 |
| OQ-06 (DEC-V24) | Persistance des événements | **Bus mémoire + journal borné** (rejeu, analyse) ; `IEventBus` conçu pour persistance sélective ; broker externe reporté |
| OQ-07 (DEC-V25) | Secrets | **Keyring OS** avec repli fichiers chiffrés par le Core ; frontière SDK `ctx.secrets` ; Vault hors échelle v1 |
| OQ-08 (DEC-V26) | Hot-reload | **Stop gracieux → unload → rechargement complet du dossier** ; mode développeur optionnel ; pas d'`importlib.reload` |
| OQ-09 (DEC-V27) | Outils natifs v1 | **Périmètre moyen** (dates, données structurées, infos système, HTTP sortant, fichiers sandboxés, compression) ; **pas d'exécution de commandes en v1** ; trois niveaux d'autorisation par outil (refusé / approbation à chaque accès / auto-accepté) |
| OQ-10 (DEC-V28) | Multi-instance/utilisateur | **Un Orbit par utilisateur** ; plusieurs accès simultanés possibles (principals par accès, DEC-T07/T08) ; évolution par champ `realm` |
| OQ-11 (DEC-V29) | Gouvernance du catalogue de contrats | **Hybride évolutif** : contrats techniques détenus par le Core, contrats fonctionnels émergent en capacités `generic` puis standardisés |
| OQ-12 | Format des contrats d'interface | **DIFFÉRÉE** — conception dédiée (voir §2, DEC-J04) ; obligatoirement tranchée avant 05-01 |
| OQ-13 (DEC-V30) | Résolution multi-fournisseurs | **Choix explicite de l'utilisateur par consommation**, politiques optionnelles ; mécanisme technique à définir en conception (voir §2, DEC-J04) |
| OQ-14 (DEC-V31) | Granularité des autorisations | **Grant par contrat** + notification/confirmation à la substitution de fournisseur ; vérification à chaque invocation sur la capacité invoquée (CAP-009, PERM-003). ⚠ arch. 12 §1 non resynchronisée (voir corrections documentaires) |
| OQ-15 (DEC-V32) | Universalisation des contrats | **Principe universel, rythme service par service** en conception (coût d'indirection vérifié, P6) ; clients externes postérieurs à DEC-V23 |

Décisions fondatrices antérieures : **DEC-V01..V19** (langage Python, in-process par défaut, subprocess optionnel, dépendances hybrides, pas de Dependency Manager, zéro métier, serveur HTTP unique, plugin = dossier, watcher, install ≠ activation, permissions non restrictives, découverte ≠ autorisation, pas de communication directe inter-plugins, MCP passerelle centralisée, catalogue d'outils, données séparées, threads internes, UI = design system) — journal arch. README §4.1.

### 1.3 Technology — DEC-T01..T16 (TQ-01..10 toutes tranchées)

| ID | Décision |
|---|---|
| DEC-T01 | Frontend **Vue 3 + TypeScript + Vite** (web et desktop) |
| DEC-T02 | **API commune** à tous les clients ; API spécifique à un client = justification documentée |
| DEC-T03 | Client desktop : **Tauri 2**, frontend partagé, Rust limité au shell |
| DEC-T04 | **Le Core sert les fichiers statiques** de l'UI web ; le desktop embarque ses assets |
| DEC-T05 | **WebSocket unique** `/api/core/events`, multiplexé, filtré par permissions côté Core |
| DEC-T06 | Android : **Kotlin natif** (piste privilégiée, aucun développement à ce stade) |
| DEC-T07 | **Multi-clients simultanés** : sessions indépendantes, états reconstruits par GET |
| DEC-T08 | **Session serveur par accès** (principal), cookie httpOnly SameSite, expiration glissante (~7 j), révocation individuelle/par principal fermant immédiatement les WebSocket ; origines Core + Tauri |
| DEC-T09 | Exposition réseau v1 : **loopback par défaut + LAN possible sans TLS** (activation explicite `[server]`) ; TLS post-v1 obligatoire pour l'accès Internet distant |
| DEC-T10 | Rendu des pages de plugins : **descriptif déclaratif JSON rendu par le Host** avec les composants du design system, isolation CSS ; aucun HTML/JS arbitraire du plugin. ⚠ Spécification détaillée manquante — voir §2, DEC-J01 |
| DEC-T11 | Démarrage/arrêt du Core par le desktop : **sidecar Tauri** |
| DEC-T12 | UX sous 1024 px : **invite d'agrandissement en v1**, layout mobile post-v1 |
| DEC-T13 | Reconnexion : **curseur + rejeu borné** (journal DEC-V24), rattrapage par GET sinon |
| DEC-T14 | Notifications hors session en v1 : **aucune** |
| DEC-T15 | Canal d'événements v1 : **spécification minimale** (enveloppe `{seq, type, ts, payload}`, heartbeat ~30 s, tampon borné, CSP) ; MQTT réexaminé post-v1 |
| DEC-T16 | Mise à jour desktop : **manuelle en v1** |

Source : `documentation/technology/10-technology-decisions.md`, `11-open-questions.md`.

### 1.4 UI — décisions et évolutions (toutes validées au 2026-11-28)

| ID | Décision |
|---|---|
| UI-DEC-V01..V08 | Contraintes du mandat UI (pages natives + plugins, nav latérale, recherche globale, enregistrement via manifeste, retrait à la désactivation, notifications natives, cibles validées, design system) |
| UI-DEC-V09 | **Aucun contrôle de thème en v1** (Dark Hybrid seul) ; contrôle en Paramètres > Interface post-v1 |
| UI-DEC-V10 | **Pas d'écran de connexion** en v1 (jeton local, principal `user`) ; gestion des clés d'API nommées dans Paramètres > Accès |
| UI-DEC-V11 | **Cinquième groupe « Écosystème »** de la recherche en v1 (révise UI-DEC-P08) |
| UI-DEC-P01..P10 | Décisions UX/UI du Core UI validées en bloc (5 sections de navigation, routes natives réservées, `Degraded` rendu `running` + warning (P03), masquage vs désactivation (P04), modale critique des demandes (P05), 3 priorités (P06), persistance orbit.db + NotificationCenter (P07), groupes de recherche (P08, révisée V11), pas de fenêtre secondaire (P09), permission de vue au manifeste (P10)) |
| UI-OQ-01..05 | Toutes tranchées (UI-DEC-V09, UI-DEC-V10, DEC-T12, UI-DEC-V11, DEC-T05) |
| UI-EVOL-01 | **NotificationCenter** : composant du Core, notifications/demandes persistées dans `data/core/orbit.db` — reporté en arch. 03 §1/§3 |
| UI-EVOL-02 | **`notify.request` + `search.register`** ajoutés au contrat `orbit.ui` — reportés en arch. 07 §3.10 et `design-system/plugins/component-api.md` §2 |
| UI-EVOL-03 | **`ui.navigation[].permission` + `ui.notifications[].targets`** ajoutés au manifeste — reportés en arch. 05 §2/§3 |
| UI-EVOL-04 | **Shared Components** (Ref Display, Consumer Access List, Request Card) au catalogue — `design-system/components/shared.md` |
| UI-EVOL-05 | **Séquences `g`+touche figées** (`g d`, `g p`, `g l`) — KEYB-002 du design system |

---

## 2. Décisions tranchées le 2026-11-29 (suite à l'audit 00-01)

| ID | Décision | Statut | Justification | Impact sur la feuille de route |
|---|---|---|---|---|
| DEC-J01 | **Spécification du descriptif déclaratif des vues de plugins** (AUD-001) : la décision de mécanisme DEC-T10 est inchangée ; la spécification détaillée (schéma versionné type `orbit.view/1`, composants autorisés du catalogue, props sérialisables, liaisons de données/événements, validation) est produite par un **nouveau prompt intercalé 03-06**, exécuté après 03-02 et avant la phase 04. Livrable : `prompts/reports/view-descriptor-spec.md`, proposé ensuite pour intégration aux documentations de référence. | VALIDATED | La phase 04 (04-07, vertical slice) en dépend ; le socle SDK (03-02) doit exister pour contracter le descriptif. | 04-07 a désormais pour prérequis **03-06 VALIDATED** ; le restant de la phase 04 est inchangé. |
| DEC-J02 | **Isolation CSS des vues de plugins : Shadow DOM** (AUD-019). PLUGIN-ISO-001 acceptait deux mécanismes ; le Shadow DOM est retenu (isolation la plus forte, alignée avec le test de non-fuite V-34). `data-plugin` scoping reste le repli documenté si une limite de webview (phase 13) l'impose. | VALIDATED | Sécurise le rendu déclaratif et le test V-34 ; évite une décision au milieu de 04-07. | 03-06 et 04-07 l'appliquent. |
| DEC-J03 | **Persistance des préférences UI côté Core, dans `orbit.db`** (AUD-018) : les préférences par utilisateur/vue de LAYOUT-014 (sidebar, onglet actif, filtres, tris, densité, polling, panneaux) sont stockées dans la base interne du Core, exposées par une API d'administration (`/api/core/preferences`). Cohérent avec DEC-T07 (multi-clients : un client retrouve ses préférences). | VALIDATED | LAYOUT-014 (MUST) exigeait la persistance sans en fixer le support ; le support Core est le seul cohérent avec le multi-clients. | 04-01 (scaffold), 04-04 (API admin) et 01-06 (schéma de `orbit.db`) l'intègrent. |
| DEC-J04 | **Conception du format des contrats d'interface (OQ-12) et du mécanisme de résolution multi-fournisseurs (DEC-V30)** : lancée en parallèle des phases 01–02 via le **nouveau prompt 00-04** (livrable : `prompts/reports/interface-contracts-design.md`). **Obligatoirement VALIDATED avant 05-01** ; le prompt 03-01 (SDK `ctx.capabilities`) s'appuie sur le principe mais peut démarrer sans le format (signatures révisées en conception, rétrocompatible SemVer). | VALIDATED (lancement) | OQ-12 était la seule question non tranchée ; les phases 01–02 n'en dépendent pas. | 00-04 ajouté à la feuille de route ; 05-01 a pour prérequis 00-04 VALIDATED. |
| DEC-J05 | **Corrections documentaires : traitement en batch** (AUD-003..014) : la liste des propositions est centralisée dans `prompts/reports/documentation-corrections.md` ; elles sont **appliquées uniquement après validation explicite du commanditaire** (les documentations restent intouchables sans elle). Les prompts d'implémentation rencontrent l'état courant des documents : toute divergence est signalée dans le compte rendu du prompt concerné. | VALIDATED (méthode) | Une passe unique est moins coûteuse et plus traçable que des corrections éparses. | Phase 01 peut démarrer avant l'application des corrections ; les résidus sont suivis dans le fichier des propositions. |
| DEC-J06 | **Fondation logging : stdlib Python + handlers structurés** (arch. 02 §5, statut PROPOSED non consigné au journal) : `LoggingSystem` basé exclusivement sur la stdlib (logging + handlers JSON/console), sans dépendance tierce ; tranché à l'exécution du prompt 01-05. Rotation par taille (10 Mio × 5) + rétention par âge (`logs.retention_days`). | VALIDATED | Portable, testable, zéro dépendance ; conforme à l'option documentée arch. 02 §5. | Prompt 01-05 exécuté sur cette base ; extension facultative du schéma `[logs]` (niveaux par logger, hot-reload) différée. |
| DEC-J07 | **Persistance du PluginRegistry : table SQL dédiée** (prompt 02-02, ambiguïté entre sa tâche 1 et son critère 1) : le registre persiste dans une table `plugin_registry` dédiée (migration v3 de `orbit.db`, colonnes explicites, arch. 15 §6) plutôt que via la couche document/KV ; CORE-003 reste appliqué (le registre ne dépend que du stockage). Par ailleurs, `Paused` est retenu parmi les états persistants, conformément à arch. 06 §1.1 (source de vérité) — le texte « six états persistants » du prompt 02-02 est corrigé de fait. | VALIDATED | La tâche 1 du prompt et arch. 15 §6 prescrivent la table dédiée ; arch. 06 §1.1 liste sept états persistants dont `Paused`. | 02-02 exécuté sur cette base ; les prompts consommateurs (02-04, 04-06) l'appliquent. |

---

## 3. Décisions restées ouvertes (RESTE-OPEN, avec échéance)

| Sujet | ID | Échéance | Note |
|---|---|---|---|
| Bibliothèques headless tierces (comportement/a11y sans rendu visuel) autorisées ou non dans l'UI Host | — (AUD-028) | **Avant 04-02** | COMP-USE-001/CUI-1601 interdisent tout composant visuel tiers ; l'usage de primitives headless (ex. gestion de focus, virtualisation) est compatible en principe mais doit être confirmé par le commanditaire. Recommandation : autorisées, listées dans `development-conventions.md`. |
| Emplacement du home Orbit sous Windows (`%APPDATA%\orbit`) | point mineur, arch. 19 | **Confirmé le 2026-11-29 (01-01)** | Défaut retenu : `%APPDATA%\orbit` ; consigné dans le README et la constante `DEFAULT_ORBIT_HOME_WINDOWS` de `orbit.core`. La résolution effective reste à 01-02. |
| Valeurs des quotas par défaut (12 §8 : ~100/min) | point mineur | **06-01** | Mécanisme défini ; valeurs à calibrer en usage réel. |
| Dashboard en polling 30 s vs flux WebSocket (CUI-402/DASH-005 vs DEC-T05) | — (AUD du rapport 00-01) | **Assumé** | Incohérence de mécanisme documentée et non justifiée ; conservée en v1 (la fourchette de polling est réglable 5–300 s) ; à réexaminer à 04-05 si l'activity feed en souffre. |
| Workers Uvicorn multiples (arch. 10 §2.3) vs processus unique (arch. 02 §1, STOR-002) | — (AUD-018 du rapport 00-01) | **01-02** | v1 : **un seul processus** (aligné DEC-P02 et STOR-002) ; la phrase « workers multiples si besoin » n'est pas appliquée en v1 et le mécanisme éventuel post-v1 est renvoyé à une conception dédiée. |
| Accès SQL direct dans le SDK (v2), migrations déclarées au manifeste (v2), webhooks/hooks CLI (post-v1), registre de plugins (post-v1), signatures éditeur (v2), TLS (post-v1), push notifications (post-v1), auto-update desktop (post-v1), thème clair (post-v1), OAuth2/OIDC (post-v1), layout mobile (post-v1) | points documentés | post-v1 | Hors périmètre v1, journalisés dans les documentations sources. |

---

## 4. Corrections documentaires (APPLIQUÉES le 2026-11-29)

Les 33 propositions de [`documentation-corrections.md`](documentation-corrections.md) (A1..A11, B1..B5, C1..C14, D1..D3) ont été **appliquées en bloc** le 2026-11-29, sur feu vert du commanditaire (DEC-J05). Les documentations sont donc resynchronisées sur le présent journal ; les écarts mineurs assumés (A1 : OQ-14 marquée TRANCHÉE au paragraphe multi-fournisseurs de 11 §1.1 ; A3 : insertion en « 10 §10bis » sans renumérotation) sont décrits dans l'historique git. Toute nouvelle correction repart du processus DEC-J05 (proposition → validation → application).

---

## 5. Décisions de la phase 15 (2026-12-18)

| ID | Décision | Statut | Justification | Impact sur la feuille de route |
|---|---|---|---|---|
| DEC-J08 | **Mode web des vues de plugins** : le rendu déclaratif (`orbit.view/N`) reste le défaut ; une vue peut être déclarée `renderer: web` au manifeste, avec assets statiques possédés par le plugin servis par le Core, montée dans une **iframe sandboxée à origine opaque** (`allow-scripts` seul, sans `allow-same-origin`, sans navigation de premier niveau, sans popups/modales/téléchargements), et reliée au Host par le pont `orbit.ui.bridge/1` (`postMessage` + `MessageChannel`, validation de `event.source`, refus par défaut, permissions des services sous-jacents réutilisées). Le Host n'exécute jamais le code du plugin dans son contexte. L'accès aux assets est authentifié par un **ticket de session** court, opaque, lié à `(plugin_id, view_id)`, révocable, qui n'ouvre que la lecture des assets. DEC-T10 est précisée, pas annulée. Arbitrages associés : `web.*` en `apiVersion: 1` ; nœud `Chart` ajouté à `orbit.view/2` et composant DS proposé ; `config:write` sur grant explicite ; `frame-ancestors` limité aux origines du Host (Core + Tauri déclarées) ; `connect-src 'none'`. | VALIDATED (commanditaire, 2026-12-18) | Besoin réel d'écrans riches (graphiques, formulaires, pages métier) au-delà du catalogue fermé ; l'isolation par origine opaque empêche l'accès au DOM, au stockage et au jeton du Host ; le mode déclaratif reste le défaut et n'est pas modifié. | 15-02..15-05 implémentent le mode web ; 15-06..15-10 enrichissent le déclaratif ; 15-11 valide les deux modes. Spécification : `prompts/reports/15-01-plugin-web-ui-spec.md`. |

---

*Référentiel pour tous les prompts : chaque prompt dont la colonne Prérequis cite une décision vérifie son statut ici avant d'agir.*
