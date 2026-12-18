# PROMPT 15-01 — Conception : UI web possédée par les plugins (mode hybride)

| | |
|---|---|
| **Identifiant** | 15-01 |
| **Phase** | 15 — Extensibilité de l'UI des plugins |
| **Ordre** | 58 / 68 |
| **Prérequis** | 04-07 VALIDATED · 07-02 VALIDATED · 09-03 VALIDATED · 11-02 VALIDATED · 13-01 VALIDATED · décision du commanditaire du 2026-12-18 (voir §1) |
| **Statut** | VALIDATED (2026-12-18, revue orchestrateur : spécification `15-01-plugin-web-ui-spec.md`, section H H1..H17 proposée, DEC-J08 enregistré) |

## 1. Rappel du contexte projet

Orbit est un Core Python générique de gestion de plugins (ARCH-001) : il fournit les mécanismes, les plugins portent le métier. L'UI Host est une application Vue 3 servie par le Core (DEC-T04). Le modèle actuel de contenu des vues de plugins est `orbit.view/1` : un descriptif JSON fermé, rendu par le Host avec les composants du design system dans un Shadow DOM (DEC-T10, DEC-J02, `prompts/reports/view-descriptor-spec.md`).

Le commanditaire a décidé le **2026-12-18** d'aller plus loin : un plugin doit pouvoir afficher l'interface qu'il veut (« écran web ou autre »), pas seulement les nœuds du catalogue. La décision retenue est un modèle **hybride** :
- le rendu déclaratif reste le mode par défaut et le chemin recommandé pour les vues simples ;
- une vue peut être **web** : le plugin livre des assets HTML/CSS/JS statiques, le Core les sert, le Host les monte dans une **iframe sandboxée** et expose des services contrôlés par un pont `postMessage`.

