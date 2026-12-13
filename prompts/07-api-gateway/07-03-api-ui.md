# PROMPT 07-03 — UI de l'API Gateway

| | |
|---|---|
| **Identifiant** | 07-03 |
| **Phase** | 07 — API Gateway |
| **Ordre** | 38 / 51 |
| **Prérequis** | 07-02 VALIDATED · 04-06 VALIDATED · 00-03 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit opère un serveur web unique possédé par le Core (DEC-V07) : la page `/api` ne fait que **révéler** ce que le Core route — routes enregistrées par les plugins, leur état, leurs erreurs. La page est en **lecture large** ; aucune action d'écriture sur les routes (elles sont gérées par le cycle de vie des plugins), la seule écriture possible étant la gestion des clés API si OQ-05(b) est retenu. L'UI n'est jamais une frontière de sécurité (CUI-1701) : elle reflète les états et décisions appliqués par le Core (07-01/07-02) et applique la distinction découverte ≠ autorisation (ARCH-004, rappel explicite dans l'onglet Découverte). Elle s'appuie sur le socle UI (04-01..04-04) et les pages Plugins (04-06).

## 2. Objectif

Implémenter la page `/api` : table des routes avec état aligné sur le plugin fournisseur, bandeau d'incohérence manifeste/inscriptions, onglet Erreurs récentes, onglet Découverte, section principaux `http-client:*` avec gestion des clés si retenue — conformément à `documentation/ui/09-api.md`.

## 3. Prérequis à vérifier

