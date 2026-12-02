# PROMPT 03-02 — UiBridge Core et enregistrement des vues (`ctx.ui.register_view`)

| | |
|---|---|
| **Identifiant** | 03-02 |
| **Phase** | 03 — Plugin SDK |
| **Ordre** | 17 / 51 |
| **Prérequis** | 03-01 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) dont les plugins ne touchent le Core que par le SDK (ARCH-002) et ne communiquent jamais directement entre eux (ARCH-003). Un plugin peut exposer des vues d'interface : le Core les connaît uniquement sous forme de **données de navigation** (id, label, icon, route, section, permission — CUI-1502) et ne rend jamais le contenu (CUI-002). Le composant Core **UiBridge** (`IUiBridge`, arch. 03 §1) est le réceptacle du contrat `orbit.ui` : il valide et tient le registre des vues, applique PLUGIN-NAV-001 et V-36, et publie les changements de navigation. Le rendu concret des pages de plugins est livré en 04-07 ; ce prompt livre le mécanisme Core/SDK d'enregistrement et de retrait.

## 2. Objectif

Implémenter le composant Core UiBridge et la surface SDK `ctx.ui.register_view` : registre des vues par plugin, validations d'enregistrement (Initialize, namespace, manifeste, icône), confirmation du `view_id` au plugin, retrait automatique au Stop/désactivation, et publication des changements de navigation pour l'UI Host.

## 3. Prérequis à vérifier

