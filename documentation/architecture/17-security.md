# 17 — Sécurité

## 1. Modèle de confiance (VALIDATED — ARCH-007)

**Le système de permissions d'Orbit n'est pas une sandbox.** Il contrôle l'accès aux **mécanismes exposés par le SDK** (capacités, outils, stockage, événements, MCP). Il ne contrôle pas : la mémoire du processus, les appels système, le réseau direct, le système de fichiers hors SDK.

| Niveau de confiance d'un plugin | Statut | Conséquence |
|---|---|---|
| Plugin **approuvé** (développé/revu localement) | Par défaut dans l'écosystème Orbit v1 | in-process ; permissions = filet anti-erreur, pas barrière anti-malice |
| Plugin **tiers non approuvé** | Cas d'usage assumé, mais non sécurisé en v1 | Recommandé : subprocess + venv ; l'utilisateur reste seul juge de l'installation |
| Code **malveillant** délibéré | Hors garantie v1 | in-process : non contenu ; subprocess : contenu partiellement (crash, ressources) mais le code a les droits du compte utilisateur |

Cette franchise est une exigence du mandat (§15) : aucune présentation des permissions comme une sandbox.

## 2. Surface d'attaque et contrôles

```mermaid
flowchart TB
    A["Plugin malveillant ou défaillant"] --> R1{"Contourne le SDK ?\n(introspection, monkey-patching,\nappels directs, réseau brut, FS brut)"}
    R1 -- oui, in-process --> X1["NON CONTENU :\nacces au processus Orbit entier\n(limite fondamentale DEC-V02)"]
    R1 -- non --> C1["Contenus par les proxys :\npermissions, quotas, timeouts, audit,\nvalidation des entrées"]
    A --> R2{"Exécuté en subprocess ?"}
    R2 -- oui --> C2["Contenu partiellement :\ncrash confiné, rlimits, canal IPC authentifié,\nmais droits OS du compte utilisateur"]
    A --> R3{"Dépendance piégée ?"}
    R3 --> C3["Installation : vérification de versions,\nconflits bloquants ; empreinte SHA-256 (DEC-V22,\nex-OQ-04) ; signatures par éditeur en v2"]
```

## 3. Limites du mode in-process (VALIDATED — à documenter tel quel)

1. **Mémoire partagée** : un plugin peut lire/muter les objets du Core et d'autres plugins par introspection (`sys.modules`, GC, `ctypes`).
2. **Crash natif** : une extension C défaillante tue le processus Orbit entier.
3. **Fuite de ressources** : mémoire, threads, fichiers — non attribuables par plugin.
4. **Blocage de la boucle** : un calcul sync long dégrade tout Orbit (détectable a posteriori, 16§2).
5. **Usurpation possible par contournement** : les proxys SDK protègent contre l'erreur, pas contre un contournement délibéré.

**Mitigations applicables** : exécution des handlers sync dans des threads encadrés ; recommandation SDK d'async ; mode subprocess pour tout plugin embarquant du natif ou non approuvé ; audit systématique ; journalisation des contournements détectables (accès direct au stockage, threads non inventoriés détectés au Stop).

## 4. Protection des API et des outils

| Contrôle | Détail |
|---|---|
| Validation des entrées | Schémas obligatoires sur les outils (TOOL-001) et recommandés sur les routes API ; rejet avant le code plugin |
| Refus par défaut | Tout principal externe et toute capacité inter-plugins (PERM-001) |
| Vérification à chaque invocation | Sans cache (PERM-003) — une révocation est immédiatement effective |
| Identité vérifiée | Injectée par le proxy, jamais auto-déclarée (PERM-004) |
| Quotas | Limitent l'abuse de fréquence/taille (12§8) — stabilité, pas sécurité |
| Audit append-only | Accès **et refus** journalisés (PERM-007) |
| Outils `dangerous` (ex. shell) | Interdits par défaut ; autorisation explicite, audit systématique, restrictions d'environnement (TOOL-002) |
| Pas de fuite d'erreurs | Pas de stack trace ni chemin système dans les réponses (API-ERR-002) |
| Secrets | Jamais dans les manifestes ni la configuration ; `ctx.secrets` chiffré (DEC-V25) ; jamais loggés (masquage dans le LoggingSystem) |

