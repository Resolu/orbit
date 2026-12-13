# Rapport — 06-02 Outils natifs (fournisseur virtuel `core`)

## Statut

**VALIDATED (2026-12-11)** — revue orchestrateur : vérifications rejouées
indépendamment (ruff/format/mypy verts sur 139 fichiers, 75 tests ciblés
verts, `make test` complet **1266 passed**, zéro warning), diffs relus sur
les points sensibles (bootstrap bloquant avec rollback, sandbox à
résolution confinée, `http.fetch` borné, provider neutre, correction du
cycle d'import `factory.py` validée). Décisions tranchées : **liste « sûre »
initiale confirmée** (horloge + JSON, défaut du schéma — orientée par
arch. 12 §3 ; vidable en une ligne d'`orbit.toml` pour un défaut fermé) ;
**répertoires autorisés par défaut : aucun** (seul `data/`) ; retouches
additives validées (`TYPE_CHECKING` dans `factory.py`, instantané
`test_config_schema.py`) ; interprétation des trois niveaux DEC-V27
acceptée (niveau « approbation » porté par le mécanisme de grants,
revérifié et journalisé à chaque invocation ; une confirmation interactive
**par invocation** relèverait des demandes d'action de la phase 09 — point
d'attention consigné) ; l'orchestrateur a de plus retiré le `pytestmark`
asyncio superflu de `test_tool_registry.py` (06-01) qui générait trois
warnings. Divergences doc consignées : §G2 complétée, §G3 (exemple arch. 15
§2.1 sans `[tools]`) et §G4 (renvoi de configuration arch. 12 §3) ajoutées
à `prompts/reports/documentation-corrections.md` — en attente de feu vert
du commanditaire.

## Résumé

- **Fournisseur virtuel `core`** : les 17 outils natifs v1
  s'enregistrent au démarrage du Core
  (`orbit.core.tools.native.register_native_tools`, appelé par le
  bootstrap **après** `start_all`) à travers **exactement le même
  chemin** qu'un outil de plugin : même
  `ToolManager.register_tool` (tampon PERM-004, refus TOOL-001, atomicité
  capability + métadonnées), mêmes `CapabilityRegistry` (`kind: tool`) et
  `ToolRegistry`, donc **même chaîne d'invocation CORE-006** — les
  handlers natifs sont résolus par le mécanisme générique
  `handler_for_ref` de la map de handlers du `SdkCapabilitiesProvider`
  (clé `("core", "tool:core:<name>@1")`). **Aucun branchement
  `if provider == "core"` dans la chaîne** — c'est l'objet d'une garde
  structurelle (test) et de preuves behavioral (timeout/refus identiques
  à un outil de plugin).
- **Ordre de bootstrap prouvé** : `ToolRegistry.start` et
  `CapabilityRegistry.start` réconcilient leurs tables à **vide**
  (arch. 06 §1.2) — un enregistrement antérieur serait détruit (preuve
  négative par test) ; le bootstrap enregistre donc après `start_all`,
  avant la transition `running`, en **échec bloquant** si l'enregistrement
  échoue (rollback complet comme les autres vérifications bloquantes).
- **Réconciliation MANIFEST-001** : le `core` n'a pas de manifeste et
  n'est jamais passé par le LifecycleManager → la réconciliation ne le
  voit **sans aucune branche** dans la chaîne. Prouvé par test : une
  vraie activation de plugin (LifecycleManager + factory réels)
  réconcile/retire uniquement les outils du plugin, l'inventaire natif
  reste intact (y compris après déactivation).
- **Sandbox fichiers** (`orbit.core.tools.native.sandbox.FileSandbox`) :
  racine = `data/` (DEC-V17) + répertoires explicitement autorisés par
  `[tools] allowed_extra_dirs` (chemins absolus, validés au chargement
  CFG-001). Rejets typés (`ValidationFailed`, message sans chemin
  interne résolu) et journalisés (warning Core-side + audit
  « validation_failed » pour les outils audited) : `..`, chemins absolus
  hors périmètre, formes Windows (cible Linux, formes malveillantes
  couvertes), symlinks dont la cible sort de la racine **y compris via
  un lien intermédiaire** (`Path.resolve` replie la chaîne avant le
  contrôle d'appartenance).
- **Politique par défaut (12 §3)** : refus par défaut pour tout
  consommateur ; la liste « sûre » est **en configuration**
  (`[tools] safe_native_tools`), consommée par le hameçon existant
  `PermissionOptions.safe_native_tools` de 05-02 (consommation, pas
  modification). Tout le reste passe par le mécanisme de grants
  existant (aucun nouveau store d'autorisations).
- **Compatibilité** : refs canoniques `tool:core:<name>@1` (grammaire
  runtime à deux-points — la notation à points `tool:core.<name>@1` du
  prompt §5.5 et de arch. 05 §2 **ne se parse pas** ; divergence déjà
  consignée `documentation-corrections.md` §G2, rappelée ci-dessous) ;
  chaque outil porte sa version majeure : périmètre v1 = engagement de
  compatibilité (arch. 18 §2.2).

## Liste exacte des outils livrés (17)

| # | Ref | Risque | Audited | Timeout | Sandbox | Description (résumé) |
|---|---|---|---|---|---|---|
| 1 | `tool:core:time.now@1` | safe | non | 10 s | — | heure courante, UTC par défaut, `tz` IANA explicite |
| 2 | `tool:core:time.convert@1` | safe | non | 10 s | — | conversion ISO 8601 / epoch vers une zone (naïf = UTC) |
| 3 | `tool:core:json.parse@1` | safe | non | 10 s | — | parse JSON, sortie `{value}` |
| 4 | `tool:core:json.serialize@1` | safe | non | 10 s | — | sérialisation (indent optionnel), sortie bornée 1 Mio |
| 5 | `tool:core:json.query@1` | safe | non | 10 s | — | requête simple : segments pointés, clés d'objet ou indices de tableau ; `{found, value}` |
| 6 | `tool:core:csv.parse@1` | safe | non | 10 s | — | RFC 4180, cellules toutes chaînes (pas d'inférence) |
| 7 | `tool:core:csv.serialize@1` | safe | non | 10 s | — | header optionnel + lignes, sortie bornée 1 Mio |
| 8 | `tool:core:xml.parse@1` | safe | non | 10 s | — | arbre tag/attributes/text/children ; **DTD/entités refusées** (XXE + billion-laughs), profondeur ≤ 64 |
| 9 | `tool:core:xml.serialize@1` | safe | non | 10 s | — | arbre → XML (pretty optionnel), même limite de profondeur |
| 10 | `tool:core:system.info@1` | safe | non | 10 s | — | **8 champs exactement** (liste en `SYSTEM_INFO_FIELDS`, contrat de divulgation) |
| 11 | `tool:core:http.fetch@1` | effectful | **oui** | 30 s | — | fetch borné (voir §« HTTP sortant ») |
| 12 | `tool:core:file.read@1` | effectful | **oui** | 10 s | ✓ | lecture texte (encodage optionnel), bornée 1 Mio |
| 13 | `tool:core:file.write@1` | effectful | **oui** | 10 s | ✓ | écriture texte ≤ 1 Mio, **atomique** (temp + `os.replace`), `append`/`create_dirs` optionnels |
| 14 | `tool:core:file.rename@1` | effectful | **oui** | 10 s | ✓ | renommage/déplacement sandboxé ; destination existante refusée (jamais d'écrasement silencieux) |
| 15 | `tool:core:file.list@1` | effectful | **oui** | 10 s | ✓ | listage non récursif (racine `data/` par défaut), motif optionnel, borné 10 000 entrées |
| 16 | `tool:core:archive.create@1` | effectful | **oui** | 60 s | ✓ | zip (deflate) / tar d'un dossier sandboxé ; **symlinks dans la source refusés** |
| 17 | `tool:core:archive.extract@1` | effectful | **oui** | 60 s | ✓ | extraction sandboxée : zip-slip/absolu/liens refusés, totaux ≤ 10 000 membres / 256 Mio, filtre tar `data` en défense en profondeur |

**Aucun outil `dangerous` en v1** : la classe est réservée à
l'exécution de commandes, exclue du périmètre par DEC-V27 (le jour où
elle est introduite : `risk: dangerous`, audit forcé, jamais
auto-autorisée). Aucun outil hors tranchage (pas d'e-mail, pas de
recherche web, pas de LLM, pas de `file.delete` — l'opération n'est pas
dans le tranchage « lecture/écriture/renommage/listage »).

Choix de granularité assumés (mon design, à valider par la revue) :
`json.query` couvre les « requêtes simples » (pas de langage
d'expression) ; pas de `xml.query` ; la sérialisation XML existe pour
boucler parse↔serialize sur le même modèle d'arbre ; `file.*` est
**texte uniquement en v1** (pas de mode binaire) ; `system.info` n'est
pas sur la liste « sûre » par défaut (sa divulgation, même restreinte,
  mérite une activation explicite).

## Fichiers créés / modifiés

### Créés — Core (`core/src/orbit/core/tools/native/`)

- `__init__.py` — exports `register_native_tools`, `NATIVE_TOOL_NAMES`,
  `CORE_PROVIDER_ID`.
- `spec.py` — `NativeTool` (définition + handler), petit objet de valeur
  autonome pour éviter les cycles d'import entre modules de catégorie et
  catalogue.
- `sandbox.py` — `FileSandbox` (+ `FileSandboxError`) : résolution
  confinée, journalisation des violations.
- `datetime_tools.py` — `time.now`, `time.convert`.
- `data_tools.py` — `json.*`, `csv.*`, `xml.*`.
- `system_tools.py` — `system.info` (`SYSTEM_INFO_FIELDS` = contrat de
  divulgation).
- `http_tools.py` — `http.fetch` (urllib stdlib, opener sans proxy
  d'environnement, redirections bornées re-validées).
- `file_tools.py` — `file.read`/`write`/`rename`/`list`.
- `archive_tools.py` — `archive.create`/`extract` (garde zip-slip,
  liens, spéciaux, totaux, filtre PEP 706 `data`).
- `catalog.py` — assemblage + **garde de dérive** : le catalogue construit
  doit être exactement `NATIVE_TOOL_NAMES` (sinon `RuntimeError`).
- `provider.py` — `register_native_tools` : le point d'entrée
  d'enregistrement (même chemin qu'un plugin, voir §Architecture).

### Modifiés — Core (extensions additives, justifiées au § correspondant)

- `core/src/orbit/core/app.py` — bootstrap : (1)
  `PermissionOptions(safe_native_tools=frozenset(config.tools.
  safe_native_tools))` passé au `PermissionManager` (hameçon 05-02
  consommé, mécanisme inchangé) ; (2) après `start_all` :
  `tool_manager.set_host_loop(...)` + `register_native_tools(...)` avant
  la transition `running`, en **échec bloquant avec rollback** (même
  pattern que les vérifications bloquantes existantes).
- `core/src/orbit/core/config/schema.py` — section additive
  `[tools]` (`safe_native_tools`, `allowed_extra_dirs`) avec validateurs
  (noms d'outils, chemins absolus) ; `CONFIG_SECTIONS` étendu de
  `"tools"` ; `DEFAULT_SAFE_NATIVE_TOOLS` constantes documentaires
  (défauts du schéma, pas de la politique — tout reste éditable dans
  `orbit.toml`).
- `core/src/orbit/core/sdkhost/factory.py` — **correction d'un cycle
  d'import latent hérité de 06-01** : l'import runtime
  `from orbit.core.tools.manager import ToolManager` déplacé sous
  `TYPE_CHECKING` (le symbole n'est utilisé qu'en annotations). Sans
  cette correction, l'ordre d'import `orbit.core.tools` → manager →
  `sdkhost/__init__` → factory → manager lève une `ImportError` ; cet
  ordre était inatteignable avant 06-02 (le bootstrap importe
  `sdkhost` d'abord) mais le paquet natif le rend atteignable. Changement
  sans effet comportemental (annotations différées, `from __future__
  import annotations` déjà en place) — **à valider comme retouche
  additive** au même titre que celles de 06-01.

### Créés — tests

- `tests/unit/test_file_sandbox.py` — **23 tests** (résolution,
  refus `..`/absolu/symlink direct et intermédiaire/formes Windows,
  racine symlinkée, journalisation, formes malveillantes).
- `tests/unit/test_native_tool_catalog.py` — **14 tests** (inventaire
  exact, contrat standard par outil, audited pour effectful, aucun
  dangerous, libellés ARCH-007 des outils fichiers, liste sûre,
  `SYSTEM_INFO_FIELDS`, section `[tools]`, round-trip TOML du writer
  04-11, rétrocompatibilité sans `[tools]`, TOOL-001 au stockage).
- `tests/integration/test_native_tools_invocation.py` — **31 tests**
  (pile réelle + proxys SDK réels : nominal par catégorie, échecs
  sandbox obligatoires, refus par défaut + liste sûre configurable,
  neutralité DEC-P12, HTTP sortant, quotas, archives zip-slip/liens/
  liens dans la source, listage racine, discovery).
- `tests/integration/test_native_tools_bootstrap.py` — **7 tests**
  (bootstrap réel `OrbitApp` : ordre d'enregistrement + preuve négative
  du vidage, flux de configuration `[tools]`, `core` non plugin,
  activation réelle d'un plugin ne touchant jamais l'inventaire natif,
  projection admin avec `risk`).

### Modifiés — tests existants

- `tests/unit/test_config_schema.py` —
  `test_defaults_mirror_architecture_15_2_1` : le dictionnaire épinglé
  des défauts gagne la section `tools` attendue. **Justification** : ce
  test épingle un instantané exhaustif des défauts du schéma ; l'ajout
  additif `[tools]` exigé par le prompt §5.4/§7 prolonge
  nécessairement l'instantané (même nature que l'alignement
  `ORBIT_SDK_VERSION` fait valider par l'orchestrateur en 06-01). Le
  test garde son intention (les défauts reflètent le schéma).

### Non modifiés (contraintes respectées)

- `ToolRegistry`, `ToolManager` (06-01) : **consommation uniquement** —
  aucun test 06-01 ne change et aucun code n'est retouché (seul
  `factory.py`, décrit ci-dessus, reçoit la correction de cycle).
- `PermissionManager`/registres (05-01/05-02) : **consommation
  uniquement** (`PermissionOptions` hameçon prévu par 05-02, aucun
  code modifié).
- `sdk/` : aucun fichier modifié (contrat SDK 1.3.0 inchangé — les
  outils natifs n'ajoutent aucune surface SDK).
- `documentation/**` : **intacte** (vérifiée par `git status`).
- `prompts/README.md` et fichiers de prompts : non touchés (seul ce
  rapport est créé).
- UI (`ui/`) : aucun fichier touché (06-03 s'en charge) ; voir §Limites
  pour la page settings (schéma statique v1).

## Architecture retenue — décisions

1. **Où réside l'implémentation** : module Core
   `orbit/core/tools/native/` (pas un plugin interne). Justification au
   regard de DEC-P12/arch. 14 §6 (les deux options sont permises) : les
   outils natifs sont du **mécanisme pur** (dates, texte, HTTP, fichiers,
   archives — aucun concept métier, ARCH-001 respecté) ; ils doivent
   exister **avant et indépendamment** de tout chargement de plugin
   (disponibles au premier `ctx.tools.invoke` d'un plugin in-process
   comme subprocess) ; et une livraison « plugin interne » exigerait
   manifeste + loader + cycle LC pour des fonctions que la doc qualifie
   de « cas général du Core fournisseur par défaut des contrats
   techniques » (01 §2.2, 14 §1). La neutralité exigée par DEC-P12 ne
   porte pas sur l'emplacement du code mais sur **l'absence de chemin
   privilégié** — prouvée par les gardes ci-dessous. L'extraction
   future d'un outil natif en plugin reste sans changement de
   mécanisme (doc 01 §2.2).
2. **Point d'entrée dédié vs même chemin** : l'enregistrement a un point
   d'entrée dédié (`register_native_tools`, appelé par le bootstrap) car
   le `core` n'est pas un plugin — **pas de fenêtre Initialize, pas de
   manifeste, pas de LC-006** ; mais ce point d'entrée appelle
   `ToolManager.register_tool`, la porte unique déjà utilisée par le SDK
   (`ctx.tools.register`). L'invocation, elle, n'a **aucun** point
   d'entrée natif : unique chaîne CORE-006 du pipeline, handler résolu
   par la map générique. `test_the_invocation_chain_has_no_core_branch`
   verrouille structurellement l'absence de branchement
   `provider == "core"` dans `invocation.py`, `tools/manager.py`,
   `sdkhost/capabilities.py` et `permissions/capabilities.py`
   (l'évaluation de politique de `permissions/manager.py` est exclue à
   dessein : sa comparaison `provider == "core"` est la **politique par
   défaut documentée** de 12 §3 — liste sûre —, pas la chaîne
   d'invocation).
3. **Ordre de bootstrap** : registres réconciliés à vide au start →
   l'enregistrement natif doit suivre `start_all`. Preuve négative
   (test) + placement dans `app.py` immédiatement avant la transition
   `running`. Un échec d'enregistrement est bloquant (startup FAILED +
   rollback) : un catalogue partiellement enregistré serait pire qu'un
   arrêt propre.
4. **Refus sandbox = `ValidationFailed` canonique** : un chemin hors
   périmètre est une **erreur de l'appelant** au sens de arch. 14 §8 ;
   le handler lève `ValidationFailed` (message contenu, sans chemin
   interne résolu) qui **traverse le pipeline intact** (les
   `SdkError` passent tels quels) — l'appelant reçoit une erreur typée
   et informative, l'audit enregistre « validation_failed », et le
   détail (chemin tenté, racines) reste côté Core (logs). Aucune
   nouvelle classe d'erreur SDK (le contrat 1.3.0 ne change pas).
5. **Timeouts spécifiques non ajoutés en configuration** : chaque outil
   porte son `timeout_default` (10 s, 30 s pour HTTP, 60 s pour les
   archives) et l'appelant garde sa borne par appel (pipeline 06-01) ;
   ajouter une section de configuration de timeouts serait de la
   sur-ingénierie sans besoin documenté (signalé au §Décisions).
6. **Quotas partagés inchangés** : un seul `QuotaEnforcer` pour les deux
   pipelines (06-01) ; les invocations natives comptent dans la même
   fenêtre (test), le quota de payload du kind `tool` (1 Mio) borne
   naturellement les entrées.
7. **HTTP sortant = contrat borné, pas un proxy** : schémas
   http/https uniquement, credentials dans l'URL refusés, 6 méthodes,
   ≤ 20 en-têtes (hop-by-hop/routing interdits), body ≤ 256 Kio, timeout
   [0,1 ; 30] s (défaut 10), **redirections ≤ 3 re-validées à chaque
   saut**, réponse lue au plus 1 Mio + 1 (drapeau `truncated`),
   **proxys d'environnement ignorés** (`ProxyHandler({})`), TLS
   vérifié par défaut Python. Stdlib `urllib.request` uniquement —
   **aucune nouvelle dépendance** (`core/pyproject.toml` inchangé).
8. **Trois niveaux d'autorisation (DEC-V27), mapping honnête** :
   (a) refusé = défaut PERM-001 ; (b) approbation = **grant
   (consommateur, outil)** créée par décision humaine (API
   d'administration 05-04 / `request_access` 05-03), chaque invocation
   revérifiée et journalisée ; (c) auto-accepté = liste « sûre »
   configurée. Note d'interprétation pour l'orchestrateur : une
   confirmation **interactive à chaque accès** (littéralement « à chaque
   accès ») n'existe pas comme mécanisme v1 — le flux demande →
   décision humaine → grant est l'approximation fournie ; une
   confirmation par invocation relèverait du flux de demandes
   d'action de la phase 09 si le commanditaire la veut.

## Mapping critères d'acceptation (AC1–AC6)

| AC | Statut | Preuve |
|---|---|---|
| AC1. Tous les outils du périmètre OQ-09 enregistrés sous `core` dans le ToolRegistry standard, avec schéma, risque et timeout | **PASS** | Inventaire épinglé par `NATIVE_TOOL_NAMES` (garde de dérive `build_native_catalog` + `test_the_catalog_matches_the_declared_v1_inventory`) ; bootstrap réel : `test_the_bootstrap_registers_the_native_tools_after_the_registries` (17 enregistrements, risque/audited/timeout vérifiés, miroir `kind: tool` disponible). |
| AC2. Aucun outil natif invocable sans activation explicite (hors exceptions « sûres » configurées) | **PASS** | `test_a_consumer_without_activation_is_denied` (PermissionDenied + ACCESS_DENIED + TOOL_INVOKED « denied ») ; `test_the_default_safe_list_auto_authorizes_the_trivial_tools` ; `test_the_safe_list_and_allowed_dirs_flow_from_the_configuration` (liste éditée dans `orbit.toml` → seuls ses outils passent) ; `test_an_empty_safe_list_refuses_even_the_trivial_tools`. |
| AC3. Les outils fichiers ne peuvent ni lire ni écrire hors `data/` et des répertoires autorisés, y compris `..` ou liens symboliques | **PASS** | `test_traversal_and_outside_paths_are_refused_and_journaled` (les 3 refus + audit « validation_failed » ×3 + log sandbox) ; `test_symlink_escape_is_refused` (lien direct + lien intermédiaire) ; unitaire `test_file_sandbox.py` (23 cas dont formes Windows) ; `test_absolute_path_inside_an_allowed_extra_dir_is_accepted` (réciproque : absolu **dans** un répertoire autorisé accepté). |
| AC4. Chaque outil natif passe par la chaîne standard (check, validation, timeout, audit) — aucune dérogation détectable | **PASS** | `test_a_core_handler_that_exceeds_the_timeout_times_out_like_a_plugin_tool` (core vs plugin, mêmes `OperationTimeout` et mêmes audits « timeout ») ; `test_a_withdrawn_native_tool_without_grant_stays_permission_denied` (ordre des erreurs du pipeline) ; `test_the_invocation_chain_has_no_core_branch` (garde structurelle) ; tous les tests nominaux passent par les proxys SDK réels. |
| AC5. Outils `dangerous` éventuels désactivés par défaut et audités systématiquement | **PASS (sans objet)** | DEC-V27 exclut l'exécution de commandes de la v1 → aucun outil `dangerous` livré ; `test_no_native_tool_is_dangerous_in_v1` verrouille l'absence ; TOOL-002 reste actif pour le futur (audit forcé par le registre, déjà prouvé par 06-01). |
| AC6. Le périmètre livré correspond exactement au tranchage du journal (ni plus, ni moins) | **PASS** | Journal §1.2 OQ-09 : « dates, données structurées, infos système, HTTP sortant, fichiers sandboxés, compression ; pas d'exécution de commandes » → catégories livrées : dates (2), données (7), système (1), HTTP (1), fichiers (4), compression (2). Inventaire épinglé + garde de dérive + test de non-régression des noms interdits (pas d'`email.`/`search.`/`llm.`, pas de `command.exec`). |

## Mapping tests exigés (§8)

| # | Scénario | Tests |
|---|---|---|
| 1 | Chaque outil : invocation nominale, schéma respecté, audit produit | `test_time_tools_answer_in_utc_by_default`, `test_time_convert_reads_iso_and_epoch`, `test_json_tools_round_trip_and_query`, `test_csv_tools_round_trip`, `test_xml_tools_round_trip_and_dtd_refusal`, `test_system_info_exposes_only_the_declared_fields`, `test_file_round_trip_inside_the_sandbox`, `test_file_list_without_path_answers_the_data_root`, `test_archive_round_trip_inside_the_sandbox`, `test_http_fetch_get_and_echo`, `test_every_effectful_invocation_is_audited` |
| 2 | Restrictions de chemins (échecs obligatoires) : hors `data/`, `..`, symlink sortant, absolu hors répertoires autorisés, chaque refus journalisé | `test_traversal_and_outside_paths_are_refused_and_journaled`, `test_symlink_escape_is_refused`, `test_absolute_path_inside_an_allowed_extra_dir_is_accepted`, + 23 cas unitaires `test_file_sandbox.py` (chaque refus journalisé : `test_every_refusal_is_journaled`) |
| 3 | Refus par défaut ; liste « sûre » auto-autorise ses seuls outils | `test_a_consumer_without_activation_is_denied`, `test_the_safe_list_auto_authorizes_only_its_own_tools`, `test_an_empty_safe_list_refuses_even_the_trivial_tools`, `test_the_safe_list_is_honoured_from_the_configuration` |
| 4 | Neutralité DEC-P12 : même chaîne core/plugin, timeout natif → `OperationTimeout`, refus identique audité | `test_a_core_handler_that_exceeds_the_timeout_times_out_like_a_plugin_tool`, `test_a_withdrawn_native_tool_without_grant_stays_permission_denied`, `test_the_invocation_chain_has_no_core_branch` |
| 5 | Exécution de commandes (si retenue) | **Sans objet** — exclue du tranchage v1 (DEC-V27) ; absence verrouillée par `test_no_native_tool_is_dangerous_in_v1` |
| 6 | HTTP sortant : timeout appliqué, pas d'accès au-delà de la définition | `test_http_fetch_timeout_is_applied` (0,3 s contre un serveur à 5 s), `test_http_fetch_response_is_bounded` (2 Mio → 1 Mio + `truncated`), `test_http_fetch_never_leaves_its_definition` (file://, ftp://, méthode inconnue, en-tête Host, credentials), `test_http_fetch_follows_and_caps_redirects` |
| 7 | Compatibilité : refs stables ; `core` non désactivable | Refs canoniques épinglées (`NATIVE_TOOL_NAMES`, discovery test, garde de dérive, bootstrap test) ; `test_the_core_provider_is_not_a_plugin` (registre plugin sans `core`, deactivate/uninstall → « Unknown plugin », inventaire intact) |
| Plus | Ordre de bootstrap (survie à la réconciliation à vide) | `test_a_registration_before_the_registry_start_is_wiped` (preuve négative) + `test_the_bootstrap_registers_the_native_tools_after_the_registries` (survie réelle) |
| Plus | MANIFEST-001 sans branche | `test_a_plugin_activation_reconciles_only_the_plugin_tools` (activation + déactivation réelles d'un plugin voisin, inventaire natif intact) |
| Plus | Quotas standard | `test_native_invocations_count_in_the_shared_quota_window` (fenêtre partagée, isolation par consommateur) |
| Plus | Audit des `effectful` | `test_every_effectful_invocation_is_audited` (+ refus audités dans les tests 2/3) |
| Plus | Configuration (répertoires autorisés / liste sûre) | `test_the_safe_list_and_allowed_dirs_flow_from_the_configuration` (bootstrap réel + `orbit.toml`), `test_tools_section_defaults`, `test_safe_native_tools_entries_are_validated`, `test_allowed_extra_dirs_must_be_absolute`, `test_a_config_file_without_the_tools_section_stays_valid`, `test_the_toml_writer_round_trips_the_tools_section` (writer atomique 04-11) |

## Surface d'attaque ajoutée (arch. 17 §4) et parades

| Surface | Parade livrée | Test |
|---|---|---|
| Traversée de chemins (`..`, absolu, Windows) | Résolution sandbox **avant toute E/S** ; refus typé sans fuite de chemin interne | §8.2 + unitaires |
| Symlinks sortants (direct/intermédiaire) | `Path.resolve` avant contrôle d'appartenance ; racines elles-mêmes résolues à la construction | `test_symlink_escape_is_refused`, `test_symlinked_data_root_is_contained_by_resolution` |
| Zip-slip / path-traversal à l'extraction | Contrôle lexical par membre **avant écriture** (absolu, `..`, backslash normalisé, lecteur Windows) + totaux pré-scannés | `test_zip_slip_is_refused_at_extraction`, `test_absolute_and_link_zip_members_are_refused` |
| Liens/fichiers spéciaux dans les archives | zips : bits de type unix non-file/non-dir refusés ; tars : `issym/islnk/isdev` refusés + **filtre `data` PEP 706** en défense en profondeur | même test |
| Bombe zip (taille déclarée mensongère) | Totaux pré-scannés **et** borne par membre à l'extraction (64 Mio, lecture bornée) | couvert par conception ; borne testée via limites globales |
| Symlink dans la source d'un `archive.create` (fuite de contenu externe) | `os.walk(followlinks=False)` + refus de tout symlink rencontré ; archive partielle supprimée | `test_archive_creation_refuses_symlinked_sources` |
| XXE / billion-laughs (entités XML) | DTD/entités refusées avant parsing (les deux attaques vivent dans le DTD) + profondeur ≤ 64 ; restriction documentée dans la description de l'outil | `test_xml_tools_round_trip_and_dtd_refusal` |
| SSRF / redirections / proxies silencieux | http/https uniquement, credentials refusés, redirections ≤ 3 re-validées, proxies d'environnement ignorés, timeout borné, réponse bornée | tests HTTP |
| Divulgation système (env, hostname, chemins) | `system.info` : 8 champs exacts, contrat épinglé (`SYSTEM_INFO_FIELDS`) ; aucun env, aucun hostname, aucun chemin | `test_system_info_exposes_only_the_declared_fields` |
| Débits/payloads (stabilité) | Quotas partagés 06-01 inchangés (100/min par (consommateur, capacité), payload kind `tool` 1 Mio) | `test_native_invocations_count_in_the_shared_quota_window` |

Limites **assumées et documentées** (ARCH-007 — jamais présentées comme
des garanties OS) : la sandbox borne les chemins de l'**outil**, pas les
droits du processus ; TOCTOU entre résolution et écriture (fenêtre
infime, process local) ; `http.fetch` est exposé aux reroutages réseau
en aval (proxy transparent) — il borne son propre comportement, pas la
pile réseau ; le handler sync d'un outil timeout continue dans son
thread (limite documentée du mode in-process, arch. 09 §2.2) — les
handlers natifs bloquants (HTTP, fichiers) tournent via
`asyncio.to_thread` et abandonnent au timeout.

## Commandes exécutées + résultats

Qualité (après la dernière modification du code) :

- `uv run ruff check core/src sdk/src tests` → **All checks passed!**
- `uv run ruff format --check core/src sdk/src tests` → **239 files
  already formatted**
- `uv run mypy` → **Success: no issues found in 139 source files**

Suites ciblées 06-02 + socle :

- `uv run pytest tests/unit/test_file_sandbox.py
  tests/unit/test_native_tool_catalog.py
  tests/integration/test_native_tools_invocation.py
  tests/integration/test_native_tools_bootstrap.py -q`
  → **75 passed** (23 + 14 + 31 + 7).
- `uv run pytest tests/unit/test_tool_registry.py tests/unit/test_sdk_tools.py
  tests/unit/test_admin_api_tools.py tests/unit/test_sdk_context.py
  tests/unit/test_config_schema.py tests/unit/test_config_manager.py
  tests/unit/test_admin_api_settings.py -q`
  → **144 passed** (06-01 vert, config/writer/settings verts —
  compatibilité 04-11).
- `uv run pytest tests/integration/test_tool_invocation.py
  tests/integration/test_tool_lifecycle.py
  tests/integration/test_event_bus_wiring.py -q`
  → **49 passed** (06-01 integration + arrêt des services inchangés).
- `uv run pytest tests/integration/test_runtime_manager_subprocess.py -q`
  → **11 passed** (lancé isolément — **flaky connu sous charge**,
  cf. 06-01 ; inchangé).
- `uv run pytest tests/integration tests/unit -q` (sans e2e) →
  **1220 passed**.

Suite complète :

- `make test` (ruff check + ruff format --check + mypy + pytest complet
  avec E2E) → **1266 passed, 3 warnings in 330.14s (0:05:30)** —
  1191 (base 06-01) + 75 nouveaux tests 06-02, aucune défaillance, E2E
  inclus (une première exécution complète lancée avant le dernier
  raffinement de `file.list` avait déjà passé **1265** ; le chiffre de
  référence est celui de l'arbre final).

## Divergences de documentation relevées (non appliquées — canal rapport)

1. **Notation de référence du prompt §5.5 et arch. 05 §2** :
   `tool:core.<name>@1` (deux segments, point) ne se parse pas avec la
   grammaire canonique `<kind>:<provider>:<name>@<major>`. Déjà
   consignée pour arch. 05 §2 dans `documentation-corrections.md` §G2 ;
   le même glissement figure dans le texte du prompt 06-02 §5.5
   (fichier non modifiable). L'implémentation et tous les tests
   utilisent la forme canonique `tool:core:<name>@1`.
2. **arch. 15 §2.1 (exemple `orbit.toml`)** : l'exemple ne montre pas la
   section `[tools]` (répertoires autorisés, liste « sûre ») exigée par
   le prompt 06-02 §7 — l'exemple reste valide (fichier optionnel,
   section par défaut), mais gagnerait à mentionner la section. À
   instruire via le processus DEC-J05 si le commanditaire le souhaite.
3. **arch. 14 §6 (catégorie « Exécution »)** : le tableau documente une
   catégorie d'exécution de commandes « dangerous, interdite par
   défaut » — cohérent avec le tranchage DEC-V27 qui l'exclut de la v1 ;
   aucune action requise, rappel pour la traçabilité (le jour où elle
   est introduite : TOOL-002 s'applique tel quel).
4. **arch. 12 §3 (ligne « Plugin → outil natif »)** : la ligne prévoyait
   une liste « sûre » « définie par le Core » — l'implémentation la met
   entièrement **en configuration** (`[tools] safe_native_tools`) avec
   une valeur par défaut proposée ; c'est conforme à « oui, configurable
   global et par outil » mais mérite d'être reflété si la doc souhaite
   nommer la section de configuration.
5. **Trois niveaux d'autorisation (DEC-V27, journal §1.2)** :
   « approbation à chaque accès » est implémentée par le mécanisme de
   grant (décision humaine, revérification et journal à **chaque
   invocation**) ; une confirmation interactive par invocation
   n'existe pas en v1 (voir §Architecture point 8) — point d'attention
   pour l'orchestrateur, pas une divergence de doc.

## Écarts / limites

- **Page settings (04-11, schéma statique v1)** : les champs `[tools]`
  n'apparaissent pas dans le formulaire. **Sans perte** : le draft de la
  page est un clone de la config complète reçue de `GET /api/core/config`
  (section `tools` incluse) et le `PUT` revalide l'objet complet → un
  réglage manuel de `orbit.toml` survit à un enregistrement depuis
  l'UI. L'édition depuis l'UI arrive avec l'UI de 06-03.
- **`file.*` texte uniquement** (pas de binaire) ; pas de `file.delete`
  (hors tranchage) ; pas de `xml.query` ; `json.query` sans langage
  d'expression — tous documentés dans les descriptions des outils.
- **`http.fetch`** : la réponse est décodée en UTF-8 `errors="replace"`
  (pas de détection de charset) ; les en-têtes de réponse sont
  limités aux 50 premiers, noms normalisés en minuscules.
- **Timeouts spécifiques non configurables** : choix assumé (défauts par
  outil + borne d'appel) ; à rouvrir si un cas d'usage réel apparaît.
- **Le marqueur `risk` de `/permissions/capabilities`** n'est rempli
  que pour les capacités `tool` passées par `ctx.tools` (limite
  héritée de 06-01, inchangée) — les outils natifs l'ont (test).
- **Suite flaky connue** : `tests/integration/test_runtime_manager_
  subprocess.py` — relancée isolément (11 passed), non modifiée,
  sans lien avec 06-02.

## Risques

- **Retouches à valider comme les extensions de 06-01** : (1) le
  déplacement de l'import `ToolManager` sous `TYPE_CHECKING` dans
  `factory.py` (correction d'un cycle latent — sans effet
  comportemental, preuve : `make test` complet vert, tout ordre
  d'import fonctionne désormais) ; (2) l'instantané épinglé de
  `test_config_schema.py` mis à jour pour la section additive.
- **Politique par défaut avec effets immédiats** : la liste « sûre »
  par défaut (horloge/JSON) auto-autorise ces 5 outils pour **tout**
  consommateur dès le démarrage. C'est conforme à l'orientation du
  journal (12 §3), mais c'est la décision humaine la plus sensible du
  prompt — vidée en une ligne de `orbit.toml` si le commanditaire
  préfère un défaut strictement fermé.
- **Charge des tests E2E** : le bootstrap enregistre désormais 17
  outils dans chaque Core démarré (E2E inclus) — les suites E2E
  existantes restent vertes (assertions par contenu), la durée
  supplémentaire est négligeable.
- **Handlers sync** : les outils fichiers/HTTP/archives bloquent leur
  thread sous `asyncio.to_thread` ; un timeout laisse le thread finir
  (limite documentée du mode in-process) — aucun effet sur la boucle.

## Décisions demandées à l'orchestrateur

1. **Statut 06-02** : proposer VALIDATED au commanditaire.
2. **Liste « sûre » initiale** — proposée et livrée comme défaut du
   schéma de configuration : `time.now`, `time.convert`,
   `json.parse`, `json.serialize`, `json.query` (orientation
   « horloge/JSON = triviaux » du journal). CSV/XML/`system.info`
   restent à activation explicite. À confirmer, ou à vider pour un
   défaut fermé (une ligne de `orbit.toml`).
3. **Répertoires autorisés par défaut** — proposé : **aucun**
   (`allowed_extra_dirs = []`, seul `data/` est adressable) ; le
   mécanisme est en place pour en ajouter par configuration.
4. **Retouches additives** : valider (a) la correction du cycle
   d'import dans `factory.py` (import `ToolManager` en
   `TYPE_CHECKING`), (b) la mise à jour de l'instantané épinglé de
   `test_config_schema.py` pour la section `[tools]`.
5. **Interprétation des trois niveaux** (refusé / approbation /
   auto-accepté) : le niveau « approbation » est porté par le mécanisme
   de grants ; si le commanditaire veut une confirmation interactive
   **par invocation** (« à chaque accès » au sens strict), c'est un
   nouveau mécanisme à concevoir avec la phase 09 — à trancher.
6. **Corrections doc proposées** (notamment l'exemple arch. 15 §2.1 sans
   section `[tools]`, et la confirmation que §G2 couvre aussi le texte
   du prompt) : à instruire via DEC-J05, sans modification de ce côté.

## Confirmation contraintes

- Aucune modification dans `documentation/` (vérifié : `git status
  documentation/` vide de tout changement 06-02).
- Aucun commit, push, stash, checkout ou reset effectué ; l'arbre
  conserve l'intégralité du travail non commité des phases
  04-09/04-10/04-11, 05-04 et 06-01 (aucun fichier « nettoyé » ou
  réécrit en dehors du périmètre ci-dessus).
- `prompts/README.md` et les fichiers de prompts non modifiés (seul
  `prompts/reports/06-02-native-tools-report.md` est créé).
- ToolRegistry/ToolManager (06-01) et PermissionManager/registres
  (05-01/05-02) : consommation uniquement (aucune ligne de ces
  composants modifiée).
- Aucun composant UI touché ; aucune nouvelle dépendance Python
  (`core/pyproject.toml`, `sdk/pyproject.toml`, `uv.lock` inchangés par
  cette étape) ; aucun changement du SDK (contrat 1.3.0 stable).

## Résultat final

Exécution de référence sur l'arbre final (après la dernière modification
de code) :

- `make test` → ruff check **All checks passed!**, ruff format
  **239 files already formatted**, mypy **Success: no issues found in
  139 source files**, pytest complet (unit + integration + E2E) →
  **1266 passed, 3 warnings in 330.14s (0:05:30)**.

Les 3 warnings sont préexistants : des marqueurs `asyncio` superflus sur
trois tests **sync** du fichier 06-01 `test_tool_registry.py` (aucun
lien avec 06-02 ; je n'y ai pas touché — la correction, triviale,
appartient à la revue 06-01 si l'orchestrateur la souhaite). Aucun
commit, push, stash, checkout ni reset n'a été effectué ;
`documentation/` est intacte ; le travail non commité des phases
précédentes est préservé intégralement.
