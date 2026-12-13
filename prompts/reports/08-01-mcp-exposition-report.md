# Rapport — Prompt 08-01 (Exposition MCP : Orbit comme serveur MCP)

## Statut proposé

**VALIDATED (2026-12-11, décision orchestrateur)** — les critères AC1–AC7 sont couverts par des
tests réels ; le transport HTTP/SSE est une frontière post-v1 explicitement prévue par le prompt
(arch. 13 §3.1), **acceptée** comme report documenté (pas un statut PARTIAL : le transport
recommandé stdio v1 est livré et exercé de bout en bout). Points acceptés avec suivi :
frontière HTTP/SSE non implémentée (par conception), `ctx.mcp` non relayé par l'IPC subprocess en
v1, pin `mcp>=1.28,<2` à réévaluer lors d'une migration 2.x, pas de sous-commande CLI `orbit mcp`
dédiée (`run_stdio` est la frontière testée).

Revue orchestrateur : `ruff`/`format`/`mypy` verts (rejoués, 263 fichiers / 152 sources),
tests MCP ciblés **38 passed** (rejoués), `make test` complet **1375 passed** + 1 échec flaky
connu (`test_runtime_manager_subprocess::test_memory_rlimit_kill_is_detected`) **repassé
isolément (11 passed)**, `documentation/` intacte, aucun commit.

## Résumé des changements

- Nouveau paquet Core `orbit.core.mcp` : `McpGateway` (adaptateur entre MCP et
  le système de capacités), modèle d'entrées runtime, mapping d'erreurs
  arch. 13 §7 et adaptateur serveur bâti sur le SDK MCP officiel Python.
- `orbit-mcp` est un serveur MCP unique (MCP-002) : chaque outil, ressource ou
  prompt d'un plugin est d'abord une capacité Orbit `kind: mcp`
  (`mcp:<plugin-id>:<tool|resource|prompt>.<name>@<major>`), donc autorisé par
  le même `PermissionManager` (MCP-001) avec refus par défaut
  (MCP-AUTH-001/PERM-001) et sans cache (ARCH-004, CAP-005).
- Nouvelle surface SDK `ctx.mcp` (SDK 1.5.0) : `register_tool`,
  `register_resource`, `register_prompt` en Initialize uniquement, avec
  définitions typées et enregistrement réversible dans l'activation ledger
  (LC-006).
- Découverte filtrée par principal (`mcp-client:<nom>`), routage des
  invocations via le pipeline CORE-006 partagé, audit des connexions,
  découvertes et décisions d'invocation (accordées ou refusées), vivacité
  pause/arrêt et réconciliation manifeste (MANIFEST-001).
- Transport **stdio v1** exercé de bout en bout avec le client MCP officiel
  dans un vrai sous-processus ; aucun port HTTP supplémentaire (GLOB-001).
- `documentation/` intacte ; aucun commit.

## Transport retenu et décision

- **stdio v1** (arch. 13 §3.1, recommandation du prompt). Le journal ne
  tranche pas explicitement le transport MCP : OQ-05 = **DEC-V23** porte sur
  l'authentification API (« jeton local loopback + clés d'API nommées »),
  reprise ici pour le client stdio local (confiance loopback, autorisation
  par objet).
- **Streamable HTTP / SSE non implémenté** : frontière explicite
  (`McpGateway.resolve_http_principal`, `orbit.core.mcp.server.mount_streamable_http`
  refusent explicitement). Aucune fuite du modèle d'auth stdio vers HTTP :
  chaque transport a son chemin distinct (arch. 13 §6, §12 vigilance).
- Le serveur MCP n'est **pas** monté sur l'ASGI central en v1 : le transport
  stdio ne passe pas par le serveur HTTP. La frontière ASGI pour Streamable
  HTTP est laissée en place, non implémentée. C'est la seule lecture
  cohérente entre arch. 13 §3.1 (« stdio v1 ») et la mention « ASGI central »
  du §5 du prompt (voir Divergences).

## Fichiers créés / modifiés