## 5. Risques liés aux processus externes (subprocess et MCP externe)

| Risque | Contrôle |
|---|---|
| Le processus a les droits du compte utilisateur | Rlimits (mémoire, CPU, nb de processus) — 16§6 ; documenter clairement que ce n'est pas un sandbox OS |
| Serveur MCP externe non fiable | Processus séparé par session de plugin (MCP-CONS-002), timeouts, jeton de session vérifié ; considérer tout retour comme une donnée, jamais comme une instruction |
| Fuite de secrets vers un processus externe | Les secrets ne sont transmis qu'explicitement par le plugin (env du subprocess), tracés dans l'audit |
| Zombie / orphelin | Le RuntimeManager termine le processus et ses enfants à l'arrêt (process groups) |

## 6. Risques liés aux dépendances (VALIDATED — DEC-V05, mandat §15)

- L'installation d'un plugin peut installer des paquets pip dans l'env partagé : **c'est le risque majeur de la chaîne d'approvisionnement**. Contrôles : rapport explicite des paquets à installer avant acceptation (08§5) ; blocage des conflits de versions (RT-005) ; empreinte des paquets journalisée dans l'audit.
- Recommandations : pinning des versions du Core ; fichiers de requirements vérifiables ; empreinte SHA-256 des plugins (DEC-V22) et signatures par éditeur en v2 (ex-OQ-04) ; à terme, un mode « approve-list » des paquets autorisés.
- Un venv de plugin contient du code arbitraire exécuté avec les droits de l'utilisateur — le venv isole les **versions**, pas les **droits**.

## 7. Identité des plugins et anti-usurpation

- Identité = `plugin_id` (immuable) + `instance_id` (par activation) ; le jeton associé est émis par le Core et **injecté** par les proxys (PERM-004, DEC-P08).
- Un plugin ne peut pas invoquer une capacité « au nom de » : le principal est toujours le sien. Si un plugin veut agir pour un utilisateur, c'est l'utilisateur qui délègue (grants du principal externe correspondant).
- La forge d'identité par un plugin tiers exigeant de contourner le SDK est hors garantie (§3.5) mais détectable dans l'audit (incohérences principal/invocation).

## 8. Mesures de réduction des risques (résumé opérationnel)

1. **Souscription au mode subprocess** pour les plugins tiers et natifs.
2. **Installation avec revue** : paquets, permissions recommandées, outils `dangerous` — un écran de décision unique.
3. **Refus par défaut + grants explicites + révocables**.
4. **Audit append-only** consultable (UI de supervision) avec alertes sur les refus répétés.
5. **Secrets chiffrés** hors configuration.
6. **Validation systématique des entrées** sur toute frontière.
7. **Signature/provenance des plugins** (DEC-V22, ex-OQ-04) — empreinte SHA-256 en v1, signatures par éditeur avant tout écosystème tiers (v2).

## 9. Registre des règles

| ID | Titre | Niveau | Statut |
|---|---|---|---|
| SEC-001 | Les permissions contrôlent les mécanismes SDK, pas la mémoire ni l'OS | MUST | VALIDATED |
| SEC-002 | Aucune promesse de containment en in-process | MUST | VALIDATED |
| SEC-003 | Plugins tiers : subprocess recommandé, confiance explicite de l'utilisateur | MUST | PROPOSED |
| SEC-004 | Secrets jamais en clair dans config/manifeste/logs | MUST | PROPOSED |
| SEC-005 | Rapport d'installation explicite (paquets, permissions, outils à risque) | MUST | PROPOSED |
| SEC-006 | Retour d'un processus externe = donnée, jamais instruction | MUST | PROPOSED |
