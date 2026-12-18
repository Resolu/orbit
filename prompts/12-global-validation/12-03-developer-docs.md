# PROMPT 12-03 — Documentation développeur

| | |
|---|---|
| **Identifiant** | 12-03 |
| **Phase** | 12 — Validation globale |
| **Ordre** | 51 / 51 |
| **Prérequis** | 00-03, 12-02 VALIDATED |
| **Statut** | VALIDATED (2026-12-11) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) dont les plugins n'accèdent aux mécanismes qu'au travers du SDK `orbit.sdk` (ARCH-002), sans communication directe entre plugins (ARCH-003) et avec la distinction découverte ≠ autorisation (ARCH-004). La thèse centrale du projet est ARCH-005 : un plugin complet s'écrit **sans aucune modification du Core** — le plugin de référence (12-01) l'a démontré et la suite globale (12-02) l'a consolidée. La documentation d'architecture sous `documentation/` est la source de vérité interne et reste intouchable ; la documentation développeur est un produit dérivé, orienté usage, destiné aux auteurs de plugins.

## 2. Objectif

Écrire la documentation développeur d'Orbit sous `docs-dev/` (à la racine du dépôt, hors `documentation/`), couvrant la création d'un plugin de zéro à la mise à jour, puis la valider par une épreuve finale : une personne (ou un agent) écrit un plugin entièrement nouveau en ne suivant que cette documentation — les frictions rencontrées sont listées et la documentation corrigée. C'est le dernier jalon : Orbit est extensible sans modification du Core.

## 3. Prérequis à vérifier

- 12-02 VALIDATED : la suite de tests globale est verte par une commande unique.
- 12-01 VALIDATED : le plugin de référence est présent sous `plugins/` et sert de source d'exemples réels.
- Toutes les phases 01 à 11 sont VALIDATED : les comportements documentés correspondent à une implémentation existante, pas à une intention.

## 4. Documents à consulter

- `documentation/architecture/04-plugin-architecture.md` — structure, point d'entrée, ressources, profils (§5, §8).
- `documentation/architecture/05-plugin-manifest.md` — manifeste complet (§2), référence des champs (§3), validation (§6).
- `documentation/architecture/07-plugin-sdk.md` — PluginContext (§2), contrats de services (§3), cycle de vie côté plugin (§4), règles d'usage (§6), erreurs canoniques (§7).
- `documentation/architecture/11-capability-system.md` — capacités, découverte, demande d'accès, invocation (§2–6), scénario de bout en bout (§8).
- `documentation/architecture/12-permissions-and-authorization.md` — modèle des grants, politique par défaut (§3), cycle de vie des grants (§6).
- `documentation/architecture/14-tool-system.md` — enregistrement et invocation d'outils, outils `dangerous`.
- `documentation/architecture/18-versioning-and-compatibility.md` — SemVer, compatibilité, majors de capacités.
- `documentation/design-system/plugins/integration.md`, `plugins/component-api.md`, `plugins/isolation.md` — contrat `orbit.ui` (PLUGIN-API-001..006), navigation (PLUGIN-NAV-001/002), isolation (PLUGIN-ISO-001..008).
- `documentation/design-system/validation/checklist.md` — règles V-32 à V-37 applicables aux plugins.
- `plugins/<plugin de référence>/` (12-01) — exemples réels à réutiliser dans la documentation.

## 5. Tâches à réaliser

