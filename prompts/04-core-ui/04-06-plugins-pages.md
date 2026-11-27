# PROMPT 04-06 — Pages de gestion des plugins (liste et détail)

| | |
|---|---|
| **Identifiant** | 04-06 |
| **Phase** | 04 — Core UI |
| **Ordre** | 26 / 51 |
| **Prérequis** | 04-05 VALIDATED |
| **Statut** | À faire |

## 1. Rappel du contexte projet

Orbit est un Core Python générique (ARCH-001) : la page Plugins est la page centrale du Core UI — c'est là que l'utilisateur comprend le modèle d'états (arch. 06 : Installed, Disabled, Active, Failed…), contrôle le cycle de vie via le PluginManager (API de 04-04, actions asynchrones) et voit ce que chaque plugin expose. Les sources de vérité sont le PluginRegistry (états), l'InstallationWatcher (présence) et le HealthMonitor (santé, limité avant la phase 10). Les transitions sont visibles et jamais cachées (CUI-502) ; les actions indisponibles sont désactivées avec tooltip, jamais masquées (CUI-503) — c'est ce qui rend le modèle d'états lisible.

## 2. Objectif

Implémenter les pages `/plugins` (liste : table, mapping des états CUI-501, filtres, recherche, actions avec confirmations conformes, dialogue d'installation) et `/plugins/{id}` (détail : overview CUI-507, onglets adaptatifs CUI-508, zone données CUI-509, états Invalid/Failed CUI-510/511, onglet logs minimal), consommant l'API de 04-04, avec empty states (CUI-001).

## 3. Prérequis à vérifier

- **04-05 VALIDATED** : dashboard opérationnel (les metric cards « Plugins » naviguent vers `/plugins`).
- API de 04-04 : liste/détail/diagnostics/actions asynchrones + WebSocket disponibles ; mappings d'états transmis.
- Composants requis (04-02) : Table, Status Indicator, Confirmation Dialog, Toast, Alert, Code Block, Empty/Error State, Tabs, Menu, Search Input.
- Fixture hello-world (03-03) disponible pour les scénarios réels.

Sinon : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/ui/05-plugins.md` — **intégralement** (mapping des états §1, wireframes liste §2 / détail §3, dialogue d'installation §2.3, drag-and-drop §2.4, états §4, permissions §5, responsive §6).
2. `documentation/architecture/06-plugin-lifecycle.md` §1 (états), §3.4/§5 (stop/disable/uninstall/purge), §6 (cas d'échec et causes).
3. `documentation/architecture/08-plugin-installation.md` §2 (détection), §5 (dépendances — rapport de conflit RT-005), §6 (désinstallation), §8 (scénarios d'erreur).
4. `documentation/design-system/components/tables.md` (TABLE-001..008), `feedback.md` (TOAST-*, ALERT-*, CONFIRM-*, STATE-*), `data-display.md` (STATUS-*, CODE-*), `forms.md` (filtres, COMP-SEARCH-001).
5. `documentation/design-system/patterns/asynchronous-operations.md` (ASYNC-001..008 : transitions visibles, opérations longues) et `patterns/empty-states.md` (EMPTY-*).
6. Contrat d'API de 04-04 (endpoints, actions asynchrones, WebSocket) tel que documenté par ce prompt.

## 5. Tâches à réaliser

1. **Liste des plugins** (`/plugins`) :
   - Table 36 px (TABLE-001..008) : colonnes **primary** (nom + id mono en sous-ligne, état avec Status Indicator + libellé, version), **secondary** (fournisseur, santé, description tronquée, mode d'exécution en badge) ; virtualisation > 200 lignes (TABLE-008) ;
   - **mapping des états** CUI-501 (architecture → 9 états canoniques, COLOR-STATE-001/003 ; `Degraded` = `running` + alerte warning inline ; état inconnu = `unknown`, AGENT-002) ;
   - **transitions visibles** (CUI-502, ASYNC-005) : badge d'état + progression persistante ; actions concurrentes désactivées avec tooltip « Transition in progress » (LC-001) ;
   - **actions indisponibles désactivées + tooltip** (CUI-503), jamais masquées ;
   - filtres (état, mode d'exécution, fournisseur), recherche nom/id/description (COMP-SEARCH-001, debounce 300 ms), tri par nom par défaut, filtres persistés (LAYOUT-014) ;
   - vide (CUI-001) : Empty State « No plugins installed » + bouton « Install plugin » + lien doc.
2. **Actions de ligne** (UI 05 §2.2) :
   - Activer / Désactiver / Arrêter / Reprendre : sans confirmation (réversibles), feedback toast + badge, navigation libre pendant l'opération (ASYNC-002) ;
   - **Désinstaller** : confirmation simple nommant le plugin et rappelant « Data is kept » (LC-008, CONFIRM-001, UX-005) ; en fin de liste après divider (MENU-003) ;
   - **Purger les données** : détail du plugin seulement, **confirmation renforcée par saisie de l'id** (CONFIRM-002, UX-005) — irréversible ;
   - Voir les logs/diagnostics : navigation vers l'onglet logs du détail.
3. **Dialogue d'installation** (CUI-505/506, CONFIRM-003) : modale de niveau 4 ; affiche le **rapport de sécurité avant acceptation** (paquets pip, permissions recommandées, outils `dangerous` — SEC-005), les dépendances avec **rapport de conflit bloquant** (RT-005) rendu explicite, jamais d'installation partielle ; les permissions recommandées sont présentées comme **suggestions non contraignantes** (DEC-V11) et chaque case cochée crée une grant explicite nommée et révocable (PERM-002 — mécanisme de grant complet en phase 05 : ici, le bloc est affiché selon la décision du journal, les grants réelles créées quand le PermissionManager existe ; le documenter) ; opération longue → ASYNC-005 (progression persistante). Installation par drag-and-drop (UI 05 §2.4, UX-011) : optionnelle, même pipeline, état « Scanning… » explicite (INSTALL-002).
4. **Détail plugin** (`/plugins/{id}`) :
   - **Overview** (CUI-507) : santé, incidents récents (si source disponible), expositions (routes API, outils, capacités, MCP, vues UI — avec liens vers onglets/pages, CUI-106) ; side « À propos » (auteur, licence, homepage, mode, contraintes de version, date d'installation) ;
   - **onglets adaptatifs** (CUI-508) : onglets sans contenu → empty state (« This plugin exposes no tools ») ; onglets sans objet masqués (ex. API si aucune capacité `kind: api`) ;
   - **zone données** (CUI-509, DEC-V17) : tailles affichées avant purge (UX-005), sauvegarde déclenchable, purge = double confirmation (§5.2) ;
   - **état Invalid** (CUI-510) : cause lisible en tête (Alert error, ERR-002) + détail technique en Code Block replié (ERR-003) + actions « Corriger et réessayer » / « Désinstaller » ;
   - **état Failed** (CUI-511) : cause du dernier échec + historique des incidents + actions « Retry activation » / « Stop » / « Disable » ; auto-disable (MON-003) présenté comme décision visible et réversible ;
   - **onglet logs** : affichage minimal (Log Viewer de 04-02 filtré sur le plugin) + lien croisé vers la page `/logs` — la page Logs complète est post-vertical-slice, prévoir le lien et un rendu minimal conforme (LOG-001..005, CUI-1202/1203 masquage des secrets) ;
   - onglets Configuration/Permissions : masqués en v1 ou empty state explicite selon la décision du journal (permissions en phase 05) — à préciser dans le compte rendu.
5. **Temps réel et objets supprimés** : suivi par le WebSocket de 04-04 (CUI-207, refresh ciblé) ; plugin désinstallé sous les yeux → ligne retirée + toast / bandeau « This plugin is no longer installed » + actions (CUI-208) ; transition d'un plugin visible depuis la liste comme le détail.
6. **Responsive** (UI 05 §6, LAYOUT-BP-001/002) : compact — colonnes secondary masquées, actions dans le menu `⋯`, détail en tabs, dialogue 360 px ; wide — side panel « À propos » ouvert par défaut.
7. **Validation checklist V-\*** : exécuter les points applicables aux deux pages et documenter le résultat.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est proposée à la validation humaine.
- Toute modification imprévue de 04-01..04-05 ou de l'API de 04-04 (ex. champ de diagnostics manquant) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques.
- Règles : CUI-501..512, CUI-001, CUI-106, CUI-207/208, LC-001/007/008, TABLE-001..008, STATUS-*/COLOR-STATE-*, CONFIRM-001..004, TOAST-*, ASYNC-001..008, ERR-001..007, EMPTY-001..008, MENU-001..006, SEC-004/005, I18N-001, V-01..V-37 (applicables).
- Aucune action d'administration ne contourne l'API de 04-04 : le UI Host n'a pas d'accès direct aux composants du Core.
- Les permissions recommandées du dialogue d'installation n'autorisent rien par elles-mêmes (DEC-V11) : ne pas implémenter un faux accord implicite.

## 7. Fichiers et composants concernés

- Créés : page `/plugins` (liste + filtres + actions), page `/plugins/{id}` (overview + onglets + zone données + états Invalid/Failed + onglet logs minimal), dialogue d'installation, mappings d'états.
- Modifiés : routes `/plugins` et `/plugins/{id}` de 04-03 (remplacement des placeholders) ; client API de 04-04 (additions typées si besoin).

## 8. Tests attendus

- **Liste** : fixture hello-world aux états Installed/Active/Disabled → mapping CUI-501 exact (libellé + glyphe + couleur de la triade) ; `Degraded` simulé → `running` + alerte warning (pas d'état custom, COLOR-STATE-003 — cas d'échec) ; filtres et recherche fonctionnels avec debounce ; virtualisation activée > 200 lignes.
- **Actions** : activate/deactivate/stop → transition visible + toast ; double clic pendant une transition → action désactivée + tooltip (CUI-502/LC-001) ; **désinstallation** → confirmation simple nommant le plugin, données conservées (LC-008 vérifié après réinstallation) ; **purge** → saisie de l'id obligatoire, mauvaise saisie refusée (CONFIRM-002 — cas d'échec) ; action indisponible (ex. « Désactiver » sur Installed) → désactivée + tooltip (CUI-503 — jamais masquée).
- **Installation** : dialogue affiche le rapport avant acceptation ; conflit de dépendance simulé → blocage explicite avec rapport (RT-005, jamais d'installation partielle) ; installation réussie → plugin `Installed`, auto-activate respecté.
- **Détail** : overview montre les expositions réelles de hello-world (vue enregistrée via le registre de 03-02) ; onglet sans contenu → empty state ; onglet sans objet → masqué (CUI-508) ; état Invalid simulé (manifeste corrompu) → cause lisible + Code Block replié (CUI-510) ; état Failed simulé → cause + actions de récupération (CUI-511).
- **Temps réel** : plugin désinstallé depuis une autre vue pendant la consultation du détail → bandeau CUI-208, jamais de disparition brute.
- **A11y** : table navigable au clavier (roving tabindex, CUI-1804), confirmations conformes (focus initial Annulation), secrets masqués dans le logs minimal (CUI-1203).

## 9. Critères d'acceptation

1. `/plugins` affiche la table conforme (colonnes primary/secondary, mapping CUI-501, filtres, recherche) avec empty state CUI-001.
2. Toutes les actions de cycle de vie passent par l'API de 04-04, avec transitions visibles (CUI-502) et actions indisponibles désactivées + tooltip (CUI-503).
3. La désinstallation confirme simplement (« Data is kept », LC-008) ; la purge exige la saisie de l'id (CONFIRM-002).
4. Le dialogue d'installation présente le rapport de sécurité et les dépendances avant acceptation ; un conflit bloque explicitement (CUI-505, RT-005).
5. Le détail plugin fournit l'overview des expositions (CUI-507), les onglets adaptatifs (CUI-508), la zone données avec tailles (CUI-509), et les états Invalid/Failed lisibles et actionnables (CUI-510/511).
6. L'onglet logs minimal + lien vers `/logs` existent sans pré-implémenter la page Logs complète.
7. Le temps réel reflète les changements d'état sans re-render global ; un objet supprimé sous les yeux produit un état explicite (CUI-207/208).
8. Checklist V-\* applicable verte ; aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés, tests et résultats (états, actions, échecs déclenchés), critères validés avec preuve (captures par état), résultat de la checklist V-*, risques, décisions à arbitrer (ex. traitement des grants avant la phase 05, onglets différés).

- **VALIDATED** : liste + détail conformes à UI 05, actions et confirmations conformes, tests verts.
- **PARTIAL** : par exemple onglet Permissions en placeholder — restes listés avec motif.
- **BLOCKED** : 04-04 non validé ou contrat d'API divergent.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement) ; `prompts/` (hors rapports produits) ; les décisions VALIDATED.
- L'intégration des vues de plugins (04-07) ; la page `/logs` complète (post-vertical-slice) ; les registres de permissions (phase 05).
- Le backend Python hors corrections justifiées de l'API de 04-04.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le mapping CUI-501 est la traduction la plus sensible : 13 états d'architecture vers 9 états UI ; un état oublié (ex. `UninstalledData`) apparaîtra comme un bug en vertical slice.
- « Désactiver » sur un plugin `Installed` doit être désactivé + tooltip (CUI-503) : c'est le principal enseignant du modèle d'états — ne pas le remplacer par un masquage « logique ».
- La purge double confirmation saisit l'**id**, pas le nom (CONFIRM-002) : tester la mauvaise saisie.
- L'onglet logs minimal ne doit pas devenir la page Logs (périmètre post-slice) : filtrage simple sur le plugin, lien croisé, pas d'export ni de suivi avancé.
- Les permissions recommandées cochées ne doivent créer des grants que si le mécanisme existe : sinon afficher le bloc comme informatif et le noter — un faux accord serait un défaut de sécurité (DEC-V11).