### Créés
- `core/src/orbit/core/mcp/__init__.py`
- `core/src/orbit/core/mcp/models.py` — `McpEntry`, `McpEntryKind`.
- `core/src/orbit/core/mcp/errors.py` — mapping MCP ↔ Orbit (arch. 13 §7).
- `core/src/orbit/core/mcp/gateway.py` — `McpGateway` (Service + `McpProvider`).
- `core/src/orbit/core/mcp/server.py` — serveur `orbit-mcp` (SDK officiel),
  transport stdio, frontière Streamable HTTP.
- `sdk/src/orbit/sdk/mcp.py` — surface `ctx.mcp` et définitions.
- `tests/unit/test_mcp_error_mapping.py` — mapping ligne par ligne.
- `tests/unit/test_mcp_gateway.py` — découverte filtrée, routage, doublons,
  pause/arrêt, révocation, timeout, réconciliation.
- `tests/integration/test_mcp_exposition.py` — client MCP officiel en mémoire.
- `tests/integration/test_mcp_stdio.py` — transport stdio réel (sous-processus).
- `prompts/reports/08-01-mcp-exposition-report.md` — ce rapport.

### Modifiés
- `core/pyproject.toml` + `uv.lock` — dépendance `mcp>=1.28,<2` (SDK officiel,
  seule dépendance MCP autorisée).
- `core/src/orbit/core/app.py` — construction/enregistrement du `McpGateway`,
  câblage au `SdkContextFactory`, propriété `mcp_gateway`.
- `core/src/orbit/core/sdkhost/factory.py` — provider `ctx.mcp`, boucle hôte,
  `reconcile_mcp`.
- `core/src/orbit/core/plugins/lifecycle/manager.py` — appels de
  réconciliation MCP (in-process et subprocess), câblage strict uniquement.
- `core/src/orbit/core/version.py` — `ORBIT_SDK_VERSION` = 1.5.0.
- `sdk/src/orbit/sdk/{context.py,_host.py,__init__.py,version.py}`,
  `sdk/pyproject.toml`, `sdk/CHANGELOG.md` — surface `ctx.mcp`, SDK 1.5.0.
- `tests/unit/test_sdk_context.py`, `tests/unit/test_admin_api_settings.py`,
  `tests/integration/test_event_bus_wiring.py` — attentes mises à jour pour la
  nouvelle surface, la version SDK et l'ordre d'arrêt du nouveau service.

> Les ~130 modifications non commitées des phases précédentes sont
> préservées telles quelles ; `documentation/` n'a reçu aucune modification.

## Architecture

### McpGateway
Service Core (`mcp-gateway`) déclaré après les registres de permissions et le
`PluginRegistry`. Il consomme uniquement `CapabilityRegistry`,
`PermissionManager`, `AuthorizationRegistry`, `AuditLog`, `PluginRegistry` et
l'`EventBus` ; il n'ouvre aucun port (GLOB-001). Il implémente aussi le
contrat SDK `McpProvider` (comme `ToolManager`/`ApiGateway`) et partage le
`QuotaEnforcer` unique des surfaces.

### Enregistrement
`ctx.mcp.register_*` (Initialize seulement) → provider Core → capacité
`kind: mcp` exposée via `SdkCapabilitiesProvider.expose_capability`
(identité vérifiée PERM-004, ledger LC-006). Les entrées runtime (handler
compris) vivent dans la table du gateway, jamais persistées (CORE-003). Un nom
MCP (par famille) est globalement unique sur `orbit-mcp` : le second
enregistrement, même par un autre plugin, est rejeté (`CapabilityExposeError`).

### Découverte filtrée
`tools/list`, `resources/list`, `prompts/list` agrègent les entrées des
plugins en service (`active`/`degraded`) et invokables, puis filtrent par
`PermissionManager.evaluate(principal, ref)` : deux clients `mcp-client:*`
avec des grants différentes obtiennent des listes différentes. Aucun cache :
chaque appel réévalue. La découverte n'accorde jamais l'invocation (ARCH-004).

