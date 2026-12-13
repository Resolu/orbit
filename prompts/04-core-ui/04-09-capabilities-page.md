# PROMPT 04-09 — Page Capacités

| | |
|---|---|
| **Identifiant** | 04-09 |
| **Phase** | 04 — Core UI |
| **Ordre** | 29 / 55 |
| **Prérequis** | 04-01 VALIDATED · 04-02 VALIDATED · 04-03 VALIDATED · 05-01 VALIDATED · 05-02 VALIDATED · 05-04 VALIDATED |
| **Statut** | VALIDATED (2026-12-07) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001). Le Core UI fournit les pages natives pour administrer le système. La page **Capacités** (`/capabilities`) expose l'inventaire des capacités déclarées par les plugins, avec une distinction claire entre **découverte** et **autorisation** (ARCH-004, CUI-104). Cette page consomme le CapabilityRegistry (phase 05) et l'AuthorizationRegistry (phase 05), et applique le contrat `orbit.ui` du design system.

## 2. Objectif

Implémenter la page `/capabilities` : inventaire des capacités exposées par les plugins, avec filtres, détail par capacité, et visualisation des états d'autorisation. Cette page rend visible le principe fondamental **découverte ≠ autorisation** (CUI-104) : une capacité peut être découverte sans être autorisée.

## 3. Prérequis à vérifier

- **04-01 VALIDATED** : UI Host et design tokens en place.
- **04-02 VALIDATED** : bibliothèque de composants du design system incluant Table, Status Indicator, Badge, Side Panel, Search Input, Select, Tabs.
- **04-03 VALIDATED** : routage interne avec la route `/capabilities` réservée et navigation fonctionnelle.
- **05-01 VALIDATED** : CapabilityRegistry existant et alimenté.
- **05-02 VALIDATED** : PermissionManager et AuthorizationRegistry fonctionnels.
- **05-04 VALIDATED** : UI des permissions implémentée (pour les liens croisés).
- Le Core expose les endpoints d'API pour consulter les capacités et les grants.

Sinon : **BLOCKED** — les registres de capacités et d'autorisations sont des dépendances strictes.

## 4. Documents à consulter