- **03-01 VALIDATED** : paquet `orbit.sdk` avec PluginContext, proxys, erreurs canoniques (`PluginUnloadedError`), invalidation au Destroy.
- LifecycleManager de 02-04 opérationnel avec le mécanisme d'annulation/arrêt des inscriptions à l'étape Stop (LC-006 : les capacités sont retirées des registres **avant** l'appel à `on_stop`).
- PluginRegistry de 02-02 : états des plugins et données de manifeste accessibles (pour la cohérence manifeste ↔ inscriptions).
- EventBus de 01-03 disponible pour la publication des changements.

Sinon : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/architecture/07-plugin-sdk.md` §3.10 (contrat `ctx.ui`, règles PLUGIN-API-001..006, PLUGIN-NAV-001/002, PLUGIN-ISO-001..008).
2. `documentation/design-system/plugins/component-api.md` — intégralement (capacité `navigation` : `register`, `navigate`, `onNavigate` ; PLUGIN-API-003 versionnement).
3. `documentation/design-system/plugins/integration.md` §3 (cycle de vie d'une interface de plugin, PLUGIN-NAV-001/002) et §2 (PLUGIN-ARCH-002 : accès via l'API de design uniquement).
4. `documentation/design-system/plugins/isolation.md` (PLUGIN-ISO-001..006, utile au contrat côté Core).
5. `documentation/ui/15-plugin-ui-integration.md` — **intégralement** (§1 vue d'ensemble, §2 contrat d'enregistrement et champs de vue, §3 organisation dans la navigation, §4 validation à l'installation).
6. `documentation/ui/03-navigation.md` §4 (CUI-312/313 : routes natives et namespace plugins).
7. `documentation/design-system/foundations/icons.md` (ICON-001, ICON-008) et `documentation/design-system/validation/checklist.md` (V-36, V-37).
8. `documentation/architecture/06-plugin-lifecycle.md` §3.3 (séquence Activate, rapprochement manifeste/inscriptions) et §3.4 (séquence Stop, LC-006).

## 5. Tâches à réaliser

1. **Composant Core `UiBridge` (`IUiBridge`)** : une responsabilité (CORE-001) — appliquer le contrat `orbit.ui` pour la navigation déclarée ; il ne rend pas les vues (rôle de l'UI Host, framework tranché : Vue 3 + TS + Vite, `DEC-T01`). Il tient le **registre des vues** : `view_id` (préfixé `<plugin-id>.<view-id>`), `label`, `icon`, `route`, `section`, `permission`, `title`, `description`, `shortcuts` — uniquement les données de navigation (CUI-1502), jamais de contenu.
2. **Surface SDK `ctx.ui.register_view(...)`** : disponible sur le PluginContext de 03-01 ; l'appel porte l'identité vérifiée (SDK-001) et traverse le proxy standard (03 §4 : identification → autorisation minimale → encadrement → audit). Valide :
   - **uniquement pendant l'Initialize** (CUI-1501) : toute inscription tardive est rejetée avec une erreur SDK explicite (cas d'échec obligatoire) ;
   - **route sous `/plugins/<plugin-id>/`** (CUI-313) : toute vue sur une racine native (`/dashboard`, `/plugins` racine, `/tools`, …) est rejetée ;
   - **cohérence manifeste ↔ inscriptions** (MANIFEST-001, CUI-1503) : une vue non déclarée dans `ui.navigation` du manifeste est rejetée ; réciproquement, en fin d'Initialize, une vue déclarée mais non enregistrée est un écart bloquant traité selon 15 §4 (plugin refusé, cause lisible) ;
   - **icône déclarée** (V-37, ICON-008) : l'icône doit être déclarée au manifeste et sans collision de sens ; en collision ou non déclarée : warning + fallback `puzzle` (SHOULD, 15 §4) ;
   - `shortcuts` proposés validés contre la liste canonique KEYB-001 : un plugin ne réattribue jamais un raccourci (V-36).
3. **Confirmation du `view_id`** : l'appel retourne au plugin l'identifiant confirmé du registre (utilisé ensuite pour notifications et navigation — 15 §1).
4. **Retrait automatique** (LC-006) : au Stop et à la désactivation du plugin, les vues sont retirées du registre **avant** l'appel à `on_stop`, via le mécanisme d'annulation de 02-04 (rétrogradation des inscriptions en cas de transition échouée, 06 §6). Après Destroy, `ctx.ui` lève `PluginUnloadedError` (SDK-002).
5. **Publication des changements de navigation** : chaque ajout/retrait de vue émet un événement sur l'EventBus (type hiérarchique, ex. `ui.navigation.changed` avec `plugin_id` et opération) — l'UI Host le consommera en 04-07 pour la sidebar, la recherche et le retrait en direct (CUI-504, CUI-308).
6. **Version de `orbit.ui`** (PLUGIN-API-003) : le Core expose la version de son contrat `orbit.ui` ; le SDK joint cette version aux inscriptions ; un plugin déclarant une compatibilité majeure incompatible est refusé au chargement avec une cause lisible — pas de rendu dégradé (15 §4).
7. **Périmètre du champ `permission`** : le champ est transporté dans le registre (CUI-1502) ; son évaluation n'existe pas encore (phase 05, UI-EVOL-03) — stocker la valeur sans l'interpréter, et le noter dans le compte rendu.
8. **Section `default`** : les vues sans section explicite sont enregistrées avec `section: default` (regroupées sous l'en-tête PLUGINS, 15 §3) ; le seuil « sous-section dédiée ≥ 3 vues » (PLUGIN-NAV-002) est appliqué côté UI Host en 04-07, pas ici.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est proposée à la validation humaine.
- Toute modification imprévue d'un composant d'une phase précédente (01-03, 02-02, 02-04) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques.
- Règles : CUI-1501..1503, CUI-313, CUI-318 (stockage sans évaluation), MANIFEST-001, LC-006, SDK-001/002, PLUGIN-API-001/002/003, PLUGIN-NAV-001/002, V-36/V-37, ICON-001/008, CORE-001/005/006, ARCH-004 (aucun cache d'autorisation).
- Le Core ne consomme jamais le contenu des vues (CUI-002/CUI-1502) : aucun champ libre de rendu dans le registre.
- Un plugin ne peut pas s'inscrire sous l'identité d'un autre (SDK-001) ni réattribuer un raccourci canonique (KEYB-001).

## 7. Fichiers et composants concernés

- Créés : composant Core `UiBridge` (`IUiBridge` + implémentation + registre) ; sous-contexte `ctx.ui` côté SDK (au minimum `register_view`, stubs documentés pour `navigate`/`onNavigate` si le contrat l'exige — sans implémentation de rendu).
- Modifiés : LifecycleManager (02-04) pour le retrait des vues à l'étape Stop (LC-006) ; PluginLoader (02-03) pour le contrôle de version `orbit.ui` au chargement (PLUGIN-API-003).
- Créés : tests unitaires et d'intégration.

## 8. Tests attendus

- **Unitaires UiBridge** : enregistrement valide → `view_id` préfixé et confirmé ; rejet hors namespace `/plugins/<id>/` (route sur racine native — cas d'échec) ; rejet hors Initialize (inscription en Start — cas d'échec) ; rejet de vue non déclarée au manifeste (MANIFEST-001 — cas d'échec) ; écart inverse (vue déclarée non enregistrée) → plugin refusé avec cause lisible ; icône non déclarée → warning + fallback `puzzle` ; raccourci canonique réattribué → rejet.
- **Cycle de vie** : plugin activé → vue présente au registre + événement de navigation émis ; Stop → vue retirée **avant** `on_stop` (LC-006, ordre vérifié par instrumentation) ; transition échouée pendant Initialize → inscriptions rétrogradées (aucun état à moitié exposé, 06 §6) ; après Destroy → `PluginUnloadedError`.
- **Compatibilité** : `orbit.ui.version` incompatible → refus au chargement avec cause lisible.
- **Intégration** : deux plugins s'enregistrent ; aucune collision de route (préfixe plugin-id) ; identité croisée (plugin B s'inscrit sous l'id de A) rejetée.
- **Événements** : chaque mutation du registre publie exactement un événement consommable par l'UI (payload vérifié).

## 9. Critères d'acceptation

1. `IUiBridge` est un composant Core à responsabilité unique, non impliqué dans le rendu.
2. `ctx.ui.register_view` n'accepte que des vues conformes (Initialize, namespace, manifeste, icône, raccourcis) et retourne le `view_id` confirmé.
3. Le retrait au Stop/désactivation s'effectue avant `on_stop` et est vérifié par test instrumenté.
4. Les changements de navigation sont publiés sur l'EventBus avec un contrat de payload documenté (consommé en 04-07).
5. La version du contrat `orbit.ui` est vérifiée à l'enregistrement/chargement (PLUGIN-API-003).
6. Toutes les validations sont rejetées avec des erreurs SDK explicites et journalisées, jamais silencieusement ignorées.
7. Aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés (y compris retouches de 02-03/02-04 et leur justification), tests et résultats, critères validés avec preuve, risques, décisions à arbitrer (ex. éventuelle dérogation sur le fallback d'icône).

- **VALIDATED** : UiBridge et `ctx.ui` conformes, tests verts, retraits vérifiés.
- **PARTIAL** : validations incomplètes listées.
- **BLOCKED** : 03-01 non validé ou décision manquante.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement) ; les autres fichiers de `prompts/` ; les décisions VALIDATED.
- Le rendu des vues et tout mécanisme de chargement/exécution de code de vue (décision de rendu réservée à 04-07 via `prompts/reports/decisions-journal.md`).
- Les surfaces SDK hors `ctx.ui` ; le comportement validé de la phase 02 hors branchements listés en §5.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- CUI-1501 interdit l'inscription tardive : s'assurer que le LifecycleManager fournit la borne exacte (fin d'Initialize) et que l'échec hors borne est un rejet explicite, pas un warning.
- Le champ `permission` (UI-EVOL-03, VALIDATED) doit être ni ignoré ni appliqué à cette phase : le transporter tel quel et le signaler dans le compte rendu (son évaluation arrive en phase 05).
- La collision de sens d'icônes (ICON-008) est subjective : implémenter au minimum le refus des icônes non déclarées au manifeste et la détection des doublons exacts ; signaler les limites dans le compte rendu.
- Ne pas pré-implémenter le seuil PLUGIN-NAV-002 côté Core : la répartition direct/sous-section est une décision d'affichage de l'UI Host (04-07) ; le registre stocke la section déclarée.
- L'événement de navigation publié ici est un contrat consommé par 04-03 (index de recherche) et 04-07 : figer son schéma dès maintenant pour éviter une rupture en phase 04.