### Routage
`tools/call` (et `resources/read`, `prompts/get`) résolvent le nom/URI vers
l'entrée et son plugin fournisseur, puis exécutent le pipeline
`CapabilityInvocationPipeline` (identification → `check()` → vivacité →
encadrement/quota/validation/timeout → audit). Le gateway n'appelle jamais un
plugin en direct (CORE-006).

### Mapping des erreurs
`CapabilityNotFound` → `MethodNotFound` (`NOT_FOUND`) ; `ValidationFailed` →
`InvalidParams` (`VALIDATION_FAILED`) ; `OperationTimeout` → `InternalError`
(`INTERNAL: TIMEOUT`, timeout Orbit masqué) ; `CapabilityUnavailable` →
`InternalError` (`CAPABILITY_UNAVAILABLE`) ; `PermissionDenied` →
`InternalError` (`PERMISSION_DENIED`, toujours audité en amont) ;
`QuotaExceeded` → `INTERNAL: QUOTA_EXCEEDED` ; tout le reste → `INTERNAL`.
Aucun message ne contient de stack trace ni de chemin système (API-ERR-002).

### Audit et vivacité
Connexions et découvertes sont ajoutées à l'`AuditLog` (`mcp.connection`),
les décisions d'invocation (accordées **et** refusées) par le
`PermissionManager`. Un plugin arrêté voit ses entrées retirées de la
découverte et conservées comme « retirées » pour répondre
`CAPABILITY_UNAVAILABLE` (au lieu d'un `NOT_FOUND` trompeur) ; un plugin en
pause reste inventorié avec statut `paused` → `CAPABILITY_UNAVAILABLE`. Une
révocation de grant échoue à l'invocation suivante (PERM-005/CAP-005).

### Réconciliation manifeste
Le manifeste déclare chaque entrée MCP comme capacité `kind: mcp` nommée
`<tool|resource|prompt>.<name>`. Une entrée déclarée non enregistrée est
**bloquante** (activation compensée) ; une entrée enregistrée non déclarée est
signalée (warning + événement `core.mcp.reconciliation`), même politique de
rétrogradation que les outils (06-01).

## Tests exécutés et résultats

### Qualité
- `uv run ruff check core/src sdk/src tests` → **All checks passed**.
- `uv run ruff format --check core/src sdk/src tests` → **262 files already formatted**.
- `uv run mypy` → **Success: no issues found in 152 source files**.

### Tests MCP ciblés
- `uv run pytest tests/unit/test_mcp_error_mapping.py tests/unit/test_mcp_gateway.py tests/integration/test_mcp_exposition.py tests/integration/test_mcp_stdio.py -q` →
  **38 passed in 4.41s**.

### Suites impactées (extrait)
- `tests/unit/test_sdk_context.py`, permissions, capability registry,
  authorization registry, tool registry, lifecycle registrations,
  `tests/integration/test_bootstrap.py`, `test_permission_manager_integration.py`,
  `test_tool_invocation.py`, `test_sdk_contract.py` → premier run
  **114 passed, 2 failed** (attentes obsolètes : `ctx.mcp` désormais exposé,
  version SDK 1.5.0) ; après mise à jour des attentes, les deux cas passent
  (**2 passed**) et la suite complète repasse.

### Suite complète
- `uv run pytest` (équivalent `make test` après lint/typage) → premier run
  complet : **1373 passed, 2 failed, 4 warnings in 456.12s**, les deux échecs
  étant des attentes obsolètes liées à cette phase
  (`test_admin_api_settings` : version SDK 1.5.0 ; `test_event_bus_wiring` :
  ordre d'arrêt du nouveau service `mcp-gateway`). Les deux attentes ont été
  corrigées et re-vérifiées : **2 passed**.
- Second run complet (après corrections) : **1375 passed, 4 warnings in
  514.82s (0:08:34)**. Le test stdio (`test_mcp_stdio.py`) a été ajouté après
  le démarrage de ce run et a été exécuté séparément : **1 passed**.

## Critères d'acceptation (preuve)

1. **`orbit-mcp` joignable via stdio, sans port HTTP supplémentaire** — PASS.
   Preuve : `tests/integration/test_mcp_stdio.py` lance un vrai sous-processus
   stdio et l'initialise avec le `ClientSession` officiel (`list_tools` +
   `call_tool` réussis). Le sous-processus n'ouvre aucun port.
2. **Outil, ressource et prompt d'un plugin actif apparaissent pour le client autorisé** — PASS.
   Preuve : `test_resource_and_prompt_appear_with_grants`, et `list_tools` dans
   `test_discovery_is_filtered_per_client`.
3. **Deux clients `mcp-client:*` avec des grants différentes voient des listes différentes** — PASS.
   Preuve : `test_two_principals_see_different_lists` (unitaire) et
   `test_discovery_is_filtered_per_client` (intégration).
4. **Toute invocation traverse `check()` avec audit, y compris les refus** — PASS.
   Preuve : `test_invocation_without_grant_is_denied_and_audited` +
   `test_denied_invocation_is_visible_and_audited` (entrée `access.denied`
   vérifiée dans l'AuditLog, message `PERMISSION_DENIED` visible).
5. **Mapping arch. 13 §7 implémenté et testé ligne par ligne** — PASS.
   Preuve : `test_mcp_error_mapping.py` (paramétrage des 8 cas + complétude de
   la table + non-fuite de chemins/traces).
6. **L'arrêt d'un plugin retire immédiatement sa surface de la découverte** — PASS.
   Preuve : `test_stopped_plugin_is_hidden_and_unavailable` (unitaire) et
   `test_stopped_plugin_disappears_and_is_unavailable` (intégration, via client
   MCP réel) ; pause couverte aussi.
7. **Aucune documentation modifiée ; aucun commit** — PASS.
   Preuve : `git status --short documentation/` vide ; aucun commit créé.

## Écarts / limites

- **HTTP/SSE (Streamable HTTP)** : non implémenté, frontière explicite et
  testée (refus). Token révocable par client distant à implémenter dans un
  prompt dédié (arch. 13 §3.1, OQ-05/DEC-V23).
- **IPC subprocess** : l'enregistrement `ctx.mcp` n'est câblé que pour les
  activations in-process. Un plugin subprocess reçoit un provider absent →
  `CapabilityUnavailable` (comportement documenté « not wired deployment »),
  comme certaines surfaces des phases précédentes. Le pont Host Agent pourra
  être ajouté sans changement de contrat SDK.
- **ToolRegistry** : `tools/call` réutilise le pipeline de capacités CORE-006
  (mécanisme validé en 05-02) ; il n'est pas re-branché sur le `ToolRegistry`
  de 06-01 car les entrées MCP ne sont pas des outils natifs de ce registre.
  Le branchement serait possible plus tard sans changer la surface MCP.
- **Granularité d'audit de découverte** : une entrée par requête de liste
  (avec nombre d'objets retournés et nombre de grants), pas une par objet.
- **Point d'entrée CLI** : le serveur stdio est exposé comme fonction
  (`orbit.core.mcp.server.run_stdio`) et exercé en sous-processus par les
  tests ; aucune sous-commande `orbit mcp` dédiée n'a été ajoutée (hors du
  périmètre strict du prompt).

## Divergences documentaires éventuelles (à valider, non appliquées)

- arch. 13 §3.1 recommande « stdio v1 » mais le prompt §5 mentionne aussi un
  montage sur l'ASGI central. En v1, stdio ne passe pas par l'ASGI : nous
  avons suivi la recommandation de transport et laissé la frontière ASGI
  (Streamable HTTP) non implémentée. Une clarification de la doc serait utile
  (via `documentation-corrections.md`, après validation humaine).
- arch. 13 §3.2 illustre une URI de ressource `orbit://plugins/<id>/…` :
  implémenté comme URI par défaut, surchargeable par le plugin.

## Décisions nécessitant une intervention humaine

1. Valider le statut (VALIDATED proposé ; PARTIAL si la frontière HTTP/SSE est
   considérée comme un report formel).
2. Valider le pin `mcp>=1.28,<2` (API serveur v1 stable ; migration 2.x à
   planifier).
3. Décider si l'IPC subprocess de `ctx.mcp` doit être ouvert dans un prompt
   ultérieur.
