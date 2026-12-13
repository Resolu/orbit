# PROMPT 06-02 — Outils natifs (fournisseur virtuel `core`)

| | |
|---|---|
| **Identifiant** | 06-02 |
| **Phase** | 06 — Système d'outils |
| **Ordre** | 34 / 51 |
| **Prérequis** | 06-01 VALIDATED · 00-03 VALIDATED · décision OQ-09 tranchée dans `prompts/reports/decisions-journal.md` |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) : les outils natifs ressemblent à des fonctionnalités mais sont traités comme des **plugins internes fournis par le Core** — un **fournisseur virtuel** d'identifiant `core` enregistré dans le même ToolRegistry avec le même contrat (TOOL-005, DEC-P12, arch. 01 §2.2). Aucun chemin de code privilégié : les outils natifs passent par la chaîne d'autorisation standard (check, validation de schéma, timeout, quotas, audit) comme n'importe quel outil de plugin. Le périmètre v1 des outils natifs est la question **OQ-09** ; chaque outil est une surface d'attaque et un engagement de compatibilité (arch. 17 §4, 18).

## 2. Objectif

Implémenter le périmètre v1 des outils natifs **tel que tranché en 00-02** (journal des décisions) : fournisseur virtuel `core`, outils déclarés en ToolDefinition standard, exécutés à travers la chaîne d'autorisation et d'encadrement standard du ToolManager, avec sandbox pour les outils fichiers.

## 3. Prérequis à vérifier

1. Prompt **06-01 VALIDATED** : ToolRegistry, ToolManager, `ctx.tools` opérationnels.
2. **Décision OQ-09** : vérifier dans `prompts/reports/decisions-journal.md` que le périmètre v1 des outils natifs est explicitement tranché (statut VALIDATED avec option retenue). Si la décision est DEFERRED/RESTE-OPEN : s'arrêter avec **BLOCKED** et demander le tranchage — ne pas choisir un périmètre soi-même.
3. Registres et PermissionManager (05-01/05-02) VALIDATED : refus par défaut, quotas, audit.
4. Vérifier les autres décisions du journal impactant ce prompt (ex. OQ-07 pour les secrets si des outils en ont besoin ; OQ-01 pour la version de Python).

## 4. Documents à consulter

