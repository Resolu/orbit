# PROMPT 04-10 — Page Logs

| | |
|---|---|
| **Identifiant** | 04-10 |
| **Phase** | 04 — Core UI |
| **Ordre** | 30 / 55 |
| **Prérequis** | 04-01 VALIDATED · 04-02 VALIDATED · 04-03 VALIDATED · 01-05 VALIDATED |
| **Statut** | VALIDATED (2026-12-07) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). Le Core UI fournit les pages natives pour administrer le système. La page **Logs** (`/logs`) expose le journal centralisé des logs du Core et des plugins (LoggingSystem, arch. 03 §6). L'origine de chaque entrée est toujours identifiable (producteur injecté par le proxy — le plugin ne peut pas usurper son identité de log).

## 2. Objectif

Implémenter la page `/logs` : journal centralisé avec recherche, filtrage, lecture, copie et export des logs, avec distinction claire des sources (Core vs plugins). Cette page utilise le composant **Log Viewer** implémenté en 04-02.

## 3. Prérequis à vérifier

- **04-01 VALIDATED** : UI Host et design tokens en place.
- **04-02 VALIDATED** : bibliothèque de composants incluant **Log Viewer** (conforme LOG-001..005).
- **04-03 VALIDATED** : routage interne avec la route `/logs` réservée et navigation fonctionnelle.
- **01-05 VALIDATED** : LoggingSystem fonctionnel avec logs structurés et corrélation.
- Le Core expose un endpoint d'API pour consulter les logs (streaming ou pagination).

Sinon : **BLOCKED** — le LoggingSystem et le composant Log Viewer sont des dépendances strictes.

## 4. Documents à consulter

- `documentation/ui/12-logs.md` — **document principal** : wireframe, règles CUI-1201 à CUI-1205, fonctionnalités.
- `documentation/architecture/03-core-components.md` — §6 (LoggingSystem : logger hiérarchique par plugin, corrélation).
- `documentation/design-system/components/data-display.md` — LOG-001..005 (Log Viewer).
- `documentation/design-system/patterns/data-density.md` — DATA-005..009 (stream, buffer, export).
- `documentation/design-system/patterns/error-handling.md` — gestion des erreurs.
- `documentation/design-system/patterns/empty-states.md` — EMPTY-001..007.
- `documentation/ui/03-navigation.md` — intégration dans la navigation.

## 5. Tâches à réaliser

1. **Structure de la page** :
   - En-tête avec titre « Logs » et toolbar :
     - Champ de recherche locale (Cmd/Ctrl+F, KEYB-001) sur message + champs structurés.
     - Filtre par **Niveau** (Select multi : trace/debug/info/warn/error) avec préfixe texte + couleur (LOG-002).
     - Filtre par **Source** (Multi Select : `core` + tous les plugins installés, SELECT-004).
     - Filtre par **Période** (Date Picker ou « last n minutes », DATE-001).
     - Boutons : [Export ▾] (menu avec JSONL/TXT), [⏸ Pause], [↻ Follow] (DATA-005).

2. **Zone principale** :
   - Composant **Log Viewer** (de 04-02) intégrant :
     - Conteneur inset mono 28 px, virtualisé (LOG-001, CUI-1201).
     - Affichage chronologique anti-chronologique par défaut.
     - Buffer plafonné à 10 000 lignes en mémoire (DATA-006, CUI-1201).
     - Ligne d'en-tête persistante « X older lines — load full history » si buffer plafonné (DATA-006).

3. **Comportement du Log Viewer** :
   - **Suivi temps réel** (Follow) : auto-scrollé, suspendu dès que l'utilisateur remonte (DATA-005, CUI-1201). Bouton « Resume follow » + compteur de lignes en attente.
   - **Pause** : le flux continue d'arriver en mémoire (compteur « n pending »), rejeu à la reprise (STREAM-003/004).
   - **Recherche locale** : résultats surlignés, navigation entre résultats (KEYB-001).
   - **Détail d'une entrée** (clic sur une ligne, side panel) :
     - Horodatage ISO 8601 mono (TIME-001).
     - Niveau, source (badge `core` ou nom du plugin, lien vers `/plugins/{id}`), plugin_id.
     - request_id/invocation_id (si présent) avec lien cliquable → filtre sur la corrélation.
     - Champs structurés en Key Value List (KV-001, copie au hover KV-002).
     - Payload en Code Block replié.
     - Actions : [Copy entry] (JSON), [Open in context].

4. **Fonctionnalités avancées** :
   - **Export** : sélection filtrée en `.jsonl` ou `.txt` (DATA-009). Pour les exportations volumineuses, opération non bloquante avec indication de progression.
   - **Corrélation** : clic sur un `request_id` ou `invocation_id` filtre la vue sur toutes les entrées avec cette corrélation.
   - **Identité infalsifiable** : la source est rendue par une colonne dédiée (CUI-1202) — un plugin ne peut pas se faire passer pour un autre.

