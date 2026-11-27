# PROMPT 10-02 — UI de monitoring : page /monitoring

| | |
|---|---|
| **Identifiant** | 10-02 |
| **Phase** | 10 — Monitoring et supervision avancée |
| **Ordre** | 46 / 51 |
| **Prérequis** | 10-01 VALIDATED · 04-04 VALIDATED · 00-03 VALIDATED |
| **Statut** | À faire |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) ; la phase 10-01 a validé le `HealthMonitor` : politiques de santé, détection par mode, machine d'incidents (alert / restart / auto-disable), historique persistant, événements `plugin.<id>.health.changed` et endpoints `/api/core/health` et `/api/core/plugins/<id>/health`. L'UI native du Core est construite sur le design system (framework frontend décidé en 00-02) et reçoit le temps réel par le WebSocket d'administration (04-04, UI-OQ-05). La page `/monitoring` répond à une seule question : « est-ce que tout va bien, et si non, où et depuis quand ? ». La supervision in-process est best-effort : l'UI documente la limite au lieu de la cacher (ARCH-007, MON-005).

## 2. Objectif

Implémenter la page `/monitoring` du Core UI : metric cards (valeurs non mesurables = « — » + tooltip), table d'incidents avec actions et rattrapage d'auto-disable, side panel de santé par plugin, indicateur d'état du système dans le header, temps réel via WebSocket avec stale explicite et liens croisés vers les pages plugins et logs — le tout validé contre la checklist `V-01..V-37`.

## 3. Prérequis à vérifier

- 10-01 VALIDATED : API de santé complète (état global, santé et historique par plugin, politiques effectives, incidents) et événements `plugin.<id>.health.changed` publiés.
- 04-04 VALIDATED : WebSocket `/api/core/events` (filtrage Core) — le temps réel de la page en dépend (CUI-1103).
- 04-06 VALIDATED (pages Plugins : liens croisés CUI-106) ; socle UI 04-01/04-02/04-03 VALIDATED ; si 09-01 est validé, l'auto-disable peut s'appuyer sur le NotificationCenter, sinon événement seul (le signaler).
- 00-03 VALIDATED.

## 4. Documents à consulter