1. `documentation/architecture/14-tool-system.md` — §6 (outils natifs : catégories suggérées, risque par défaut, contrainte de neutralité), §2 (ToolDefinition), §5 (outils natifs et politique par défaut de 12 §3).
2. `documentation/architecture/01-vision-and-principles.md` — §2.2 (cas limite assumé : outils natifs comme plugins internes, DEC-P12, ARCH-001).
3. `documentation/architecture/17-security.md` — §4 (contrôles : outils `dangerous`, sandbox fichiers, validation des entrées), §2 (surface d'attaque).
4. `documentation/architecture/12-permissions-and-authorization.md` — §3 (politique par défaut : liste d'outils « sûrs », refus sinon), §7 (audit), §8 (quotas).
5. `prompts/reports/decisions-journal.md` — tranchage OQ-09 (périmètre exact, options retenues) et toute décision associée (OQ-07, quotas par défaut).
6. `documentation/architecture/15-configuration-and-storage.md` — emplacement de `data/` (racine de la sandbox fichiers, DEC-V17).
7. `documentation/architecture/18-versioning-and-compatibility.md` — §2.2 (contrats de capacité : engagement de compatibilité des outils natifs).

## 5. Tâches à réaliser

1. **Fournisseur virtuel `core`** : implémenter l'enregistrement des outils natifs dans le ToolRegistry avec `provider = "core"`, via exactement le même chemin que celui d'un plugin (même `ToolDefinition`, même ToolRegistry, même ToolManager) ; aucun appel direct au handler en dehors de la chaîne d'invocation standard — ce point est l'objet du test « neutralité » (§8).
2. **Implémentation du périmètre v1 décidé en 00-02** — recommandation de la documentation (OQ-09, option b) : catégories **données** (JSON/XML/CSV : parse, sérialisation, requêtes — `safe`), **HTTP sortant** (fetch/download — `effectful`), **fichiers** (lecture/écriture/renommage **sandboxés** — `effectful`/`dangerous` selon l'opération), **infos système** (infos système, dates/conversions — `safe`) ; **exécution de commandes** : si retenue en 00-02, `risk: dangerous`, `audited` forcée, **désactivée par défaut** (aucun auto-autorisation, autorisation explicite par consommateur, restrictions d'environnement documentées) ; ajuster la liste exacte au tranchage enregistré, sans ajouter d'outil hors périmètre.
3. **Sandbox des outils fichiers** : chemins **rootés sur `data/`** et les répertoires explicitement autorisés par la configuration du Core ; normalisation et résolution des chemins (rejeter `..`, liens symboliques sortant de la racine, chemins absolus hors périmètre) ; toute tentative d'évasion est refusée avec erreur typée et journalisée.
4. **Autorisation standard** : chaque outil natif est activé par (consommateur, outil) via le ToolManager ; la politique par défaut (12 §3) n'auto-autorise que les outils `safe` les plus triviaux définis dans la liste « sûrs » configurée — vérifier la liste réelle contre le journal des décisions ; tout le reste est refus par défaut (API/plugin/MCP).
5. **Contrats et compatibilité** : chaque outil natif porte une version majeure dans sa `CapabilityRef` (`tool:core.<name>@1`) ; documenter que le périmètre v1 est un engagement de compatibilité (18) ; description utilisateur claire (elle sera montrée dans les autorisations et MCP).
6. **Audit et quotas** : les outils `effectful`/`dangerous` sont audités (12 §7) ; quotas standard appliqués ; les refus sont journalisés comme tout refus.
7. **Neutralité ARCH-001** : documenter dans le compte rendu où réside l'*implémentation* des outils natifs (module Core ou plugin interne livré avec Orbit, option prévue par 14 §6) et justifier le choix au regard du tranchage 00-02 — la frontière Core/métier doit rester nette.

## 6. Contraintes techniques

- Règles structurantes : TOOL-005, TOOL-001/002, TOOL-003, DEC-P12, ARCH-001, ARCH-004, PERM-001/003, SEC-001.
- **Aucun chemin de code privilégié** : interdiction formelle d'un branchement spécial `if provider == "core"` dans la chaîne d'invocation qui contournerait check/validation/timeout/audit.
- Les outils natifs n'ouvrent aucun accès direct au système hors de leur définition : la sandbox fichiers est la seule surface disque ; pas d'écriture hors `data/` et répertoires autorisés (17 §4).
- **Interdiction de modifier `documentation/`** ; correction nécessaire → signalée dans le compte rendu.
- Si une tâche nécessite de modifier un composant d'une phase précédente (ex. ToolManager de 06-01, configuration 01-04 pour la liste des répertoires autorisés) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander une validation si une décision VALIDATED est remise en cause.
- **Aucun commit ni push git automatiques.**
- Tout écart entre la recommandation OQ-09 de la documentation et le tranchage de 00-02 se résout **en faveur du journal des décisions** (produit par 00-02 avec le commanditaire) ; l'écart est signalé dans le compte rendu.

## 7. Fichiers et composants concernés

- Core : module des outils natifs (fournisseur virtuel `core`), enregistré au démarrage du Core dans le ToolRegistry ; configuration de la sandbox fichiers (`config/orbit.toml` : répertoires autorisés, liste d'outils « sûrs »).
- ToolRegistry/ToolManager : consommation uniquement (aucune modification attendue ; toute nécessité est traitée selon la procédure de modification imprévue).
- Tests : suite d'outils natifs (par outil + sandbox + neutralité).
- Pas d'UI dans ce prompt (06-03).

## 8. Tests attendus

Unitaires et d'intégration, au minimum :

1. **Chaque outil du périmètre retenu** : invocation nominale (données, HTTP sortant, fichiers, infos système — selon périmètre) avec schéma respecté et audit produit.
2. **Restrictions de chemins (cas d'échec obligatoires)** : lecture/écriture hors `data/` → refus ; traversée par `..` → refus ; lien symbolique pointant hors racine → refus ; chemin absolu hors répertoires autorisés → refus ; chaque refus journalisé.
3. **Refus par défaut** : un plugin sans activation sur un outil natif → `PermissionDenied` ; un outil `dangerous` (si exécution de commandes retenue) → refusé par défaut même avec `permissions.recommended`, autorisation explicite requise, audit systématique à l'invocation.
4. **Neutralité (DEC-P12)** : le même test de chaîne d'invocation (check → schéma → timeout → audit) s'applique à un outil `core` et à un outil de plugin sans dérogation — par exemple vérifier qu'un outil natif dont le handler dépasse le timeout reçoit `OperationTimeout` comme un outil de plugin.
5. **Exécution de commandes (si retenue)** : désactivée par défaut, audit complet, comportement documenté ; sans autorisation explicite, aucun shell n'est accessible.
6. **HTTP sortant** : timeout appliqué, pas d'accès au-delà de la définition de l'outil (pas de tunnel générique non déclaré).
7. **Compatibilité** : les refs `tool:core.<name>@1` sont stables dans le registre ; une désactivation du fournisseur virtuel n'est pas possible via le cycle de vie plugin (le `core` n'est pas un plugin désinstallable) — vérifier ce comportement.

## 9. Critères d'acceptation

1. Tous les outils du périmètre OQ-09 tranché sont enregistrés sous le fournisseur `core` dans le ToolRegistry standard, avec schéma, risque et timeout.
2. Aucun outil natif n'est invocable sans activation explicite par (consommateur, outil), hors les exceptions « sûres » configurées.
3. Les outils fichiers ne peuvent ni lire ni écrire hors de `data/` et des répertoires autorisés, y compris via `..` ou liens symboliques.
4. Chaque outil natif passe par la chaîne d'invocation standard (check, validation, timeout, audit) — aucune dérogation détectable.
5. Les outils `dangerous` éventuels sont désactivés par défaut et audités systématiquement.
6. Le périmètre livré correspond exactement au tranchage de `prompts/reports/decisions-journal.md` (ni plus, ni moins).

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, liste exacte des outils livrés (nom, risque, audited, sandbox), tests exécutés et résultats (y compris tentatives d'évasion de sandbox), critères d'acceptation validés avec preuve, risques identifiés (surface d'attaque ajoutée — arch. 17 §4), décisions nécessitant une intervention humaine (ex. liste « sûre » initiale, répertoires autorisés par défaut).

- **VALIDATED** : périmètre conforme au tranchage OQ-09, sandbox prouvée par tests négatifs, neutralité de la chaîne vérifiée.
- **PARTIAL** : sous-ensemble d'outils livré avec le reste explicitement listé (et assumé).
- **BLOCKED** : décision OQ-09 absente ou partielle dans le journal.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et les fichiers de prompts.
- ToolRegistry/ToolManager (06-01) et le PermissionManager (05-02) : consommation uniquement.
- `prompts/reports/decisions-journal.md` (produit et maintenu par 00-02/00-03 — on le lit, on ne l'écrit pas).

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne pas implémenter un périmètre « raisonnable » si le journal en tranche un autre : la décision OQ-09 vient du commanditaire ; une divergence non résolue est un BLOCKED, pas un choix d'implémentation.
- La sandbox fichiers n'est pas une sandbox OS : elle borne les chemins **de l'outil**, pas les droits du processus (ARCH-007, 17 §4) — le libellé de l'outil et la documentation doivent le dire honnêtement.
- Attention aux chemins Windows vs POSIX (résolution, séparateurs, casse) : la normalisation doit être testée sur la plateforme cible.
- Ne pas transformer HTTP sortant en proxy générique non audité : un outil natif est un contrat borné ; tout élargissement est un changement de périmètre (OQ-09), pas un détail d'implémentation.
- Les infos système (noms d'hôte, chemins, variables d'environnement) peuvent divulguer des données sensibles : restreindre les champs exposés et le documenter (17 §4, masquage).
- Ne pas enregistrer les outils natifs pendant l'Initialize d'un pseudo-plugin : le fournisseur virtuel `core` s'enregistre au démarrage du Core, mais **via le même registre** — vérifier que le rapprochement MANIFEST-001 ne s'applique pas au `core` (pas de manifeste) sans créer de branche dans la chaîne d'invocation.