- `documentation/ui/07-capabilities.md` — **document principal** : wireframe, règles CUI-701 à CUI-706, structure de la page.
- `documentation/architecture/11-capability-system.md` — §1–2 (CapabilityRegistry, types de capacités), §5–6 (disponibilité, cycle de vie), §7 (audit).
- `documentation/architecture/12-permissions-and-authorization.md` — §1–2 (AuthorizationRegistry, grants), §5 (autorisation par type d'événement — contexte), §6 (journalisation).
- `documentation/design-system/components/tables.md` — TABLE-001..008 (table principale).
- `documentation/design-system/components/data-display.md` — Badge, Status Indicator (9 états).
- `documentation/design-system/patterns/empty-states.md` — EMPTY-001..007.
- `documentation/design-system/patterns/error-handling.md` — gestion des erreurs.
- `documentation/ui/03-navigation.md` — CUI-304 (badge de compteur dans la sidebar).
- `documentation/ui/05-plugins.md` — pour les liens croisés vers le détail des plugins.

## 5. Tâches à réaliser

1. **Structure de la page** :
   - En-tête avec titre « Capacités », champ de recherche globale, filtres par Type (Toutes / api / tool / mcp / generic / event), Fournisseur (tous les plugins + core), Autorisation (Toutes / Autorisées / Non autorisées / En demande).
   - Onglets principaux : **Toutes**, **Autorisées**, **En demande** — avec badge de compteur pour « En demande » (CUI-304, CUI-701).
   - Table des capacités avec colonnes : Référence (mono, copiable, CUI-702), Type, Fournisseur, Disponibilité (Status Indicator, CUI-704), Accès (badge `grants/demandeurs`, CUI-701).

2. **Comportement de la table** :
   - Tri par défaut : référence alphabétique.
   - Pagination ou virtualisation si > 200 capacités (DATA-006).
   - Lignes des capacités : une ligne par version majeure (CUI-705) — `generic:plugin:capability@1` et `@2` sont deux lignes distinctes.
   - Tooltip sur la colonne Accès : « X grants actives, Y demandeurs en attente » (CUI-701).

3. **Filtrage et recherche** :
   - Recherche textuelle sur la référence et la description (fournie par le registre).
   - Filtre par type : api, tool, mcp, generic, event.
   - Filtre par fournisseur : liste des plugins actifs + core (multi-select).
   - Filtre par autorisation : autorisées (≥ 1 grant), non autorisées (0 grant, 0 demande), demandes en attente (≥ 1 demande).

4. **Side panel de détail d'une capacité** (clic sur une ligne) :
   - En-tête : référence mono copiable incluant la version majeure (`@2`, CUI-702).
   - Section « Fournisseur » : nom du plugin, état (● Active / ○ Inactive / etc.), lien vers `/plugins/{id}` (CUI-704).
   - Section « Disponibilité » : état aligné sur le cycle de vie du fournisseur (Available, Unavailable — provider paused, Unavailable — provider stopping, Withdrawn — provider uninstalled), avec tooltip et horodatage (CUI-704).
   - Section « Consommateurs » : liste des plugins consommateurs avec état (✓ granted, ✗ not_authorized, ⏳ request pending) + raison pour les demandes en attente + bouton **[Décider]** pour les demandes (lien vers la décision de 05-04, CUI-703).
   - Section « Contrat » : schéma d'entrée/sortie (Code Block replié, ERR-003).
   - Section « Permissions nécessaires » : description du type de capacité et règles d'autorisation.
   - Actions : [Voir l'audit] (lien vers la page d'audit des permissions), [Voir le fournisseur] (lien vers le détail du plugin).

5. **Onglet « En demande »** :
   - Liste dédiée des demandes d'accès en attente (`request_access` non résolues).
   - Colonnes : Consommateur, Capacité, Raison, Date.
   - Action par ligne : bouton **[Décider]** ouvrant le flux de décision (accorder/refuser) de `documentation/ui/08-permissions.md` §4.

6. **Gestion des états** :
   - **Loading** : skeletons sur la table et le side panel.
   - **Empty** (aucun plugin) : « No capabilities exposed — install and activate a plugin » + bouton « Plugins » (CUI-001).
   - **Empty filtré** : « No capabilities match the current filters » + action « Reset filters » (EMPTY-001).
   - **Partial** : tooltip précis sur les capacités dont le contrat n'a pas pu être résolu (EMPTY-007).
   - **Error** : Error State + Retry (CUI-703, CUI-704).

7. **Liens croisés** :
   - Chaque fournisseur est un lien vers `/plugins/{id}`.
   - Chaque consommateur dans le détail est un lien vers `/plugins/{id}`.
   - Le badge de demandes en attente dans la sidebar (CUI-304) reflète le compte de l'onglet « En demande ».

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** — toute correction nécessaire est signalée, jamais appliquée.
- **Pas de logique métier dans le Core UI** (ARCH-001, CUI-002) : cette page affiche uniquement des données, jamais de décision d'autorisation (la décision reste dans les endpoints du Core ou les prompts de la phase 05).
- **Découverte ≠ autorisation** (ARCH-004, CUI-104) : une capacité peut être visible sans être autorisée — la colonne Accès reflète cet état.
- **Identité infalsifiable** (CUI-702) : la référence et le fournisseur sont fournis par le Core, jamais modifiables par les plugins.
- **Ne pas afficher de données sensibles** : les secrets sont masqués (SEC-004, CUI-1203).
- **Responsive** : en compact, colonnes secondaires masquées, référence tronquée avec copie au hover (TYPO-007, KV-002).

## 7. Fichiers et composants concernés

```text
ui/src/pages/CapabilitiesPage.vue          (page principale)
ui/src/pages/CapabilitiesDetailPanel.vue     (side panel de détail)
ui/src/components/CapabilitiesTable.vue      (composant de table réutilisable)
ui/src/components/CapacityReference.vue       (affichage de la référence mono copiable)
ui/src/api/capabilities.ts                 (appels API vers le Core)
ui/src/router/index.ts                      (route /capabilities)
```

## 8. Tests attendus

- **Nominal** : page chargée, capacités listées, filtres fonctionnels, détail d'une capacité s'ouvre.
- **Filtrage** : chaque filtre réduit correctement la liste ; combinaison de filtres.
- **Onglet « En demande »** : affiche uniquement les capacités avec demandes en attente ; compteur de badge correct.
- **Side panel** : ouverture/fermeture, affichage des consommateurs avec états corrects, bouton Décider fonctionne.
- **Liens croisés** : navigation vers les pages plugins, vers l'audit.
- **États vides** : messages empty corrects selon le contexte.
- **Responsive** : affiche correct en compact, reference tronquée avec copie.
- **Cas d'échec** : erreur réseau → Error State + Retry.

## 9. Critères d'acceptation

1. La page `/capabilities` est accessible via la navigation et l'URL directe.
2. La table affiche toutes les capacités avec leurs états de découverte et d'autorisation.
3. Les filtres (recherche, type, fournisseur, autorisation) fonctionnent correctement.
4. Le side panel de détail affiche toutes les informations requises (CUI-701 à CUI-705).
5. L'onglet « En demande » liste les demandes d'accès avec action « Décider » fonctionnelle.
6. La distinction découverte ≠ autorisation est visible en permanence (CUI-104, CUI-701).
7. Les liens croisés vers les pages plugins fonctionnent.
8. Tous les états (loading, empty, error) sont conformes au design system.
9. La page est conforme WCAG 2.2 AA (accessibilité vérifiée).
10. Aucune documentation modifiée, aucun code métier dans l'UI.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé des changements, fichiers créés/modifiés, captures d'écran des états principaux, tests exécutés et résultats, critères d'acceptation avec preuve, risques identifiés.

- **VALIDATED** : page fonctionnelle, critères 1–10 vérifiés.
- **PARTIAL** : fonctionnalités partielles, restes listés.
- **BLOCKED** : dépendances manquantes (registres de capacités/autorisations non VALIDATED).

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/architecture/`, `documentation/ui/`, `documentation/design-system/`.
- `prompts/README.md` et tout autre fichier de `prompts/`.
- Les registres CapabilityRegistry et AuthorizationRegistry (phase 05).
- Les composants du design system de 04-02.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- La distinction découverte vs autorisation est le **point clé** de cette page — un utilisateur doit comprendre immédiatement qu'une capacité visible peut ne pas être utilisable (CUI-104).
- Ne pas mélanger cette page avec la page Permissions (05-04) : Capacités = catalogue des offres, Permissions = gestion des grants.
- Les versions majeures distinctes doivent être des lignes séparées (CUI-705) — les grants de `@1` ne s'appliquent pas à `@2`.
- Le compteur de demandes en attente doit être mis à jour en temps réel (WebSocket ou polling) pour refléter les changements d'état.
- Si un plugin fournisseur est désactivé ou en échec, sa capacité doit afficher l'état « Unavailable » avec la raison (CUI-704).