1. Prompt **07-02 VALIDATED** : authentification externe, principaux `http-client:*`, gestion des clés (si retenue par OQ-05), journalisation des requêtes.
2. Prompt **07-01 VALIDATED** (transitif) : ApiGateway (routage, états 404/503, découverte OpenAPI, garde-fou `PLUGIN_ERROR` + `request_id`).
3. Prompt **04-06 VALIDATED** : pages Plugins (liens croisés, états de plugin, CUI-106) ; socle UI 04-01..04-04 VALIDATED.
4. Consulter `prompts/reports/decisions-journal.md` : tranchage **OQ-05** (mécanisme retenu : la section principaux/clés n'est implémentée que si les clés nommées sont retenues) et état d'UI-EVOL-04 si les Shared Components sont concernées.

Si un prérequis manque : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/ui/09-api.md` — **intégralement** (wireframe, détail de route, onglets Erreurs récentes et Découverte, section authentification, états, responsive, règles CUI-901 à CUI-905).
2. `documentation/ui/01-ux-principles.md` — CUI-104, CUI-106 (liens croisés), CUI-107 (identifiants mono copiables), CUI-101 (surveillance sans interaction).
3. `documentation/ui/03-navigation.md` — CUI-312 (routes `/api`, `/api/{plugin_id}/{api_name}/v{major}`), CUI-306 (tabs/nav secondaire).
4. `documentation/ui/17-security-and-permissions.md` — §1 (responsabilités), §3 (jeton local, gestion des clés), §4 (confirmations).
5. `documentation/ui/11-monitoring.md` — §4 (source commune des erreurs API : la vue est filtrée sur le domaine API).
6. Architecture de référence : `documentation/architecture/10-api-gateway.md` §4/§7/§9 (états de route, découverte, codes d'erreur canoniques), §8 (principaux externes) ; `documentation/architecture/12-permissions-and-authorization.md` §7 (audit) ; `documentation/architecture/16-monitoring-and-errors.md` (ERR-002/003) si nécessaire au format des erreurs.
7. `documentation/design-system/validation/checklist.md` (V-01..V-37) ; `documentation/design-system/components/` (Badge, Status, Table, Tabs, Code Block).

## 5. Tâches à réaliser

1. **Page `/api` — onglet Routes** : table des routes (méthode en Badge neutre mono, chemin complet mono copiable avec troncature centrale TYPO-007, version, état, erreurs 24 h, fournisseur, latence moyenne si mesurée) ; **CUI-901** : l'état d'une route suit l'état du plugin fournisseur (`active` — plugin actif ; `down` — arrêté/pause, 503 ; `error` — plugin en échec) avec tooltip citant les codes canoniques (`PLUGIN_INACTIVE`…) ; mises à jour via le temps réel de la phase 04.
2. **Bandeau d'incohérence (CUI-902)** : une collision de route n'existe pas dans la table (le Core la refuse) ; si le rapprochement manifeste/inscriptions détecte une incohérence (MANIFEST-001), afficher un bandeau d'erreur en tête de table avec le plugin et la route en cause, et un lien vers le détail du plugin (état `InstalledInvalid`/`Failed`).
3. **Détail d'une route (side panel)** : chemin complet + chemin relatif déclaré (copie KV-002), schémas requête/réponse en Code Block replié (CUI-904 : seuls les contrats déclarés sont affichés), fournisseur (lien), permission associée (lien vers la grant consommateur × capacité dans `/permissions`), dernières erreurs (résumé exploitable + `request_id` copiable + lien logs, CUI-903).
4. **Onglet Erreurs récentes** : table des erreurs API agrégées (horodatage, route, code canonique, `request_id`, plugin) ; filtres par code et par plugin ; liens par ligne vers le plugin et ses logs ; **CUI-903** : format ERR-002/003 — message exploitable, jamais d'exception brute, détails techniques repliés.
5. **Onglet Découverte** : liens vers `/api/core/openapi.json`, `/api/plugins` et `/api/plugins/<id>/openapi.json` ; **rappel explicite affiché** : « L'inventaire est public — l'invocation reste autorisée par grant » (ARCH-004).
6. **Principaux `http-client:*` et gestion des clés** (si OQ-05(b) retenu dans `prompts/reports/decisions-journal.md`) : liste des principaux connus et de leurs grants (nom, créé le, dernier usage, révocation) ; rappel du refus par défaut (API-AUTH-001) en tête ; création/révocation de clé via l'API d'administration avec confirmation (CUI-905 : écriture confirmée et auditable, révélation unique à la création) ; si le mécanisme n'est pas retenu, la section affiche l'état d'auth local sans actions d'écriture.
7. **États de la page** : Loading (skeletons), Empty (« No plugin routes registered » + description + lien Plugins), Error (Error State + Retry ; état du gateway rendu dans le header, CONN-001), Partial (tooltip sur les routes dont les stats sont indisponibles, EMPTY-007).

## 6. Contraintes techniques

- Règles structurantes : CUI-901..905, CUI-104, CUI-106/107, CUI-1701/1703/1705.
- Page en **lecture seule** sur les routes (CUI-905) : aucune écriture sur le routage ; les seules écritures possibles concernent les clés (si retenues) et sont confirmées et auditées côté Core.
- Les codes d'erreur affichés sont les codes canoniques de 10 §9 ; jamais d'exception brute ni de contenu de handler ou de payload d'erreur brut (CUI-904).
- Contenu fourni par les plugins (descriptions, noms) : texte pur, échappé/tronqué (CUI-1705, TYPO-007).
- **Interdiction de modifier `documentation/`** ; toute divergence constatée est signalée dans le compte rendu.
- Si une tâche nécessite de modifier un composant d'une phase précédente (ex. header/temps réel de 04-04, détail plugin de 04-06, endpoints d'erreur de 07-01) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander une validation si une décision VALIDATED est remise en cause.
- **Aucun commit ni push git automatiques.**
- Les branches conditionnelles (gestion des clés selon OQ-05) suivent strictement `prompts/reports/decisions-journal.md` ; à défaut de tranchage, appliquer la variante lecture seule et le signaler.

## 7. Fichiers et composants concernés

- UI Host : page `/api` (onglets Routes / Erreurs récentes / Découverte, section principaux externes), composants (badge de méthode, bandeau d'incohérence, side panel de route).
- Core : consommation des endpoints de 07-01/07-02 (routes, erreurs, découverte, clés) ; aucun changement du gateway lui-même.
- Tests : tests E2E de la page `/api` ; mise à jour des tests de navigation de 04-03.

## 8. Tests attendus

Unitaires (composants) et E2E, au minimum :

1. **Table des routes** : affichage méthode/chemin/version/état ; état aligné sur le plugin — activer/désactiver un plugin met la route à `active`/`down` sans rechargement de page (temps réel) ; tooltip avec code canonique (`PLUGIN_INACTIVE`).
2. **Bandeau d'incohérence** : forcer un écart manifeste/inscriptions (plugin dont une capacité déclarée n'est pas enregistrée) → bandeau avec plugin, route et lien vers le détail ; une collision rejetée par le Core n'apparaît jamais comme une ligne de table.
3. **Erreurs récentes** : déclencher une exception dans un handler → ligne avec `PLUGIN_ERROR`, `request_id` copiable, aucun stack trace visible (test : contenu des chaînes affichées) ; filtres par code et plugin fonctionnels.
4. **Découverte** : les trois liens (agrégé, inventaire, par plugin) répondent ; le rappel ARCH-004 est affiché.
5. **Principaux et clés (si retenus)** : liste avec dernier usage ; création de clé (révélation unique), révocation (confirmation, effet immédiat vérifié par une requête suivante refusée) ; chaque écriture auditable.
6. **Cas d'échec** : endpoints indisponibles → Error State + Retry ; plugin supprimé sous les yeux → ligne retirée sans erreur bloquante.
7. **A11y et design system** : checklist V-01..V-37 passée sur la page.

## 9. Critères d'acceptation

1. La page `/api` liste toutes les routes avec état aligné sur le plugin fournisseur (CUI-901) et mises à jour en temps réel.
2. Une incohérence manifeste/inscriptions apparaît en bandeau avec lien vers le plugin (CUI-902), jamais comme une ligne de table incohérente.
3. L'onglet Erreurs récentes affiche les erreurs au format exploitable avec `request_id` copiable et liens plugin/logs (CUI-903), sans exception brute.
4. L'onglet Découverte expose les liens OpenAPI avec le rappel explicite « inventaire public, invocation autorisée par grant » (ARCH-004).
5. Les principaux `http-client:*` et la gestion des clés sont conformes au tranchage OQ-05, en lecture seule si les clés ne sont pas retenues (CUI-905).
6. La page n'expose jamais le contenu des handlers ni de payload d'erreur brut (CUI-904) et ne permet aucune écriture sur les routes.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, composants concernés, tests exécutés et résultats (E2E compris), critères d'acceptation validés avec preuve (captures ou traces), résultats de la checklist V-01..V-37, risques identifiés, décisions nécessitant une intervention humaine (ex. section clés appliquée ou différée selon OQ-05).

- **VALIDATED** : vues conformes à `documentation/ui/09-api.md`, temps réel vérifié, gestion des clés conforme au tranchage (ou lecture seule assumée), checklist passée.
- **PARTIAL** : restes identifiés (ex. latence moyenne non mesurée) listés.
- **BLOCKED** : ApiGateway/auth (07-01/07-02) ou socle UI insuffisant.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et les fichiers de prompts.
- L'ApiGateway, l'authentification (07-01/07-02) et les registres (05-01) : consommation uniquement.
- Les pages natives existantes au-delà des extensions listées (navigation, liens croisés).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- L'état de route (`active`/`down`/`error`) est un **reflet** de l'état du plugin, pas un état propre à la page : ne jamais stocker localement l'état, toujours le dériver des données Core (CUI-901).
- Ne pas réimplémenter la vue Monitoring dans l'onglet Erreurs récentes : même source, filtrage sur le domaine API (09 §4) — éviter la duplication de logique de filtrage.
- Le rappel ARCH-004 de l'onglet Découverte est un texte affiché, pas une décoration : il doit rester exact si le tranchage OQ-05 change (principaux externes).
- Les valeurs de clés ne sont jamais affichées après création (révélation unique, CUI-905/SEC-004) : un test doit vérifier l'absence de la valeur dans toute réponse ultérieure.
- Les noms et descriptions de plugins dans la table sont du contenu de plugin : texte pur, échappé (CUI-1705).
- Ne pas ajouter d'actions d'écriture sur les routes « par commodité » (redémarrage de route, bascule de version) : CUI-905 l'interdit ; ces actions vivent dans les pages Plugins.