1. **Créer l'arborescence `docs-dev/`** à la racine du dépôt (jamais sous `documentation/`) : `docs-dev/README.md` (sommaire) + guides listés ci-dessous. La documentation est en anglais ou en français de façon homogène (reprendre la langue des interfaces : I18N-001 impose l'anglais pour les chaînes ; trancher et l'annoncer en tête), avec exemples de code exécutables copiés ou adaptés du plugin de référence.
2. **Guide de démarrage** (« écrire un plugin en 15 minutes ») : prérequis, squelette minimal (manifeste 05 §5.1 + fabrique), installation par copie du dossier, activation, première vue UI, erreurs fréquentes de débutant (`InstalledInvalid`, écarts MANIFEST-001, `PermissionDenied` mal interprété).
3. **Référence du manifeste** : chaque champ de 05 §3, obligatoire/facultatif, règles associées (MANIFEST-001..005), exemples par profil de plugin (04 §8), cinq contrôles de validation.
4. **Référence du SDK** : PluginContext et chaque service (`logger`, `config`, `storage`, `secrets`, `resources`, `events`, `api`, `tools`, `mcp`, `capabilities`, `permissions`, `ui`, `lifecycle`) — signature, sémantique, erreurs canoniques (07 §7), règles d'usage (07 §6), API sync/async (SDK-003), invalidation après Destroy (SDK-002).
5. **Guide du cycle de vie et de la vue UI** : états et transitions vus par le plugin (06), répartition Initialize/Start/Stop, tâches tracées (`ctx.lifecycle`), health checks ; côté UI : le contrat `orbit.ui` (tokens, components, icons, notify, dialogs, navigation, status, theme — PLUGIN-API-001..006), règles d'isolation (PLUGIN-ISO-001..008), navigation déclarée au manifeste (PLUGIN-NAV-001/002), et le récapitulatif opérationnel des règles V-32..V-37 de la checklist.
6. **Guide des permissions et demandes d'accès** : découverte ≠ autorisation (CAP-001), `request_access` non bloquant (CAP-003), mode dégradé en attendant l'accord, traitement de `PermissionDenied` comme un état normal, révocation immédiate (CAP-005), règles `permissions.recommended` (DEC-V11 : suggestion, jamais un droit).
7. **Guide des outils et MCP** : exposer un outil (schémas obligatoires, TOOL-001), outils `dangerous` (TOOL-002), consommer un outil natif, exposer une interface MCP, consommer un serveur MCP externe (`connect_external`, session arrêtée au Stop).
8. **Politique de versionnage et compatibilité** : SemVer du Core/SDK/plugins/contrats (18 §1), `orbit.min/max` et `apiVersion` (MANIFEST-003), majors de capacités et nouvelle autorisation (COMPAT-003), dépréciation SDK (SDK-005).
9. **Recette de mise à jour d'un plugin** : remplacement de dossier (08 §7), migrations de données à la charge du plugin (UPDATE-003), coexistence de majors pendant la transition, ce que voit le consommateur pendant la mise à jour (`CapabilityUnavailable`, UPDATE-001).
10. **Validation finale par usage réel** : faire écrire un plugin entièrement nouveau (sujet différent du plugin de référence) par une personne ou un agent disposant de la SEULE documentation `docs-dev/`, sans lire `documentation/` ni les prompts ; consigner toutes les frictions (information manquante, ambiguïté, exemple faux, étape non couverte) dans `docs-dev/validation-report.md` ; corriger la documentation en conséquence et relancer l'épreuve si les corrections sont substantielles.

## 6. Contraintes techniques