Cette décision du commanditaire précise DEC-T10 (elle ne l'annule pas) : le Host n'exécute toujours **aucun code de plugin** ; le code web du plugin s'exécute confiné dans l'iframe, à origine opaque, sans accès au DOM, au stockage ni aux jetons du Host. Les documentations restent intouchables (DEC-J05) : ce prompt produit la spécification et les propositions de correction, pas une modification de `documentation/`.

## 2. Objectif

Produire la spécification complète et exécutable du modèle hybride (`prompts/reports/15-01-plugin-web-ui-spec.md`) : contrats, modèle de menace, protocole du pont, service des assets, permissions, thème, accessibilité, versionnage, plan de tests. Ajouter les propositions de correction documentaire correspondantes (section H de `prompts/reports/documentation-corrections.md`). Aucun code n'est écrit dans cette étape.

## 3. Prérequis à vérifier

- `prompts/README.md` §7 : 04-07, 07-02, 09-03, 11-02 et 13-01 sont VALIDATED.
- Le mode hybride et le périmètre « plateforme générique + besoins Garmin » sont actés par le commanditaire (2026-12-18) ; ce prompt en est la formalisation.
- `next_step.md` (racine du dépôt) : note de besoins réelle du plugin Garmin (lecture seule, fichier de l'utilisateur, ne pas modifier, ne pas commiter).
- `prompts/reports/view-descriptor-spec.md` et `prompts/reports/14-01-web-ui-auth-report.md` existent.
- Le dépôt est propre (hors `next_step.md` non suivi).

Si un prérequis manque : **BLOCKED**.

## 4. Documents à consulter

Architecture :
- `documentation/architecture/01-vision-and-principles.md` (P4 headless, ARCH-001..008, DEC-V02)
- `documentation/architecture/05-plugin-manifest.md` §2–3 (section `ui`, MANIFEST-001)
- `documentation/architecture/07-plugin-sdk.md` §3.10 (`ctx.ui`)
- `documentation/architecture/10-api-gateway.md` §4, §8, §9 (serveur unique, auth, erreurs)
- `documentation/architecture/12-permissions-and-authorization.md` §1, §3, §8
- `documentation/architecture/15-configuration-and-storage.md` §2
- `documentation/architecture/17-security.md` (intégralité : ce qui est garanti et ce qui ne l'est pas)
- `documentation/technology/04-frontend.md`, `09-build-and-deployment.md`, `10-technology-decisions.md` (DEC-T04, DEC-T10), `11-open-questions.md` (TQ-09)

UI / design system :
- `documentation/ui/15-plugin-ui-integration.md` (intégralité)
- `documentation/ui/17-security-and-permissions.md`
- `documentation/ui/18-responsive-and-accessibility.md`
- `documentation/design-system/plugins/integration.md`, `isolation.md`, `component-api.md`
- `documentation/design-system/accessibility/` (checklist V-01..V-37 : lire le fichier de validation)

Décisions et livrables existants :
- `prompts/reports/decisions-journal.md` (DEC-T10, DEC-J01, DEC-J02, DEC-J05)
- `prompts/reports/view-descriptor-spec.md`
- `prompts/reports/documentation-corrections.md`
- `next_step.md`

## 5. Tâches à réaliser

### 5.1 Cadrer les modes de rendu

1. Définir le **modèle à deux modes** par vue : `declarative` (défaut, `orbit.view/N`) et `web` (assets possédés par le plugin). Une vue a un mode unique et explicite ; le mode est déclaré au manifeste et vérifié à l'enregistrement (MANIFEST-001).
2. Définir ce que le mode web **ne change pas** : enregistrement/retrait de la vue par `ctx.ui.register_view` (CUI-1501/1504/1505), namespace `/plugins/<plugin-id>/…` (CUI-313), permission de navigation (CUI-317), page de remplacement à la désactivation (CUI-1505), Error Boundary (CUI-1508).
3. Définir ce que le mode web **ajoute** : racine d'assets du plugin, page d'entrée, capacités du pont demandées, cycle de vie de la session web.

### 5.2 Modèle de sécurité et de menace (exigence centrale)

4. Décrire le confinement retenu et le justifier :
   - iframe HTML avec attribut `sandbox` **sans** `allow-same-origin` (origine opaque), sans `allow-top-navigation`, `allow-popups`, `allow-modals`, `allow-downloads` ; préciser `allow-scripts` / `allow-forms` et pourquoi ;
   - conséquences de l'origine opaque sur les CSP (`'self'` ne désigne pas l'origine Core), sur `localStorage`/cookies/`indexedDB`, sur les requêtes relatives ;
   - aucune capacité du Host héritée par l'iframe (pas de jeton loopback, pas de cookie, pas de DOM parent, pas de WebSocket du Host).
5. Établir une **matrice de menace** iframe ↔ Host : lecture du DOM/stockage/jeton, navigation de premier niveau, UI spoofing (modale factice), clickjacking, messages forgés, déni de service (boucle, messages géants), fuite d'événements d'autres plugins, exfiltration réseau, persistance après désactivation. Pour chaque menace : atténuation prévue et risque résiduel assumé (honnêteté ARCH-007).
6. Définir la politique réseau de l'iframe : ce que le plugin web peut charger (CSP : uniquement l'origine Core pour ses assets et le runtime Orbit ; `connect-src 'none'` par défaut sauf si une capacité du pont l'autorise ; `img-src` borné ; pas de CDN tiers). Justifier.
7. Définir ce que le plugin peut faire directement (son propre JS, son DOM dans l'iframe, ses assets) et ce qui **doit** passer par le pont (navigation, notifications, dialogues, actions, événements, configuration, accès API).

### 5.3 Service des assets et ticket de session

8. Spécifier le mécanisme d'authentification des sous-ressources : l'iframe ne peut pas porter `Authorization` sur ses requêtes d'assets. Concevoir un **ticket de session web** court-lived, opaque et aléatoire (≥ 256 bits), émis par une route authentifiée `POST /api/plugins/{plugin_id}/ui/views/{view_id}/web-session`, lié à `(plugin_id, view_id)`, avec expiration, nombre de sessions borné, révocation au Stop/désactivation/désinstallation.
9. Spécifier les routes : émission du ticket, service des assets (`GET …/ui/web/{ticket}/{asset_path}`), runtime du pont et feuille de tokens servis par le Core. Décrire la résolution de `asset_path` (relatif, décodage unique, rejet de `..`, `\\`, NUL, liens symboliques, sortie de la racine), la liste blanche de types MIME, les en-têtes (CSP, `nosniff`, `Referrer-Policy`, cache/ETag), les quotas (taille totale, nombre de fichiers), l'absence de listing et le comportement quand le plugin est arrêté.
10. Prouver que le ticket **n'ouvre pas** l'API d'administration : il n'authentifie que la lecture des assets d'un plugin. Définir la sémantique d'erreur (ticket inconnu/expiré/révoqué → 404 sans fuite d'information).

### 5.4 Pont `orbit.ui.bridge/1`

11. Spécifier le protocole : version, handshake parent → iframe avec `MessageChannel` (le parent valide `event.source === iframe.contentWindow`), canal privé ensuite, enveloppe des messages, `id` de corrélation, réponse `ok/error`, erreurs canoniques, timeout par méthode, taille maximale de message, débit maximal, fermeture propre.
12. Lister les méthodes v1 et leur contrat exact (entrée, sortie, erreurs, permission sous-jacente) :
    - `ui.ready`, `ui.resize` (enfant → parent, sans permission) ;
    - `theme.get` (tokens sémantiques, densité, reduced motion, contraste) ;
    - `navigate` (route interne autorisée, contrôle CUI-317) ;
    - `notify.toast`, `notify.push` (via le NotificationCenter, source injectée `plugin:<id>`) ;
    - `dialog.confirm` (dialogue natif du Host) ;
    - `events.subscribe` / `events.unsubscribe` (uniquement les événements du namespace du plugin, payloads filtrés) ;
    - `action.invoke` (action de vue du plugin, dépend de 15-06) ;
    - `api.request` (proxy borné vers les routes HTTP du plugin, jamais celles du Core ni d'un autre plugin) ;
    - `config.get` / `config.save` (dépend de 15-10, permission explicite) ;
    - `clipboard.write`.
    Pour chaque méthode : refus par défaut si elle n'est pas déclarée dans `ui.navigation[].web.bridge` du manifeste. Ne pas créer un second système de permissions : réutiliser la permission du service sous-jacent et l'auditer.
13. Définir le thème : tokens injectés dans l'iframe (CSS servi par le Core + attributs `data-theme`/`data-density`), mise à jour à chaud, `PLUGIN-API-004` respecté, aucune mutation des tokens par le plugin (`PLUGIN-ISO-002`).
14. Définir l'accessibilité : `title` de l'iframe depuis le libellé de vue, focus, clavier, pas de piège de focus, responsabilité WCAG 2.2 AA du contenu plugin documentée et vérifiable, `prefers-reduced-motion`.

### 5.5 Versionnage et cycle de vie

15. Définir les versions : `orbit.ui` (contrat SDK), `orbit.view/N` (format déclaratif), `orbit.ui.bridge/1` (pont), et la compatibilité (arch. 18, COMPAT-001..005, PLUGIN-API-003). Justifier MAJOR/MINOR.
16. Définir le cycle de vie d'une session web : création à la navigation, destruction à la sortie de vue, au Stop/désactivation, à la révocation du ticket, au changement de plugin ; comportement si le plugin redémarre pendant la session ; événements Core publiés.
17. Définir l'observabilité : logs, audit des méthodes sensibles (`api.request`, `config.save`, `action.invoke`), métadonnées (plugin, view, principal) sans contenu sensible.

### 5.6 Évolution déclarative et besoins Garmin

18. Recenser ce qui reste à faire côté déclaratif pour couvrir `next_step.md` §3.3 et §3.4, et proposer la répartition : nœuds `Chart`, `Metric Card`, `Tabs`, `Columns`, formulaire éditable (`Input`, `Select`, `Toggle`, `Textarea`), `Markdown` borné. Pour chaque proposition : cas d'usage Garmin, coût, alternative (web view).
19. Traiter les écarts de `next_step.md` §3.1 (bouton), §3.2 (publication), §3.4 (config) comme des exigences de la phase et vérifier qu'un prompt de la chaîne les couvre (15-06, 15-07, 15-10).

### 5.7 Propositions de correction documentaire

20. Ajouter dans `prompts/reports/documentation-corrections.md` une section **H. Phase 15 (2026-12-18)**, statut PROPOSÉES non appliquées, avec une entrée par divergence : DEC-T10 (iframe désormais admise en mode web), TQ-09, technology/04, ui/15, design-system plugins (isolation/integration), arch. 05 (manifeste `ui`), arch. 07 (`ctx.ui`), arch. 10 (routes d'assets/ticket), arch. 15 (config save), arch. 17 (modèle sandbox), ui/14 (config plugin), design-system components (Chart/Metric Card). Chaque entrée : fichier/localisation, constat, proposition, nature.
21. Proposer l'enregistrement de la décision du commanditaire dans `prompts/reports/decisions-journal.md` (ex. `DEC-J08`), sans l'écrire à sa place si le prompt ne le demande pas : le format exact de la proposition doit figurer dans le rapport, l'orchestrateur l'enregistrera après validation.

## 6. Contraintes techniques

- **Aucune modification de `documentation/`** (DEC-J05) et aucun code dans cette étape.
- La spécification doit être exécutable : chaque contrat a des champs nommés, des types, des limites numériques et des erreurs canoniques.
- Respecter ARCH-001/002/003, SEC-006, CUI-1501..1508, PLUGIN-ISO-001..008, COMP-USE-001, A11Y-009/010, API-AUTH-001.
- Ne pas présenter le sandbox iframe comme une garantie absolue : documenter les limites (le navigateur reste l'autorité, le contenu plugin peut mentir visuellement dans son cadre).
- Le jeton loopback ne doit jamais apparaître dans l'URL de l'iframe, dans le protocole du pont ni dans les assets servis.
- Penser « déployé » (UI statique servie par le Core) et « desktop Tauri » (13-02) : la même solution doit fonctionner dans les deux.

## 7. Fichiers et composants concernés

- À créer : `prompts/reports/15-01-plugin-web-ui-spec.md`.
- À modifier : `prompts/reports/documentation-corrections.md` (ajout de la section H uniquement).
- Lecture seule : `next_step.md`, `documentation/`, `prompts/reports/view-descriptor-spec.md`, `prompts/reports/decisions-journal.md`.

## 8. Tests attendus

Pas de tests de code (aucun code). Le rapport doit inclure :
- une auto-vérification de complétude : chaque section 5.1–5.7 cochée avec la section correspondante du rapport ;
- un tableau de traçabilité « exigence → contrat du rapport » pour les 11 prompt suivants (15-02..15-11) ;
- une revue de cohérence contre `view-descriptor-spec.md` (aucune contradiction non expliquée) et contre arch. 17 (aucune garantie surestimée).

## 9. Critères d'acceptation

1. La spécification définit les deux modes de rendu et leur sélection sans ambiguïté.
2. Le modèle de menace couvre au minimum les 9 menaces de §5.2 (5) avec atténuation et risque résiduel.
3. Le protocole du pont est complet : handshake, enveloppe, méthodes v1, erreurs, timeouts, limites, permissions.
4. Le ticket de session est spécifié : émission authentifiée, liaison, expiration, révocation, portée asset-only.
5. Les règles de service des assets couvrent traversée, symlinks, MIME, CSP, cache, quotas, plugin arrêté.
6. Les contrats de thème et d'accessibilité sont spécifiés.
7. Les versions et la compatibilité sont justifiées.
8. Chaque écart de `next_step.md` est couvert par un prompt nommé de la chaîne.
9. La section H de `documentation-corrections.md` est ajoutée avec au moins une entrée par domaine listé en §5.7 (20).
10. `documentation/` est intacte (`git status --short documentation/` vide) et aucun fichier de code n'a été modifié.

## 10. Validation humaine

L'agent termine par un compte rendu (§12 du gabarit) avec : statut proposé, résumé, fichiers, décisions prises, points ouverts, risques. L'orchestrateur relit la spécification, vérifie les AC un par un, puis décide VALIDATED / PARTIAL / BLOCKED. L'agent s'arrête ici : aucun prompt ultérieur n'est exécuté sans validation.

## 11. Ne pas modifier

- `documentation/` (toute correction passe par la section H).
- `next_step.md`.
- `prompts/README.md`, les prompts existants, `prompts/reports/decisions-journal.md`.
- Tout code du dépôt.
- Aucun commit, push, stash, checkout ou reset.

## 12. Livrables et points de vigilance

Livrables :
- `prompts/reports/15-01-plugin-web-ui-spec.md` (spécification complète, sections 1–N).
- Section H ajoutée à `prompts/reports/documentation-corrections.md`.

Pièges connus :
- Une origine opaque dans une iframe sandboxée change la sémantique CSP : ne pas écrire `script-src 'self'` en supposant que cela désigne l'origine Core.
- Un `postMessage` avec `targetOrigin: "*"` est inévitable vers une origine opaque : c'est `event.source` qu'il faut vérifier, puis passer sur un `MessageChannel`.
- Ne pas confondre « ticket d'assets » et « jeton d'authentification » : le ticket ne doit donner accès à rien d'autre qu'aux assets du plugin.
- Le plugin peut dessiner une fausse modale dans son iframe : prévoir une règle de présentation (cadre visible, pas de plein écran trompeur) et documenter le risque résiduel.
- Toujours vérifier les liens symboliques et le double décodage dans le service d'assets.
