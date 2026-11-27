# Patterns — Temps et internationalisation

Langue de référence, externalisation des chaînes, formats de dates, heures et nombres. Références : TYPO-001 (mono pour données techniques), TYPO-008 (tabular-nums), TYPO-010, DATA-007.

## 1. Internationalisation

- **I18N-001 (MUST)** — L'anglais est la langue de référence de l'interface : toutes les chaînes sont écrites et externalisées en anglais (clés de ressources, jamais de texte en dur dans les composants). Toute chaîne affichable — libellés, tooltips, messages d'erreur, empty states, confirmations, toasts, textes d'aide — provient du catalogue de ressources. Une chaîne codée en dur dans un composant ou un plugin est un défaut bloquant.
- **I18N-002 (MUST)** — Pas de texte dans les images : toute information textuelle est du texte réel (sélectionnable, traduisible, accessible aux lecteurs d'écran). Une capture ou un diagramme peut illustrer, jamais porter une information absente du texte environnant.
- **I18N-003 (MUST)** — Interpolation jamais par concaténation : les chaînes utilisent des placeholders nommés (« Deleted {name} and {count} items »), jamais `« Deleted » + name + « and » + count + « items »`. L'ordre des mots varie selon la langue et la concaténation rend la traduction impossible. La pluralisation est gérée par le système de ressources (formes pluriel explicites : « 1 item » / « {count} items »), jamais par concaténation d'un « s » conditionnel.
- **I18N-004 (MUST)** — Nombres et métriques localisés selon la locale de l'utilisateur (séparateurs de milliers et décimaux), mais toujours rendus en `font.mono` avec `font-variant-numeric: tabular-nums` et alignés à droite dans les tableaux et metric cards (TYPO-008). La localisation ne s'applique jamais aux données techniques : IDs, hashes, chemins, commandes restent tels quels (TYPO-001).

## 2. Dates et heures

Deux régimes : technique (données brutes) et lisible (parcours de l'utilisateur).

- **TIME-001 (MUST)** — Format technique : ISO 8601 (`2025-01-15T14:32:07Z`), en `font.mono` (`type.mono.md` ou `mono.sm` dans les tableaux denses), pour toute donnée technique : logs, payloads, configs, APIs, exports. Aucun format localisé dans une donnée destinée à être copiée, parsée ou comparée.
- **TIME-002 (MUST)** — Format lisible : dates relatives par défaut (« 2m ago », « in 3h », `type.caption`, `text.muted`), avec l'horodatage absolu complet en tooltip au survol (pattern tooltip de TYPO-007). Le relatif est mis à jour chaque minute. Basculer en absolu permanent est permis dans les vues où la comparaison prime (logs, historiques de build), sur décision de la vue.
- **TIME-003 (MUST)** — Tous les timestamps affichés sont dans le fuseau de l'utilisateur ; le fuseau est visible dans les tooltips : « Jan 15, 2025, 14:32:07 UTC+1 (Europe/Paris) ». Aucun timestamp n'est affiché dans un fuseau implicite sans mention dans le tooltip.
- **TIME-004 (MUST)** — Les données distantes horodatées dans un autre fuseau (builds CI, logs de serveurs distants, événements d'agents) sont affichées dans le fuseau local de l'utilisateur, avec l'horodatage original et son fuseau en tooltip : « 14:32 local (09:32 UTC at build machine) ». Jamais de conversion silencieuse perdue : l'original reste toujours accessible dans le tooltip.

## 3. Tableau récapitulatif

| Contexte | Format | Famille | Règle |
|---|---|---|---|
| Valeur copiable / technique | ISO 8601 | `font.mono` | TIME-001 |
| Date lisible dans une liste | Relatif + tooltip absolu | `type.caption` | TIME-002 |
| Tooltip de date | Absolu + fuseau | `type.caption` | TIME-003 |
| Build / log distant | Local + original en tooltip | `font.mono` / `type.caption` | TIME-004 |
| Métrique, nombre | Localisé + tabular-nums | `font.mono` | I18N-004 |
| Chaîne UI | Ressource anglaise, placeholders nommés, pluriels | `font.sans` | I18N-001/003 |

## Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| I18N-001 | Anglais référence, chaînes externalisées, zéro texte en dur | MUST |
| I18N-002 | Pas de texte dans les images | MUST |
| I18N-003 | Interpolation par placeholders, pluralisation gérée | MUST |
| I18N-004 | Nombres localisés, tabular-nums, techniques non localisés | MUST |
| TIME-001 | ISO 8601 en mono pour les données techniques | MUST |
| TIME-002 | Relatif par défaut + tooltip absolu, maj chaque minute | MUST |
| TIME-003 | Fuseau utilisateur, fuseau visible dans les tooltips | MUST |
| TIME-004 | Données distantes en local, original + fuseau en tooltip | MUST |