- **`documentation/` reste intouchable** : `docs-dev/` est un produit dérivé ; toute incohérence découverte entre l'implémentation et la documentation de référence est signalée (compte rendu + proposition), jamais corrigée sur place ni contournée dans `docs-dev/`.
- En cas de modification imprévue d'un composant d'une phase précédente (ex. un comportement documenté diffère de l'implémentation) : expliquer pourquoi, identifier les conséquences, proposer la correction, et demander validation si une décision VALIDATED est remise en cause.
- Chaque exemple de code de `docs-dev/` DOIT être extrait d'un plugin qui s'exécute réellement (plugin de référence ou plugin de l'épreuve finale) : aucun pseudo-code non testé.
- Les identifiants de règles (ARCH-*, SDK-*, CAP-*, PERM-*, MANIFEST-*, PLUGIN-*, V-32..V-37) sont cités tels quels pour permettre la remontée vers les sources de vérité.
- Pas de commit ni de push git automatiques.

## 7. Fichiers et composants concernés

- Créés : `docs-dev/README.md`, `docs-dev/getting-started.md`, `docs-dev/manifest-reference.md`, `docs-dev/sdk-reference.md`, `docs-dev/ui-and-lifecycle.md`, `docs-dev/permissions.md`, `docs-dev/tools-and-mcp.md`, `docs-dev/versioning.md`, `docs-dev/updating-a-plugin.md`, `docs-dev/validation-report.md` (noms indicatifs, structure cohérente exigée).
- Créé : le plugin de l'épreuve finale, sous `plugins/` (dossier standard, jamais dans `docs-dev/`).
- Modifiés : uniquement les fichiers de `docs-dev/` lors des corrections post-épreuve.

## 8. Tests attendus

- Sans objet au sens tests unitaires ; vérifications objectives à la place :
  - chaque extrait de code de `docs-dev/` existe tel quel (ou presque) dans un plugin exécutable ;
  - le guide de démarrage est rejouable pas à pas et aboutit à un plugin actif avec une vue visible ;
  - l'épreuve finale aboutit à un plugin installé, activé, exposant au moins une capacité, sans consultation de `documentation/` ;
  - chaque friction de `docs-dev/validation-report.md` est soit corrigée dans la doc, soit explicitement reportée avec justification.

## 9. Critères d'acceptation

1. `docs-dev/` existe à la racine, couvre les neuf guides listés, sans section vide ni placeholder.
2. Aucun fichier sous `documentation/` n'a été modifié.
3. Le guide de démarrage permet de créer et activer un plugin minimal en suivant uniquement ses instructions.
4. La référence du manifeste et du SDK couvre l'intégralité des champs (05 §3) et des services du PluginContext (07 §2).
5. Les règles applicables aux plugins du design system sont récapitulées de façon opérationnelle (V-32..V-37, PLUGIN-ISO-*, PLUGIN-NAV-*).
6. L'épreuve finale a produit un plugin nouveau fonctionnel, et les frictions rencontrées sont listées puis traitées.
7. Chaque exemple de code est issu d'un plugin exécutable.
8. Le compte rendu liste les frictions, les corrections appliquées et les points reportés.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé ; arborescence de `docs-dev/` ; méthode et résultat de l'épreuve finale (qui a écrit le plugin, en combien de temps, frictions) ; corrections appliquées à la documentation ; incohérences implémentation ↔ documentation de référence signalées ; risques restants.

- **VALIDATED** : documentation complète, épreuve finale réussie avec frictions traitées, aucune documentation de référence modifiée.
- **PARTIAL** : documentation complète mais une friction non résolue, reportée explicitement avec justification.
- **BLOCKED** : l'épreuve finale échoue sur un manque structurel (surface SDK manquante, comportement non implémenté) nécessitant une évolution non validée.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement — y compris face à une incohérence avérée).
- `prompts/README.md` et les autres fichiers de `prompts/` (hors lecture).
- Le Core, le SDK, l'UI Host, la suite de tests et les plugins existants.
- Les décisions VALIDATED : ARCH-001..005, DEC-V11, SDK-001..005, PLUGIN-API-001..006, PLUGIN-ISO-001..008.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le piège classique est de recopier la documentation d'architecture : `docs-dev/` est écrit du point de vue de l'auteur de plugin (que faire, quand, quelles erreurs attendre), pas du concepteur du Core ; les règles d'architecture n'y apparaissent que comme contraintes d'usage.
- La demande d'accès non bloquante (CAP-003) et le traitement de `PermissionDenied` comme un état normal sont les deux points que les nouveaux auteurs manquent systématiquement : les traiter en premier dans le guide des permissions, avec un exemple du mode dégradé.
- L'épreuve finale n'est représentative que si le plugin-testeur part réellement de zéro : ne pas lui fournir le plugin de référence comme base de copie à l'avance ; l'exemple du guide de démarrage seul doit suffire au squelette.
- Attention à la dérive de langue (I18N-001) et au style des exemples (contenu de plugin = texte pur côté UI, CUI-1705) : les exemples de `docs-dev/` sont vus comme modèles par tous les futurs plugins.
- Ne pas documenter des comportements non implémentés (ex. options OQ restées ouvertes) : en cas de doute, vérifier dans le code et la suite de tests, et signaler l'écart.
