# Rapport 00-01 — Audit croisé des documentations Orbit

**Prompt** : 00-01 · **Date** : audit réalisé à l'état du dépôt `main` (HEAD `15e81da`, arbre propre) · **Statut proposé** : VALIDATED (soumis à revue humaine)

---

## 1. Synthèse exécutive

L'audit croisé couvre les **quatre** ensembles documentaires (`architecture/`, `ui/`, `design-system/`, `technology/` — le quatrième, absent du périmètre initial du prompt, est intégré car il porte des décisions VALIDATED que l'architecture elle-même cite) et l'état réel du dépôt (aucun code).

**Conclusion générale** : la documentation est dense, traçable et largement auto-cohérente. Toutes les décisions ouvertes listées par le prompt (OQ-01..15, UI-OQ-01..05, UI-EVOL-01..05, TQ-01..10, DEC-P01..13) ont **déjà été arbitrées par le commanditaire le 2026-11-28** et reportées dans les journaux et documents sources — l'audit les a vérifiées plutôt que re-découvertes. Les évolutions UI-EVOL-01..05 sont effectivement reportées dans leurs documents sources (vérifié point par point).

**Trois chantiers de conception restent requis avant l'implémentation** (aucun n'est un blocage pour démarrer les phases 01–02) :

1. **Le descriptif déclaratif des vues de plugins (DEC-T10) n'est spécifié nulle part** : la décision est tranchée (« descriptif déclaratif JSON rendu par le Host »), mais ni le schéma JSON, ni les composants autorisés, ni les liaisons de données n'existent — dans `ui/15`, `architecture/07 §3.10` ni `design-system/plugins/component-api.md` (dont l'exemple est d'ailleurs un builder impératif, contradictoire dans l'esprit). **C'est la décision manquante la plus structurante pour la phase 04** (prompt 04-07), comme le pressentait le prompt 00-01 §12.
2. **OQ-12 (format des contrats d'interface) est DIFFÉRÉE à une conception dédiée** : elle bloque le Capability System, la déclaration `contract` du manifeste, les signatures SDK `ctx.capabilities`, et les décisions DEC-V30/V31 (mécanisme de résolution multi-fournisseurs non défini).
3. **Le canal d'événements `/api/core/events` (DEC-T05/T15) n'existe pas dans l'ensemble architecture** : spécifié uniquement côté `technology/07`, la doc `architecture/10` ne le mentionne pas — risque de divergence pour la phase 04 (prompt 04-04).

Enfin, la vague de validation du 2026-11-28 a laissé des **registres de règles et références non resynchronisés** (statuts PROPOSED périmés, SEARCH-002 « quatre vs cinq groupes », DEC-V31 contredite par `12 §1`, OQ citées alors qu'elles sont tranchées) : aucune contradiction de fond, mais une passe de traçabilité est recommandée via propositions soumises à validation (les documentations restant intouchables).

**Nombre de constats** : 27 — 2 incohérences bloquantes, 13 non bloquantes, 5 décisions manquantes ou à trancher, 5 améliorations proposées, 4 risques techniques (voir §4).

---

## 2. Méthode et périmètre

- **Prérequis vérifiés** : les ensembles `architecture/` (README + 01–19), `ui/` (README + 01–19), `design-system/` (README + 45 fichiers) sont présents et lisibles. Aucun code applicatif dans le dépôt (confirmé : seuls `documentation/`, `prompts/`, fichiers Sublime). Un quatrième ensemble, `technology/` (README + 01–11 + `tokens.json` côté design system), porte les décisions `DEC-T*` ; il est **cité par le journal d'architecture lui-même** (DEC-T01, DEC-T08..T16) et a donc été intégré à l'audit. Écart de périmètre signalé, pas de correction de prompt proposée ici (rôle de 00-03).
- **Lecture intégrale** des trois ensembles principaux (~230 Ko + ~3 700 lignes) et de `technology/` (intégralement, 13 fichiers). Croisements vérifiés par recherche d'identifiants dans les quatre ensembles.
- **Aucune documentation modifiée** : `git status` propre, `git diff HEAD -- documentation/` vide. Le présent rapport est le seul fichier créé.

---

## 3. État des décisions (mise à jour par rapport au prompt 00-01)

Le prompt 00-01 partait de « 19 VALIDATED, 12 PROPOSED, 10 OPEN ». État réel vérifié :

| Ensemble | État vérifié |
|---|---|
| Architecture | `DEC-V01..V32`, `DEC-P01..P13` **VALIDATED** (validation en bloc 2026-11-28). OQ-01..15 : **14 tranchées**, **OQ-12 DIFFÉRÉE** (conception dédiée avant Capability System). Points mineurs restés OPEN : home Windows (`%APPDATA%/orbit`), valeurs de quotas par défaut, SQL direct SDK (v2), migrations déclarées au manifeste (v2), webhooks/hooks CLI (post-v1). |
| UI | `UI-DEC-V01..V11`, `UI-DEC-P01..P10` **VALIDATED** ; UI-OQ-01..05 **TRANCHÉES** (UI-DEC-V09/V10/V11, DEC-T05, DEC-T12) ; **UI-EVOL-01..05 VALIDÉES et reportées** dans leurs sources (vérifié : NotificationCenter en arch. 03 §1/§3 ; `notify.request`/`search.register` en arch. 07 §3.10 + `component-api.md` §2 ; `ui.navigation[].permission` et `ui.notifications[].targets` en arch. 05 §2–3 ; Shared Components en `components/shared.md` ; KEYB-002 figé `g d`/`g p`/`g l`). |
| Technology | `DEC-T01..T16` **VALIDATED** (TQ-01..10 toutes tranchées). |
| Design system | Cohérent avec les décisions ci-dessus ; registre central non resynchronisé sur deux points (AUD-008). |

**Implication pour 00-02** : le prompt 00-02 tel que rédigé (« trancher avec le commanditaire toutes les décisions PROPOSED et OPEN ») est **largement déjà réalisé**. Il devrait être recentré sur : (a) la vérification et l'enregistrement formel du journal consolidé, (b) les décisions réellement restantes listées en §5 ci-dessous. C'est une proposition de correction de feuille de route — rôle du prompt 00-03, signalé ici.

---

## 4. Constats

Catégories : **BLOC** (incohérence bloquante) · **NB** (non bloquante) · **DÉC** (décision manquante/à trancher) · **AMÉL** (amélioration proposée) · **RISK** (risque technique). Chaque constat cite les documents concernés.

### 4.1 Incohérences bloquantes

| ID | Description | Documents | Impact | Recommandation |
|---|---|---|---|---|
| AUD-001 | **Le descriptif déclaratif des vues de plugins n'est spécifié nulle part.** DEC-T10 (VALIDATED) tranche le *mécanisme* (« descriptif déclaratif JSON servi via l'API, rendu par le Host avec les composants du design system, isolation CSS ») mais aucun document ne définit : le schéma JSON du descriptif, la liste des composants/nœuds autorisés, les props sérialisables, le mécanisme de liaison de données et d'événements. `ui/15` ne décrit que l'enregistrement/retrait (CUI-1501..1508) ; `architecture/07 §3.10` renvoie à `component-api.md` « pour le contrat détaillé », qui ne le fournit pas et dont l'exemple §3 est un builder **impératif** JS (contradictoire avec un rendu déclaratif côté Host). DEC-T10 n'est cité dans **aucun** document ui/. | `ui/15` · `architecture/07 §3.10` · `design-system/plugins/component-api.md` · `technology/10 (DEC-T10)` | **Bloque 04-07 (intégration des vues de plugins) et la vertical slice 04-08.** | Conception dédiée (nouveau document ou extension de `component-api.md` + `architecture/07`) : schéma du descriptif, composants autorisés, bindings, validation, isolation CSS retenue (voir AUD-023). À mener avant 04-01/04-07. |
| AUD-002 | **OQ-12 — format des contrats d'interface — DIFFÉRÉE**, conception technique dédiée requise avant implémentation du Capability System. En l'état : le CapabilityRegistry ne peut pas stocker le catalogue des contrats, le manifeste ne peut pas déclarer `contract` de façon vérifiable, les signatures `ctx.capabilities.*` du SDK resteront nominatives, et DEC-V30 (résolution multi-fournisseurs, mécanisme non défini) et DEC-V31 (grant **par contrat**) ne sont pas implémentables telles quelles. | `architecture/19 §OQ-12` · `11 §1.1/§2` · `05 §1` · `07 §2 (SDK-006)` · `18 §2.2` | **Bloque la phase 05 (registres) en partie, et conditionne le SDK (03-01) et les phases 06–08.** Les phases 01–02 et le socle SDK ne sont pas impactés. | Lancer la conception du format (contraintes : compat vérifiable avec 18, indépendance in-process/subprocess, gouvernance DEC-V29) en parallèle des phases 01–02, au plus tard avant 05-01. Décision du commanditaire requise sur le calendrier (voir §5). |

### 4.2 Incohérences non bloquantes

| ID | Description | Documents | Impact | Recommandation |
|---|---|---|---|---|
| AUD-003 | **Contradiction DEC-V31 vs `12 §1`** : le journal (README §4.1, 19 §OQ-14) tranche « grant par contrat + notification à la substitution », mais `12 §1` écrit encore « Ce choix n'est pas tranché à ce stade » et `11 §1.1` renvoie à OQ-14 comme ouverte. ARCH-008 impose le journal comme autorité. | `architecture/README §4.1` · `11 §1.1` · `12 §1` | Implémenteurs de la phase 05 exposés à suivre le mauvais texte. | Proposition de correction de `11`/`12` (alignement sur DEC-V31) — soumise à validation humaine. |
| AUD-004 | **`15 §6` (contenu de `orbit.db`) ne liste pas les notifications/demandes d'action**, pourtant promises à cette base par UI-EVOL-01 (reportée en `03 §1`) et UI-DEC-P07. Mise à jour oubliée lors du report. | `architecture/15 §6` · `03 §1` · `ui/13 §5` | Le StorageManager de 01-06 pourrait omettre ces tables. | Proposition de mise à jour de `15 §6` ; en attendant, le prompt 01-06 (et 09-01) doit prévoir les tables du NotificationCenter dans `orbit.db`. |
| AUD-005 | **Le WebSocket `/api/core/events` n'existe pas dans l'ensemble architecture** : spécifié uniquement dans `technology/07 §2` (DEC-T05/T15) ; `architecture/10` (ApiGateway) ne le mentionne pas et ne renvoie pas au journal technology. | `technology/07 §2`, `technology/10` · `architecture/10` | Risque de divergence entre la passerelle HTTP (10) et le canal d'événements ; le prompt 04-04 n'a pas d'ancrage dans l'ensemble architecture. | Proposition de renvoi dans `10` (nouvelle sous-section ou renvoi à technology/07) ; à défaut, le prompt 04-04 doit citer explicitement DEC-T05/T13/T15 comme spécification. |
| AUD-006 | **SEC-008 cité mais non défini** : `ui/13 §1` (« traité comme donnée (SEC-008) ») et CUI-1302 (« jamais d'URL cliquable non validée (SEC-008) »). N'existe ni dans `architecture/17` (SEC-001..006) ni ailleurs. Probable doublon de SEC-006 (contenu tiers = donnée). | `ui/13` · `architecture/17` | Référence morte dans une règle de sécurité. | Proposition : remplacer SEC-008 par SEC-006 ou créer SEC-008 dans `architecture/17` — au choix du commanditaire. |
| AUD-007 | **Registres de règles CUI périmés après la vague de validation** : CUI-203 (02), CUI-301/307/310/312/318 (03), CUI-501 (05), CUI-1602 (16) — corps VALIDATED (UI-DEC-P0x/V1x, UI-EVOL-0x), registre resté PROPOSED. De plus le registre de CUI-307 dit « quatre groupes SEARCH-002 » alors que le corps et le design system disent cinq. | `ui/02, 03, 05, 16` (registres) | Risque qu'un implémenteur lise le registre et applique l'ancien état. | Passe de resynchronisation des registres (proposition validée en bloc). |
| AUD-008 | **Divergences internes au design system** (toutes mineures mais cumulatives) : (a) SEARCH-002 « quatre groupes » dans le registre central README §6 vs « cinq » dans `patterns/keyboard-and-search.md` (UI-DEC-V11 non resynchronisée) ; (b) seuil de virtualisation > 200 (DATA-001/V-22, MUST) vs TABLE-008 (même seuil, SHOULD) vs LOG-005/STREAM-002 (> 500, citant TABLE-008 à tort) ; (c) skeletons : 3–5 items/`radius.md` (EMPTY-002) vs `radius.sm` (SKEL-001) vs 6 items (FEED-003) ; (d) bouton d'empty state : primaire autorisé (EMPTY-003) vs Secondary imposé (COMP-EMPTY-001) ; (e) durée des toasts d'erreur : 5 s (TOAST-002) vs 8 s min (ERR-005) vs 8 s (ASYNC-005) ; (f) doublons de définition ANIM-002≡ANIM-007, UX-002≡ANIM-006 ; (g) exemples de Shared Components divergents (integration.md : « Agent Card, PR Row » vs shared.md : Ref Display, Consumer Access List, Request Card) ; (h) BTN-005 cite ANIM-011 (mauvaise règle) ; (i) `type.heading.sm` inexistant (shared.md) ; (j) `color.graphite.500` consommé directement (EMPTY-003), contredit TOKEN-001 ; (k) « chips » de filtres (DATA-003/006) et bouton flottant « Resume follow » (DATA-005) hors catalogue ; (l) SHARED-001/002 absents du registre central, compte « 434 règles » inexact. | `design-system/` (README, components/, patterns/, foundations/) | Coût d'implémentation 04-02 : chaque divergence se retrouve au moment d'écrire le composant. | Passe d'harmonisation (proposition en bloc, décision du commanditaire sur chaque choix — p. ex. 5 s vs 8 s, 200 vs 500). |
| AUD-009 | **Énumération des états ambiguë** : `06 §1.1/§1.2` (6 états persistants + transitoires) omet `Paused` des tableaux alors qu'il est utilisé dans la machine à états (§2, §1.3) — ~15 états au total. Les « 9 états canoniques » de `16 §7` sont l'ensemble **UI** (STATUS-001) ; l'articulation 15 états ↔ 9 états n'est tabulée que dans `ui/05 §1` (CUI-501), qui n'explicite pas `Absent` (non rendu). | `architecture/06 §1–2` · `architecture/16 §7` · `ui/05 §1` | Risque d'implémentation de la machine à états (02-04) avec un inventaire incomplet. | Proposition : ajouter `Paused` aux tableaux de `06 §1` et une ligne `Absent = non rendu` à CUI-501. Pour 02-04, l'inventaire complet à retenir est listé dans le compte rendu. |
| AUD-010 | **`runtime.cpu_heavy` (09 §2.1) absent de la référence des champs du manifeste (05 §3) et du JSON Schema** — champ de contrat non déclaré côté manifeste, alors que `additionalProperties: false` le rejetterait. | `architecture/09 §2.1` · `05 §3/§4` | Bug de spécification du manifeste pour 02-01/02-05. | Proposition : ajouter le champ à `05 §3` et au schéma. |
| AUD-011 | **JSON Schema du manifeste non démontré** : `05 §4` est un extrait illustratif (apiVersion/id/version/orbit/entry/runtime) ; l'affirmation « capabilities, ui, config, permissions : définis intégralement dans le schéma v1 » n'est pas vérifiable dans la documentation (ni `ui.navigation[].permission` ni `ui.notifications[].targets` n'y sont visibles). | `architecture/05 §4` | Risque pour 02-01 : le schéma devra être écrit intégralement à l'implémentation — c'est possible mais doit être assumé comme travail de 02-01. | Le prompt 02-01 doit prévoir la rédaction intégrale du schéma ; proposer un renvoi documentaire clair. |
| AUD-012 | **Références et statuts périmés** : (a) dans `architecture/` : OQ-07 au lieu de DEC-V25 (04 §4, 15 §2.3, 13 §4, 17 §4, 02 §3), OQ-05 au lieu de DEC-V23 (02 §4.2, 13 §3.1), OQ-01 au lieu de DEC-V20 (02 §5), OQ-06 au lieu de DEC-V24 (03 §5.2) ; PERM-007 et quotas restés PROPOSED en registre bien qu'exigences ; (b) dans `technology/` : `01 §1` marque « UI web : PROPOSED » et « desktop : PROPOSED » alors que DEC-T01/T03 sont VALIDATED ; `03 §1` marque FastAPI « PROPOSED » alors que DEC-P01 est VALIDATED au journal ; MON-004 (16 §4) et STOR-003 (15 §3.2) définies dans le corps mais absentes des registres de règles ; coquille « plugins d'Outor » (14 §1). | `architecture/` (02, 03, 04, 13, 14, 15, 16, 17) · `technology/01, 03` | Traçabilité ; ARCH-008 suggère le journal comme autorité — aucun impact de fond. | Passe de resynchronisation des références (proposition en bloc). |
| AUD-013 | **Références mortes / non synchronisées côté UI** : (a) CUI-206 (02) renvoie à « 12 §5 » pour un mode split de vues de logs qui n'existe pas dans `ui/12` ; (b) `18 §4` décrit encore les séquences `g`+touche comme « proposition à figer » alors qu'UI-EVOL-05 les a figées dans KEYB-002 ; (c) DEC-T10 et DEC-T15 (transport) ne sont cités dans aucun document ui/. | `ui/02, 12, 18` · `technology/10` | Confusion possible pour l'implémenteur de 04-03/04-10. | Propositions de correction ciblées (CUI-206, 18 §4) + ajout des citations DEC-T10/T15 dans `ui/15`/`ui/02`. |
| AUD-014 | **Traçabilité des décisions incomplète** : DEC-V16 annoncée « 14 » (absente de `14`), DEC-V18 (« 09 »), DEC-V19 (« 05, 07 »), DEC-P11 (« 16 »), DEC-V24 (« 03 ») — contenu présent thématiquement mais identifiant non cité. | `architecture/README §4.1` + documents cités | Coût de vérification accru ; aucun fond. | Resynchronisation lors de la passe AUD-012. |

### 4.3 Décisions manquantes ou à trancher

| ID | Sujet | Pourquoi maintenant | Où trancher |
|---|---|---|---|
| AUD-015 | **Spécification du descriptif déclaratif des vues** (détail AUD-001) | Avant 04-01/04-07 ; conditionne le SDK `ctx.ui` (03-02) côté signatures. | Conception dédiée + validation commanditaire (voir §5, priorité 1). |
| AUD-016 | **OQ-12 — format des contrats d'interface** (détail AUD-002) | Avant 05-01 (Capability System) ; impacte 03-01 (SDK) et 02-01 (manifeste `contract`). | Conception dédiée + validation commanditaire (priorité 2). |
| AUD-017 | **Mécanisme de résolution multi-fournisseurs** (DEC-V30 : « mécanisme de résolution à définir en conception ») | Avant 05-02 ; articulé avec OQ-12 et DEC-V31. | Même conception dédiée qu'AUD-016. |
| AUD-018 | **Support de persistance des préférences UI (LAYOUT-014)** : sidebar, onglet actif, filtres, tris, polling, densité — LAYOUT-014 impose la persistance par utilisateur/vue mais ni le design system ni `ui/` ne précisent le support (le mot « localStorage » n'apparaît nulle part ; `orbit.db` n'est pas cité pour ce cas). Seuls notifications (orbit.db, UI-DEC-P07) et réglages (config/orbit.toml) sont explicites. | Avant 04-01 (scaffolding UI) ; décision simple mais structurante pour l'API d'administration (`/api/core/preferences` ?). | Commanditaire (proposition recommandée : orbit.db côté Core, cohérent avec multi-clients DEC-T07 — un client distant retrouve ses préférences). |
| AUD-019 | **Isolation CSS des vues plugins : Shadow DOM vs scoping `[data-plugin]`** — PLUGIN-ISO-001 accepte les deux, DEC-T10 dit « shadow DOM/scoping » sans choisir. | Avant 04-07 (et avant la spec AUD-015, qu'elle conditionne). | Commanditaire (recommandation : Shadow DOM — isolation plus forte, cohérente avec le test de non-fuite V-34). |

Points mineurs restés OPEN dans la documentation (à trancher au fil des prompts, non bloquants) : home Windows (`%APPDATA%/orbit`, 19 §« autres points »), valeurs de quotas par défaut (12 §8), Dashboard en polling vs WebSocket (CUI-402 — incohérence de mécanisme non justifiée, AUD dans le tableau ci-dessus ? non : constat de cohérence, à assumer ou changer en 00-03), workers Uvicorn multiples (10 §2.3) vs « processus Python unique » (02 §1) vs STOR-002 SQLite mono-processus — le mécanisme (« la partie état Core reste mono-processus » est asserté sans mécanisme) doit être précisé au plus tard en 01-02.

### 4.4 Améliorations proposées

| ID | Proposition | Bénéfice |
|---|---|---|
| AUD-020 | Publier les schémas complets des messages IPC `orbit.ipc/1` (familles `lifecycle/*`, `registry/*`, `invoke/*`, `sdk/*`, `health/*`, `log/*` listées en 09 §4, mais pas les schémas) — au plus tard dans la conception du prompt 03-04. | 03-04/03-05 implémentables sans invention de contrat. |
| AUD-021 | Compléter la spécification du NotificationCenter : routes d'administration `/api/core/notifications/*` (absentes de `architecture/10`), permission d'abonnement à `core.notification.*` (non couverte par `12 §3`), politiques d'affichage/expiration mentionnées en 03 §1 mais non définies. | 04-04, 04-05 et 09-01 ancrés ; à faire au plus tard dans la conception de 09-01, idéalement via proposition documentaire avant. |
| AUD-022 | Expliciter le mapping des 9 états canoniques UI ↔ états du cycle de vie dans `architecture/06` ou `16 §7` (la table CUI-501 de `ui/05` est correcte mais non référencée depuis l'architecture). | Cohérence 02-04 ↔ 04-06. |
| AUD-023 | Ressourcer I18N-001 : la règle « zéro texte en dur » est inapplicable pour les plugins tant que le Core ne fournit pas un catalogue de ressources externalisées (clés, pluriels, placeholders) accessible via le SDK — à prévoir dans 03-01. | Règle MUST rendue implémentable. |
| AUD-024 | Vérifier systématiquement, à chaque prompt de phase, les « registres en miroir » (règles définies dans un corps mais absentes du registre de fin de fichier : MON-004, STOR-003, SHARED-001/002, CUI-206). | Évite que l'audit automatisé par registres manque des règles. |

### 4.5 Risques techniques

| ID | Risque | Détail | Mitigation |
|---|---|---|---|
| AUD-025 | **Limites du modèle in-process (ARCH-007)** — documentées honnêtement mais à garder en tête : mémoire partagée par introspection (`sys.modules`, GC, `ctypes`), crash natif = crash d'Orbit (mitigation : journal avant-crash + watchdog externe/systemd, DEC-P11), fuite mémoire non attribuable, blocage de boucle indétectable côté sync. | `architecture/17 §3`, `16 §2`, `09 §2.2` | Les respecter tels quels en v1 ; ne jamais présenter les permissions comme une sandbox (SEC-001/002). |
| AUD-026 | **LAN sans TLS en v1 (DEC-T09)** — décision assumée « au plus simple » : surface d'attaque réseau élargie sans chiffrement. | `technology/08 §1`, `DEC-T09` | À traiter explicitement dans l'audit de sécurité 11-02 ; documenter le risque à l'activation `[server]`. |
| AUD-027 | **Webviews hétérogènes du desktop Tauri** (WebKit macOS / WebView2 / WebKitGTK) — risque documenté, à couvrir par la checklist V-01..V-37. Phase 13 (optionnelle). | `technology/05 §1` | Qualification par plateforme au moment de 13-02. |
| AUD-028 | **Charge de la phase 04** : 11 prompts UI dont un catalogue de composants complet (04-02) et 137 règles CUI + checklist V-01..V-37 ; le design system n'interdit pas les bibliothèques tierces de *comportement* (headless) mais interdit tout composant visuel tiers (COMP-USE-001/CUI-1601) — le catalogue sera intégralement écrit à la main. | `design-system/README §7`, `COMP-USE-001` | Prévoir ce coût en 00-03 ; l'usage de primitives headless (comportement/a11y) est compatible et recommandé — à confirmer par le commanditaire (décision mineure). |

---

## 5. Vérification des incohérences déjà documentées (`ui/19 §4`)

Chaque incohérence pré-documentée a été confirmée, infirmée ou affinée — aucune ignorée :

| Point documenté en `ui/19 §4` | Vérification | Statut |
|---|---|---|
| Notifications absentes de l'architecture | NotificationCenter présent en `03 §1/§3` (INotificationCenter, événements, orbit.db) — **résolu** ; reste AUD-004 (15 §6 non mis à jour) et AUD-021 (API admin incomplète). | Résolu + affiné |
| Demandes d'action absentes du contrat `orbit.ui` | `notify.request` présent en `07 §3.10` et `component-api.md §2` — **résolu** ; reste AUD-001 (le descriptif de rendu, distinct, manque toujours). | Résolu + affiné |
| État `Degraded` sans état UI canonique | Résolu par UI-DEC-P03 (rendu `running` + warning, CUI-501) ; registre de `ui/05` périmé (AUD-007) ; règle non rapatriée dans le design system (amélioration mineure). | Résolu + affiné |
| Permissions d'affichage des vues non prévues au manifeste | `ui.navigation[].permission` présent en `05 §2/§3` (UI-EVOL-03) — **résolu** ; couverture du JSON Schema non démontrable (AUD-011). | Résolu + affiné |
| Recherche globale extensible vs SEARCH-002 fermé | Résolu par UI-DEC-V11 (5e groupe « Écosystème ») et reportée dans `patterns/keyboard-and-search.md` — **résolu** ; registre central du design system non resynchronisé (AUD-008a). | Résolu + affiné |
| Smartphone vs design system desktop-only | Résolu par DEC-T12 (invite d'agrandissement en v1), LAYOUT-018 inchangé — **résolu** ; `ui/18` inchangé mais cohérent. | Résolu |

---

## 6. Couverture de l'audit (complétude)

- **Ensembles lus intégralement** : `architecture/` (21 fichiers), `ui/` (21 fichiers), `design-system/` (48 fichiers dont `tokens.json`), `technology/` (13 fichiers).
- **Composants croisés** : les 19 composants Core (arch. 03 §1 : 14 du mandat + UiBridge, NotificationCenter, RuntimeManager, AuditLog) ont chacun été rattachés à au moins une page UI (voir §4-A de la note d'audit UI ; transversalement EventBus/CONN-001/AuditLog à toutes les pages).
- **SDK ↔ UI** : les 13 services du PluginContext (07 §2) vérifiés contre les besoins des pages ; les besoins `ctx.ui`/`ctx.ui.notify.request`/`ctx.ui.search` couverts ; pas de service UI sans support SDK.
- **Questions ouvertes** : les 15 OQ, 5 UI-OQ, 5 UI-EVOL, 10 TQ figurent toutes en §3 avec leur décision — **toutes arbitrées sauf OQ-12 (DIFFÉRÉE)**, qui est la décision n° 2 de la liste ci-dessous.
- **État du dépôt** : aucun code, arbre propre, aucune documentation modifiée.

## 7. Décisions à trancher en priorité (pour 00-02)

1. **Spécification du descriptif déclaratif des vues de plugins** (AUD-001/AUD-015) — lancer la conception avant la phase 04 ; recommandation : schéma JSON versionné (`orbit.view/1`) dans le design system + renvois dans `architecture/07` et `ui/15`, composants autorisés = catalogue du design system, isolation Shadow DOM (AUD-019).
2. **Lancement de la conception OQ-12** (format des contrats d'interface, AUD-002/AUD-016) + **mécanisme de résolution multi-fournisseurs** (AUD-017) — au plus tard avant 05-01 ; recommandation : chantier en parallèle des phases 01–02.
3. **Support de persistance des préférences UI** (AUD-018) — recommandation : `orbit.db` côté Core (cohérent DEC-T07 multi-clients).
4. **Isolation CSS** (AUD-019) — recommandation : Shadow DOM.
5. **Recentrage du prompt 00-02** : les arbitrages PROPOSED/OPEN du 2026-11-28 étant enregistrés dans les journaux, 00-02 devrait se limiter à la consolidation du journal (`prompts/reports/decisions-journal.md`) + les décisions 1–4 ci-dessus (à mener ou à planifier). À formaliser en 00-03.
6. **Passe documentaire de resynchronisation** (AUD-003/004/005/006/007/008/009/010/012/013/014) — propositions de correction soumises en bloc au commanditaire, puis appliquées après validation (les documentations restant intouchables sans elle).
7. Décisions mineures au fil des prompts : home Windows, valeurs de quotas, Dashboard polling vs WebSocket, workers Uvicorn vs processus unique, primitives headless tierces autorisées ou non (AUD-028).

## 8. Impacts sur la feuille de route (pour 00-03)

- **Aucun changement d'ordre** des phases ; le cœur critique 00→01→02→03→04 reste valable.
- **Ajouts recommandés** : (a) une conception technique du descriptif déclaratif et des contrats d'interface — soit deux nouveaux prompts intercalés (après 03-01 pour le descriptif, avant 05-01 pour les contrats), soit deux livrables ajoutés à 00-02/00-03 ; (b) intégrer AUD-004 (tables NotificationCenter dans `orbit.db`) au prompt 01-06 ; AUD-005 (WebSocket `/api/core/events`) au prompt 04-04 ; AUD-011 (schéma manifeste intégral) au prompt 02-01 ; AUD-010 au prompt 02-01 ; AUD-023 (catalogue i18n) au prompt 03-01.
- **Écart de périmètre** : le prompt 00-01 (et la chaîne) ne mentionne pas `documentation/technology/` ; le journal d'architecture y renvoie pourtant déjà. Recommandation : mentionner ce quatrième ensemble dans la feuille de route consolidée.

---

*Rapport produit par le prompt 00-01. Aucune documentation n'a été modifiée ; les corrections documentaires listées sont des propositions soumises à validation humaine.*
