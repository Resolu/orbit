# 17 — Sécurité et permissions dans l'interface

Principe fondateur : **l'interface n'est jamais une frontière de sécurité** (CUI-004). Toute permission est vérifiée par le Core, côté serveur, au moment de l'action — indépendamment de ce que l'UI affiche, masque ou désactive. L'UI gère l'*expérience* des permissions, jamais leur *application*.

## 1. Répartition des responsabilités

| Responsabilité | Porteur |
|---|---|
| Vérifier une action (activer un plugin, révoquer une grant, répondre à une demande) | Core — API d'administration, identité du principal, AuditLog (PERM-*, CORE-006) |
| Décider de ce qui est visible | UI — reflet des permissions renvoyées par le Core, revérifié à chaque navigation (CUI-317) |
| Journaliser décisions et refus | Core — AuditLog append-only (PERM-007) |
| Valider une destination de navigation depuis une notification | Core — NotificationCenter (CUI-1317) |

- **CUI-1701 (MUST)** — Aucun contrôle d'interface ne peut produire un effet qu'une permission interdit : un bouton masqué ou grisé n'est jamais la protection ; le Core refuse et journalise toute action non autorisée, même déclenchée par une UI manipulée.

## 2. Pages et actions non autorisées

| Situation | Expérience (UI-DEC-P04) | Application réelle |
|---|---|---|
| Page de plugin nécessitant une permission non satisfaite | Entrée **masquée** de la sidebar et de la recherche | Navigation directe par URL → écran « Not authorized » (état error standard + retour) ; le Core revalide |
| Page native (v1 mono-utilisateur) | Accessible | Écritures réservées à l'administration locale (OQ-10) |
| Action non autorisée dans une page accessible | Bouton **désactivé + tooltip explicite** (« Requires permission X »), jamais invisible : l'utilisateur comprend ce qui existe et ce qui lui manque | Le Core refuse avec `PERMISSION_DENIED` → toast erreur + état persistant (ERR-005) |
| Données partiellement visibles (avec OQ-05) | Compteur explicite « n entries hidden by permissions » (UX-010) | Filtre appliqué côté Core |

- **CUI-1702 (MUST)** — L'écran « Not authorized » n'affiche jamais l'existence ou le contenu de la page cible au-delà de son nom.
- **CUI-1703 (MUST)** — Les réponses `PERMISSION_DENIED` du Core sont affichées comme des états normaux et explicites (13 §4 côté plugin ; toast + ligne concernée côté UI), jamais des erreurs techniques brutes.

## 3. Sessions et authentification

- V1 (VALIDATED — DEC-V23, UI-DEC-V10) : jeton local loopback émis par le Core, clés API nommées pour les consommateurs externes, sessions par accès (DEC-T08). L'UI utilise le jeton local : **pas d'écran de connexion en v1** ; gestion des clés d'API dans Paramètres > Accès.
- Si l'auth évolue (OAuth2/OIDC, post-v1 — DEC-V23) : l'écran de connexion, la gestion de session (expiration, révocation) et le menu utilisateur deviennent des pages natives à documenter — voir 19.
- **CUI-1704 (MUST)** — Toute action sensible déclenchée depuis l'UI est attribuable (horodatage + principal) dans l'audit ; l'UI affiche ce contexte dans les détails (08 §3).

## 4. Confirmations pour les actions sensibles

Appliquées strictement (CONFIRM-001/002, UX-005) : purge de données (saisie de l'id, CUI-509), désinstallation, révocation de permission (CUI-802), grant d'un outil `dangerous` (CUI-604), arrêt de session MCP externe (CUI-1004), vidage des notifications (CUI-1304). La variante renforcée (saisie du nom exact) est réservée aux actions irréversibles ou à forte portée.

## 5. Risques liés aux contenus fournis par les plugins

| Risque | Contrôle |
|---|---|
| Injection (HTML/script dans un libellé, une description, une notification) | Contenu de plugin = **texte pur** rendu tel quel (I18N-002, CUI-1302, SEC-006) ; jamais interprété (markup, URL `javascript:`, etc.) |
| CSS hostile | Isolation PLUGIN-ISO-001..006 : scoping, pas de `--orbit-*` en écriture, superpositions via API uniquement |
| DOM hors racine | PLUGIN-ISO-006 : pas de montage hors racine plugin, pas de listeners globaux |
| Superposition trompeuse (UI « phishing » par plugin) | Les superpositions passent par les couches du Core (PLUGIN-ISO-005) ; une modale/porte-action de plugin est toujours marquée de sa source (CUI-1301) |
| Notification trompeuse | Source affichée et vérifiée ; actions relayées au plugin, jamais exécutées par le Core (CUI-1308) ; le Core ne présente jamais une réponse utilisateur comme une commande exécutée |
| Destination de navigation | Référence interne validée seulement (CUI-1317) — une notification ne peut jamais produire de redirection externe |
| Raccourcis détournés | Liste canonique fermée (KEYB-001) — un plugin ne réattribue pas un raccourci |

- **CUI-1705 (MUST)** — Tout texte fourni par un plugin est échappé/tronqué aux mêmes règles que les données du Core (TYPO-007) ; aucune chaîne de plugin ne peut altérer la structure du shell (LAYOUT-010).
- **CUI-1706 (MUST)** — Les demandes interactives sont protégées : identité de l'émetteur vérifiée, une seule réponse valide (CUI-1309), transitions réservées (CUI-1310), expiration contrôlée par le Core (CUI-1312).

## 6. Registre des règles

| ID | Titre | Niveau |
|---|---|---|
| CUI-1701 | Aucun effet autorisé par l'UI seule ; le Core applique et journalise | MUST |
| CUI-1702 | « Not authorized » ne divulgue pas la cible | MUST |
| CUI-1703 | Refus de permission = état normal explicite, jamais une erreur brute | MUST |
| CUI-1704 | Actions sensibles attribuables dans l'audit | MUST |
| CUI-1705 | Contenu de plugin : échappé, tronqué, incapable d'altérer le shell | MUST |
| CUI-1706 | Demandes interactives : identité, unicité de réponse, transitions et expiration côté Core | MUST |