- `documentation/ui/11-monitoring.md` — **intégralement** (wireframe, metric cards, table d'incidents, side panel, temps réel, états, registre CUI-1101 à 1105).
- `documentation/design-system/components/monitoring.md` — Status Indicator et mappings `color.state.*`, Connection Status (CONN-001..003), Event Stream (STREAM-*), Live Activity Indicator (LIVE-*).
- `documentation/design-system/components/data-display.md` et `tables.md` — metric cards (METRIC-*), badges, tables (TABLE-*), virtualisation.
- `documentation/design-system/components/feedback.md` — Error State, bandeau stale (ALERT-001), Confirmation Dialog.
- `documentation/ui/02-global-layout.md` — header et indicateur d'état du système (CUI-202, CUI-207).
- `documentation/architecture/16-monitoring-and-errors.md` — §7 (exposition de la santé, mapping des 9 états), §8 (historique), §2 (limites in-process à afficher).
- `documentation/design-system/validation/checklist.md` — V-01 à V-37.

## 5. Tâches à réaliser

1. **Structure de la page** : route `/monitoring`, entrée de sidebar (04-03) ; header de vue : recherche, filtres gravité et période, indicateur d'état global du système, bouton rafraîchir ; deux zones : contenu principal (incidents & santé) + side panel plugins (480 px en wide).
2. **Metric cards** (≤ 6, DASH-002/003) : santé globale, plugins en erreur, incidents 24 h, redémarrages auto 24 h, latence API p95, erreurs MCP ; valeur non mesurable (ex. CPU/mémoire in-process) → « **—** » + tooltip « Not measurable in in-process mode » (METRIC-004, MON-005 : la limite est documentée, pas cachée) ; chaque carte est affichage pur + lien (CUI-104).
3. **Table d'incidents** : tri par récence ; colonnes primary — horodatage relatif (TIME-002), source (plugin/core, lien), type d'incident (badge) ; secondary — cause résumée (ERR-002), action prise (alert / restart / auto-disable), résultat, `invocation_id` ; filtres gravité / plugin / période (DATA-003) ; virtualisation si > 200 lignes (V-22).
4. **Actions par ligne (CUI-1101)** : « View plugin », « View logs », dépliage du détail d'incident — cause structurée, **jamais de stack brute** (ERR-003) ; **CUI-1102** : un auto-disable est rendu comme un incident de type `auto-disabled` avec actions de rattrapage : « Re-activate » et « Adjust health policy » (lien Paramètres > Monitoring ou détail du plugin) ; « Re-activate » suit CONFIRM-001 et passe par l'API d'administration (10-01).
5. **Side panel « Plugins »** : par plugin — Status Indicator + libellé (mapping strict des neuf états sur `color.state.*`, 16 §7 ; `Degraded` rendu conformément à la décision du journal pour CUI-501, sans état UI local — COLOR-STATE-003), compteur d'échecs consécutifs, politique de santé effective (heartbeat, tolérance, on_failure), dernière transition ; clic → détail du plugin (onglet overview, CUI-106) ; plugin non répondant : tooltip précis (EMPTY-007).
6. **Indicateur d'état du système dans le header** (CUI-202) : agrégation de l'état de santé global (API `/api/core/health` + événements), visible depuis toutes les pages, cliquable vers `/monitoring` ; mise à jour temps réel (CUI-207).
7. **Temps réel (CUI-1103, CUI-207)** : nouveaux incidents via le WebSocket — nouvelle ligne animée seule (FEED-002, ANIM-011), compteur de fraîcheur (DASH-006) ; changement de santé d'un plugin → mise à jour de la ligne/du statut correspondant **sans re-render global** (DASH-008) ; **CUI-1104** : perte du flux → Connection Status (CONN-001) + données figées marquées stale (bandeau Alert info avec horodatage de fraîcheur, CONN-002), jamais vidées.
8. **Liens croisés (CUI-106)** : vers les pages plugins (détail, actions), vers les logs (vue logs 04/12) ; depuis le détail de plugin, lien retour vers `/monitoring` si l'onglet existe côté 04-06 (sinon le signaler, ne pas modifier les pages plugins).
9. **États de la page (11 §5)** : loading (skeletons cartes + table) ; empty positif (« No incidents in the selected period » — pas un écran mort, les metric cards restent actives) ; partial (tooltip par plugin non répondant, EMPTY-007) ; error (bandeau offline ERR-004 + Retry par zone).
10. **Responsive (11 §7)** : compact — cartes sur 2–3 rangées, side panel en overlay, table à colonnes primary, filtres réduits (DASH-001) ; validation V-21 à 1024 px.
11. **Validation checklist** : passer `V-01..V-37`, corriger, joindre le résultat au compte rendu.

## 6. Contraintes techniques

- CUI-1101 à CUI-1105 ; CUI-202, CUI-207, CUI-106, CUI-104 ; MON-005 (best-effort affiché) ; CONN-001..003 ; STATUS-001/COLOR-STATE-001/003 (états canoniques uniquement) ; METRIC-004 ; DASH-001/002/003/006/008 ; DATA-002/003 ; ERR-002/003/004 ; FEED-002 ; ANIM-011 ; LAYOUT-BP-001/002 ; V-01..V-37.
- **Interdiction de modifier `documentation/`** : toute correction ou évolution (ex. promotion d'un composant) est proposée dans le compte rendu, jamais appliquée.
- Modification imprévue d'un composant d'une phase précédente (header, dashboard, pages plugins, API d'administration) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Aucun commit ni push git automatiques ; vérifier l'état du dépôt avant de commencer.
- L'UI n'invente aucune donnée de santé : tout vient des endpoints et événements de 10-01 ; les métriques non fournies par le Core restent « — » (pas d'estimation locale).

## 7. Fichiers et composants concernés

- Nouveau : page `/monitoring` (metric cards, table d'incidents + dépliage, side panel plugins), indicateur d'état du système dans le header.
- Modifié : navigation de la sidebar (entrée Monitoring), client WebSocket (souscription aux événements de santé), client de l'API de santé.
- Tests : unitaires des composants, E2E de la page, tests de temps réel et d'états.

## 8. Tests attendus

- **E2E — incident temps réel** : injecter un plugin en timeout (fixture 10-01) → nouvel incident apparaît dans la table animé seul, metric cards mises à jour, side panel passe en `failed`/`degraded` sans re-render global ; auto-disable → incident `auto-disabled` avec actions « Re-activate » / « Adjust health policy » visibles.
- **Rattrapage** : « Re-activate » (avec confirmation) → l'état du plugin repasse en chargeable, l'incident conserve son historique (réversibilité, MON-003).
- **Cas d'échec à couvrir explicitement** :
  - perte du WebSocket → Connection Status + bandeau stale avec horodatage, données figées jamais vidées (CUI-1104) ;
  - métrique non mesurable in-process → « — » + tooltip (pas de 0, pas d'espace vide) ;
  - plugin non répondant dans le side panel → tooltip EMPTY-007, pas de ligne vide ;
  - incident sans cause structurée (plugin qui lève une exception illisible) → cause structurée ERR-002/003, jamais de stack brute ;
  - erreur d'API → bandeau offline + Retry par zone, le reste de la page reste utilisable (ERR-004) ;
  - période sans incident → empty state positif, metric cards actives.
- **Accessibilité** : navigation clavier de la table et du dépliage (V-27), `aria-live` sur les nouveaux incidents (V-29), contrastes (V-26), alternative texte aux indicateurs animés (V-29, A11Y-011).

## 9. Critères d'acceptation

1. `/monitoring` présente les metric cards, la table d'incidents et le side panel plugins conformes au wireframe de 11 §2.
2. Toute valeur non mesurable s'affiche « — » avec tooltip explicite (METRIC-004, MON-005).
3. Chaque ligne d'incident expose les actions CUI-1101 et un auto-disable expose le rattrapage CUI-1102 (re-activation fonctionnelle testée).
4. L'indicateur d'état du système est présent dans le header, temps réel et cliquable vers `/monitoring` (CUI-202).
5. Les nouveaux incidents arrivent par le WebSocket et seuls les nouveaux éléments s'animent (CUI-1103) ; la perte du flux laisse les données stale, jamais vidées (CUI-1104).
6. Les liens croisés vers plugins et logs fonctionnent dans les deux sens de ce qui existe (CUI-106).
7. La checklist V-01..V-37 est passée, aucun MUST échoué, résultat joint.
8. Aucune documentation modifiée ; aucun commit automatique.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés, composants concernés, tests exécutés et résultats, critères validés avec preuves (captures : page complète, incident en cours, état stale, état « — »), résultats de checklist, risques, décisions nécessitant une intervention humaine (ex. choix des 6 metric cards définitives, gestion de l'état `Degraded` côté UI selon le journal).

- **VALIDATED** : critères 1–8 remplis, revue visuelle conforme à `documentation/ui/11-monitoring.md`.
- **PARTIAL** : une carte métrique sans source disponible différée, ou liens croisés unidirectionnels, identifiés et acceptés.
- **BLOCKED** : 10-01 ou WebSocket d'administration (04-04) indisponible.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/` (intégralement).
- Les autres fichiers de `prompts/` ; le comportement du HealthMonitor (10-01) — l'UI consomme son API et ses événements.
- Les pages plugins, dashboard et logs des phases 04 hors liens croisés ; les autres pages des phases 05–09.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le « — » des métriques non mesurables est une exigence (MON-005) : afficher 0 ou masquer la carte serait les deux défauts opposés à éviter.
- L'auto-disable doit être présenté comme réversible (CUI-1102, MON-003) : un incident `auto-disabled` sans action de rattrapage est un défaut.
- Ne pas animer toute la table à chaque incident (ANIM-011, FEED-002) : cible unique animée, le reste figé.
- Le mapping `Degraded` → UI n'a pas d'état canonique (incohérence documentée, UI 19 §4) : suivre la décision du journal (CUI-501 : `running` + alerte warning) et ne jamais créer une couleur/état local (COLOR-STATE-003).
- Les données d'audit incluses dans le détail d'incident dépendent des permissions de consultation (CUI-1105, PROPOSED) : les afficher selon les droits, sans les réimplémenter côté client.
