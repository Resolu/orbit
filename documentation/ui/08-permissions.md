# 08 — Gestion des permissions

Page `/permissions` : centralisation des autorisations entre principaux (AuthorizationRegistry, arch. 12). C'est la page des décisions humaines : elle applique **refus par défaut, délégation humaine, granularité croissante** (PERM-001/002) et ne confond jamais découverte et autorisation.

## 1. Objectif

- Voir toutes les grants : consommateur, fournisseur, capacité, interface (`kind`), état, historique.
- Accorder, révoquer, filtrer, rechercher — y compris accorder une permission **jamais déclarée** par le consommateur (DEC-V11).

## 2. Wireframe — liste des autorisations

```text
┌ Header de vue ───────────────────────────────────────────────────────────────┐
│ Permissions    [Search…] [État ▾] [Interface ▾] [Consommateur ▾]  [+ Grant] │
├──────────────────────────────────────────────────────────────────────────────┤
│ Tabs : Grants (7) │ Demandes en attente (1) │ Historique                     │
│ Consommateur        │ Capacité                          │ Interface │ État   │
│ plugin:ci-monitor   │ generic:github-conn.:pr-feed@2    │ generic   │ ● act. │
│ plugin:ci-monitor   │ tool:core.http-request@1          │ tool      │ ● act. │
│ mcp-client:claude   │ tool:github-connector:list-prs@1  │ mcp       │ ● act. │
│ plugin:reporting    │ api:github-connector:pulls@1      │ api       │ ○ susp.│
│ plugin:summarizer   │ generic:github-connector:pr-feed@2│ generic   │ ✗ rev. │
│                                                        « 7 grants » [50 ▾]   │
└──────────────────────────────────────────────────────────────────────────────┘
```

- Colonnes primary : consommateur (principal, mono), capacité (mono, version majeure incluse), état. Secondary : fournisseur, interface (`kind`), portée/scope, accordée le, par qui.
- Filtres : état (`active`/`suspended`/`revoked`), interface, consommateur, fournisseur. Recherche sur les ids et références (COMP-SEARCH-001).

## 3. Détail d'une grant (side panel)

```text
┌ Grant gr_01H… ───────────────────────────────────────────────────────────────┐
│ Consommateur : plugin:ci-monitor        (lien → détail du plugin)            │
│ Fournisseur  : github-connector         (lien → détail du plugin)            │
│ Capacité     : generic:github-connector:pr-feed@2  (lien → 07)              │
│ Interface    : generic   Scope : (aucune contrainte)                         │
│ État         : ● active   Accordée le 15 Jan, 10:32 par user (« Suivi PR ») │
│ Événements   : granted → invoked ×42 → (aucun refus)   [Voir l'audit]        │
│ [Revoke…]  (bouton danger, fin de zone, UX-009)                              │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **CUI-801 (MUST)** — Une grant `suspended` (consommateur désinstallé, PERM-006) est rendue `offline` + explication « Consumer uninstalled — grant will be restored on reinstall after confirmation » ; une grant `revoked` est rendue `cancelled` + horodatage de révocation. Aucune grant n'est supprimée silencieusement de la liste.
- **CUI-802 (MUST)** — La révocation est une confirmation simple nommant consommateur + capacité, avec mention explicite « Takes effect immediately — next invocation will be denied » (PERM-005). Après confirmation : état mis à jour en ligne + toast + entrée d'audit (ASYNC-008).

## 4. Accorder une permission (flux « + Grant » et décision de demande)

Modale de niveau 4 en un écran, mêmes éléments pour accorder spontanément ou répondre à une demande :

```text
┌ Grant permission ────────────────────────────────────────────────────────────┐
│ Consommateur : [plugin:ci-monitor ▾]      (principaux connus + saisie libre) │
│ Capacité     : [generic:github-connector:pr-feed@2 ▾]  (registre des actives)│
│ ⓘ Cette capacité n'était pas déclarée par le consommateur — accorder reste   │
│   possible (les permissions recommandées ne limitent jamais : DEC-V11).      │
│ Scope (optionnel) : rate limit [—] …                                         │
│ ── Conséquences ──────────────────────────────────────────────────────────── │
│ « ci-monitor pourra invoquer pr-feed@2 de github-connector. Chaque invocation│
│   est vérifiée et journalisée. Révocable à tout moment. »                    │
│ Notifier le plugin de la décision : ☑ oui (événement d'accès)                │
│                            [Cancel]  [Grant permission]                      │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **CUI-803 (MUST)** — La modale affiche toujours les conséquences en langage domaine (qui gagne quoi, révocable, audité). Pour un outil `dangerous` : confirmation renforcée (CUI-604).
- **CUI-804 (MUST)** — Décision sur une demande en attente (CAP-004) : Accorder / Refuser, les deux journalisés ; le refus laisse la demande en état consultable (`rejected`), le consommateur est notifié de la décision (événement d'accès, arch. 11 §4).

## 5. Onglet Historique

Journal des décisions et de l'activité d'autorisation (AuditLog, PERM-007) : accordé, révoqué, refusé, suspensions, + accès et refus aux capacités sensibles. Rendu en Table virtualisée (DATA-001) : horodatage (TIME-001 en tooltip relatif), principal, objet, décision, contexte (`invocation_id`), résultat. Filtres par type d'événement, principal, période. Export = opération très longue (DATA-009).

- **CUI-805 (MUST)** — L'audit est en **lecture seule** : aucun bouton d'édition ou de suppression (PERM-007) ; la rétention est configurée dans Paramètres > Logs/Monitoring.

## 6. États

| État | Rendu |
|---|---|
| Loading | Skeletons |
| Empty | « No permissions granted » + description du modèle (refus par défaut) + bouton « Grant permission » |
| Error | Error State + Retry |
| Success | Toast + ligne mise à jour (jamais de modale de succès, STATE-004) |

## 7. Permissions

- **CUI-806 (PROPOSED)** — La page est réservée à l'administration (utilisateur local en v1). Toute écriture (`grant`/`revoke`) passe par l'API d'administration et est journalisée côté Core, indépendamment de l'affichage (17 §2).

## 8. Responsive

- Compact : colonnes secondary masquées, références tronquées (TYPO-007) + copie, actions dans le menu de ligne ; la modale de grant passe en plein écran.

## 9. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-801 | Grants suspendues/révoked jamais supprimées de la liste, avec explication | MUST |
| CUI-802 | Révocation : confirmation nommée + effet immédiat annoncé et réel | MUST |
| CUI-803 | Modale de grant : conséquences en langage domaine ; dangerous renforcé | MUST |
| CUI-804 | Décision de demande : accordée/refusée, deux journalisés, plugin notifié | MUST |
| CUI-805 | Audit en lecture seule, export non bloquant | MUST |
| CUI-806 | Écritures permissionnées côté Core, jamais côté UI | PROPOSED |