5. **Masquage des secrets** :
   - Les secrets sont masqués à l'affichage et au stockage (CUI-1203, SEC-004) : champs reconnus comme sensibles rendus `••••` avec tooltip « masked — value not logged ».

6. **Gestion des états** :
   - **Loading** : skeletons de lignes mono (CUI-1201).
   - **Empty** (aucun log) : « No log entries match the current filters » + action « Reset filters » (EMPTY-001).
   - **Empty initial** : « No log entries yet » + suggestion d'action.
   - **Partial** : bandeau « Rotation: entries older than 14 days are archived » (rétention configurable, DATA-007).
   - **Error** : Error State + Retry (CONN-002 — données conservées + bandeau).

7. **Indicateur Live** :
   - Indicateur Live (LIVE-001/002) à côté du titre quand le suivi actif.

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** — toute correction nécessaire est signalée, jamais appliquée.
- **Pas de logique métier dans le Core UI** (ARCH-001, CUI-002) : cette page affiche uniquement des logs, jamais de modification.
- **Logs ≠ Audit** (CUI-1205, PERM-007) : lien permanent vers la page d'audit (à créer, signaler dans le compte rendu).
- **Ne pas afficher de données sensibles** : implémenter le masquage des secrets côté frontend et côté Core (SEC-004).
- **Buffer plafonné** : 10 000 lignes max en mémoire (DATA-006) — au-delà, affichage du message de troncature.
- **Virtualisation** : obligatoire pour les performances avec > 200 lignes (TABLE-001..008).

## 7. Fichiers et composants concernés

```text
ui/src/pages/LogsPage.vue              (page principale)
ui/src/components/LogViewer.vue         (réutilise le composant de 04-02)
ui/src/components/LogEntryDetail.vue    (side panel de détail)
ui/src/api/logs.ts                     (appels API vers le Core)
ui/src/router/index.ts                  (route /logs)
ui/src/utils/secrets-masking.ts        (masquage des secrets)
```

## 8. Tests attendus

- **Nominal** : page chargée, logs affichés, recherche et filtrage fonctionnels.
- **Log Viewer** : virtualisation, buffer plafonné, recherche locale, détail d'entrée.
- **Follow/Pause** : suivi temps réel fonctionne, pause conserve les données, reprise affiche les lignes manquées.
- **Export** : export JSONL et TXT fonctionne, gestion des gros volumes.
- **Corrélation** : clic sur request_id filtre correctement la vue.
- **Secrets** : les champs sensibles sont masqués dans toutes les vues.
- **États** : loading, empty, partial, error affichent les messages corrects.
- **Responsive** : colonne timestamp figée, détail en overlay.
- **Cas d'échec** : erreur réseau → Error State + Retry, données conservées.

## 9. Critères d'acceptation

1. La page `/logs` est accessible via la navigation et l'URL directe.
2. Le composant Log Viewer est intégré et conforme LOG-001..005.
3. Tous les filtres (recherche, niveau, source, période) fonctionnent correctement.
4. Le suivi temps réel (Follow) et la pause fonctionnent sans perte de données.
5. Le détail d'une entrée affiche toutes les informations requises (CUI-1201..1203).
6. L'export fonctionne pour les formats JSONL et TXT.
7. Les secrets sont masqués à l'affichage (CUI-1203, SEC-004).
8. La distinction Logs ≠ Audit est visible (lien vers l'audit, CUI-1205).
9. Tous les états (loading, empty, partial, error) sont conformes.
10. La page est conforme WCAG 2.2 AA.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, captures d'écran des états principaux, tests exécutés et résultats, critères d'acceptation avec preuve, risques identifiés.

- **VALIDATED** : page fonctionnelle, critères 1–10 vérifiés.
- **PARTIAL** : fonctionnalités partielles, restes listés.
- **BLOCKED** : dépendances manquantes (LoggingSystem ou Log Viewer non VALIDATED).

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Le composant Log Viewer de 04-02 (sauf extensions documentées).
- Le LoggingSystem de 01-05.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Le composant Log Viewer de 04-02 est **réutilisé**, pas réimplémenté — si des extensions sont nécessaires (ex. corrélation), les ajouter dans ce prompt et documenter la compatibilité.
- Le masquage des secrets doit être implémenté **côté Core** (dans le LoggingSystem) ET **côté UI** (pour les champs qui pourraient être ajoutés par des plugins) — c'est une défense en profondeur (SEC-004).
- Le buffer de 10 000 lignes est une limite **mémoire**, pas disque — le Core peut conserver plus de logs sur disque (arch. 15 §6).
- Si le Core ne supporte pas encore le streaming des logs, implémenter un polling avec intervalle configurable (à documenter dans le compte rendu).
- La page doit rester performante avec 10 000 lignes affichées (virtualisation obligatoire).
