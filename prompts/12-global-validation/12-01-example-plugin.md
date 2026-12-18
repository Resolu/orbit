# PROMPT 12-01 — Plugin complet d'exemple

| | |
|---|---|
| **Identifiant** | 12-01 |
| **Phase** | 12 — Validation globale |
| **Ordre** | 49 / 51 |
| **Prérequis** | 00-03, 06-02, 07-01, 08-03, 09-03 VALIDATED ; décisions de `prompts/reports/decisions-journal.md` disponibles |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) : les plugins n'accèdent au Core qu'au travers du SDK `orbit.sdk` (ARCH-002) et ne communiquent jamais directement entre eux (ARCH-003) — toute interopérabilité passe par le système de capacités (découverte ≠ autorisation, ARCH-004 ; demande d'accès asynchrone, CAP-003 ; accord utilisateur, CAP-004 ; révocation immédiate, CAP-005). Un plugin expose des capacités typées (`api`, `tool`, `mcp`, `event`, `generic` — 04 §5) décrites par un manifeste (05) et suit un cycle de vie strict (06) : enregistrements en Initialize, travail en Start, arrêt idempotent en Stop. La réussite d'un plugin complet sans toucher au Core démontre ARCH-005 (extensibilité sans modification du Core).

## 2. Objectif

Écrire un plugin de référence (profil « connecteur ») qui exerce l'ensemble des surfaces du SDK : exposition de routes API, d'outils, de vues UI, d'événements et d'une interface MCP ; consommation de la configuration, du stockage, d'outils natifs et d'une capacité d'un autre plugin avec le cycle complet découverte → demande → invocation → révocation. Il sert d'exemple canonique pour la documentation développeur (12-03) et de socle aux tests globaux (12-02).

## 3. Prérequis à vérifier

- 09-03 (UI des notifications) et 08-03 (UI MCP) sont VALIDATED ; la phase 12-02 n'existe pas encore (ce plugin la précède).
- Les phases 03 (SDK), 05 (permissions), 06 (outils), 07 (API Gateway), 08 (MCP) sont VALIDATED : `ctx.api`, `ctx.tools`, `ctx.mcp`, `ctx.capabilities`, `ctx.events`, `ctx.ui`, `ctx.storage`, `ctx.config`, `ctx.secrets` sont opérationnels.
- Un plugin fournisseur de capacité `generic` existe ou est fourni par ce prompt (voir tâche 2) pour démontrer la consommation inter-plugins.

## 4. Documents à consulter

- `documentation/architecture/04-plugin-architecture.md` — §5 (ce qu'un plugin expose), §6 (ce qu'il consomme), §8 (profils de plugins : ligne « Connecteur »).
- `documentation/architecture/05-plugin-manifest.md` — §2 (exemple complet annoté `github-connector`), §3 (référence des champs), §6 (cinq contrôles de validation).
- `documentation/architecture/07-plugin-sdk.md` — §2 (PluginContext), §3 (contrats de services), §4 (cycle de vie côté plugin), §6 (règles d'usage).
- `documentation/architecture/11-capability-system.md` — §8 (scénario de bout en bout « ci-monitor → github-connector »), §3–5 (découverte, demande, invocation).
- `documentation/architecture/10-api-gateway.md` — §3 (enregistrement des routes), §4 (routage), §9 (format d'erreur).
- `prompts/reports/decisions-journal.md` — décisions conditionnant l'exemple (mécanisme de rendu des pages plugins, OQ-09 outils natifs disponibles).

## 5. Tâches à réaliser

1. **Concevoir le plugin de référence** (profil connecteur, 04 §8) : un sujet métier simple et autoportant (le `github-connector` de la documentation peut servir de modèle, avec des données locales simulées — aucune dépendance réseau réelle obligatoire). Le placer dans `plugins/` comme un dossier standard (04 §2), jamais lié au code du Core.
2. **Fournir le partenaire de consommation** : s'il n'existe pas de second plugin exposant une capacité `generic`, écrire un second plugin minimal fournisseur (ex. `pr-feed@2`) pour démontrer la consommation inter-plugins ; sinon réutiliser l'existant. La communication entre les deux passe exclusivement par le CapabilityRegistry (ARCH-003).
3. **Expositions obligatoires** (enregistrées dans `on_initialize`, MANIFEST-001) :
   - au moins deux routes API (`kind: api`) avec schémas de requête/réponse, exposées sous `/api/plugins/<id>/…` (10 §3) ;
   - au moins deux outils (`kind: tool`) avec schémas d'entrée/sortie ;
   - au moins une vue UI (`ctx.ui.register_view`) conforme au contrat `orbit.ui` et au manifeste `ui.navigation` (PLUGIN-NAV-001) ;
   - au moins un type d'événement publié dans son espace `plugin.<id>.*` ;
   - une interface MCP (`kind: mcp` : au moins un outil MCP exposé, 13).
4. **Consommations obligatoires** (toutes après autorisation, ARCH-004) :
   - configuration validée par `config.schema` du manifeste, avec valeurs par défaut ;
   - stockage persistant (`ctx.storage`) pour l'état du connecteur ;
   - au moins un outil natif du fournisseur virtuel `core` (ex. `tool:core.http-request` selon le périmètre OQ-09 tranché) ;
   - la capacité `generic` d'un autre plugin, avec le cycle complet de 11 §8 : découverte (`discover`, statut `not_authorized`) → demande non bloquante (`request_access` avec raison) → mode dégradé en attendant l'accord → invocation autorisée → mode dégradé propre après révocation (gestion de `PermissionDenied` comme état normal, 07 §6).
5. **Manifeste complet** : toutes les sections de 05 §2 — identité, compatibilité (`orbit.min/max`, `sdk.min`), `entry`, `runtime.mode`, `dependencies`, `permissions.recommended` (suggestions, jamais des droits — DEC-V11), `capabilities`, `ui`, `config`. Le rapprochement déclarations/inscriptions (MANIFEST-001) doit être exact.
6. **Cycle de vie exemplaire** : `on_initialize` (enregistrements rapides uniquement), `on_start` (tâches de fond via `ctx.lifecycle.create_task`, tracées), `on_stop` idempotent et borné qui annule les tâches et ferme les connexions (PLUGIN-CLS-002/004), `health_check` retournant un rapport utile (16 §3).
7. **Usage strict du SDK** : aucun import de `orbit.core.*` ni de modules internes (ARCH-002) ; aucune référence directe à l'autre plugin (ARCH-003) ; ressources lues via `ctx.resources` (STRUCT-003).
8. **Tests E2E du scénario de 11 §8** : installation → activation → exposition des cinq types de capacités → consommation de l'outil natif → demande d'accès à la capacité `generic` → accord utilisateur (via l'API d'administration) → invocation → révocation → échec propre `PermissionDenied` → mise à jour mineure du fournisseur (capacité inchangée, aucune action requise côté consommateur) → désinstallation avec conservation des données.

## 6. Contraintes techniques

- Le plugin vit uniquement dans son dossier sous `plugins/` ; ses données dans `data/plugins/<id>/` (04 §4) ; rien dans le code du Core.
- Aucune modification de `documentation/` ; aucune modification des composants du Core ni du SDK : si une surface SDK nécessaire manque ou est incomplète, s'arrêter, le signaler dans le compte rendu et proposer la correction (c'est un résultat ARCH-005 précieux, pas un échec).
- En cas de modification imprévue d'un composant d'une phase précédente : expliquer pourquoi, identifier les conséquences, proposer la correction, et demander validation si une décision VALIDATED est remise en cause.
- Respecter les règles d'usage SDK (07 §6) : async pour les I/O, enregistrement en Initialize, `PermissionDenied` traité comme un état normal, jamais d'objet SDK sérialisé.
- La vue UI respecte le design system applicable aux plugins (V-32..V-37) — la revue détaillée est du ressort de la checklist, mais le plugin ne doit pas en être un contre-exemple.
- Pas de commit ni de push git automatiques ; code typé, lisible, gestion explicite des erreurs.

## 7. Fichiers et composants concernés

- `plugins/<connecteur>/` : `orbit.plugin.yaml`, `plugin.py`, paquet interne (`orbit_plugin/` : plugin, api, tools, mcp, events), `assets/`, `schemas/` (config + capacités), `requirements.txt`.
- Éventuellement `plugins/<fournisseur-minimal>/` (capacité `generic`).
- Tests E2E : répertoire de tests du dépôt (ex. `tests/e2e/example_plugin/`).
- Aucun fichier sous `orbit/core/` ni `orbit/sdk/` (sauf signalement, pas de modification).

## 8. Tests attendus

- **E2E du scénario 11 §8** (décrit en tâche 8) — cas nominaux et d'échec :
  - manifeste invalide ou écart déclarations/inscriptions → `InstalledInvalid`/`Failed` avec cause lisible ;
  - invocation d'une capacité non autorisée → `PermissionDenied` immédiat, entrée d'audit ;
  - révocation pendant une utilisation active → la prochaine invocation échoue, le plugin retombe en mode dégradé propre (pas de crash, pas de retry en boucle) ;
  - fournisseur arrêté (Stop) → `CapabilityUnavailable` côté consommateur ;
  - route API invoquée par un client externe sans grant → refus par défaut (API-AUTH-001) ;
  - exception dans un handler de route → `PLUGIN_ERROR` + `request_id`, sans fuite (API-ERR-001/002) ;
  - arrêt d'Orbit pendant le plugin actif puis redémarrage → état cohérent, tâches de fond réinitialisées ;
  - les cinq types de capacités du manifeste sont visibles dans les registres et l'UI correspondante (API, outils, MCP, notifications/événements, vues).
- **Test de conformité ARCH-002** : balayage des imports du plugin — aucun module interne du Core.

## 9. Critères d'acceptation

1. Le plugin (et le cas échéant son fournisseur partenaire) s'installe, s'active et fonctionne via le pipeline standard, sans aucune modification du Core ni du SDK.
2. Les cinq types d'exposition (API, outils, vues UI, événements, MCP) sont effectivement servis par Orbit et visibles dans l'UI.
3. Le cycle complet découverte → demande → accord → invocation → révocation se déroule conformément à 11 §8, avec audit.
4. Le manifeste est complet et le rapprochement MANIFEST-001 passe sans écart.
5. Le cycle de vie est correct : tâches tracées via `ctx.lifecycle`, Stop idempotent, aucune ressource résiduelle détectée par le HealthMonitor.
6. Aucun import du Core interne (ARCH-002) et aucune communication directe entre plugins (ARCH-003) — vérifié par test.
7. La mise à jour mineure du fournisseur ne demande aucune action côté consommateur (11 §8 étape 6).

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé ; description du plugin de référence et du partenaire ; résultats des tests E2E (y compris les cas d'échec) ; toute friction SDK rencontrée (surface manquante, contrat ambigu) avec proposition de correction — sans application ; confirmation qu'aucun composant du Core n'a été modifié ; chemins des fichiers créés.

- **VALIDATED** : plugin complet fonctionnel, scénario 11 §8 vert, aucun changement du Core.
- **PARTIAL** : plugin fonctionnel avec un point SDK signalé et contourné, restes listés avec proposition.
- **BLOCKED** : une surface SDK indispensable est manquante et sa correction nécessiterait une évolution non validée.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- `prompts/README.md` et les autres fichiers de `prompts/`.
- Le code du Core, du SDK, de l'UI Host et les plugins des phases précédentes (ex. `hello-world`).
- Les décisions VALIDATED : ARCH-002/003/004/005, DEC-V11, CAP-003/004/005, MANIFEST-001.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le but est de **démontrer ARCH-005**, pas de le forcer : toute tentation d'élargir le SDK « pour que ça passe » doit être signalée, jamais réalisée.
- Ne pas mélanger les rôles : le plugin consommateur n'est pas le fournisseur ; la communication inter-plugins passe uniquement par le registre de capacités.
- La demande d'accès est non bloquante (CAP-003) : le plugin doit fonctionner en mode dégradé avant l'accord — c'est un point que les implémentations oublient souvent ; le test de révocation doit le couvrir.
- Les schémas de capacités (`schemas/capabilities/*.schema.json`) doivent être cohérents avec ce qui est réellement enregistré (MANIFEST-004) : un écart est détecté en fin d'Initialize.
- Éviter les dépendances réseau réelles dans les tests : simuler le service distant pour rester déterministe.
- Ne pas oublier les événements : la publication doit rester dans l'espace `plugin.<id>.*` (PERM-001) et l'abonnement à autrui passer par une autorisation.
