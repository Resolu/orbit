# PROMPT 03-05 — RuntimeManager et mode subprocess complet

| | |
|---|---|
| **Identifiant** | 03-05 |
| **Phase** | 03 — Plugin SDK |
| **Ordre** | 20 / 51 |
| **Prérequis** | 03-04 VALIDATED |
| **Statut** | VALIDATED |

## 1. Rappel du contexte projet

Orbit exécute les plugins en in-process (défaut, DEC-V02) ou en subprocess (DEC-V03, DEC-V04). Le mode est **déclaratif** (`runtime.mode` du manifeste — RT-001 : jamais deviné par le Core) et préparé à l'installation : un venv implique subprocess, et jamais deux SDK dans un même interpréteur (RT-002, DEC-V04). Le composant Core **RuntimeManager** (`IRuntimeManager`, arch. 03 §1) possède les processus satellites : spawn, supervision des Host Agents, proxy IPC, arrêt. Il ne résout pas les dépendances — c'est une étape du pipeline d'installation (08 §5, DEC-V05). En subprocess, les transitions du LifecycleManager sont identiques à l'in-process : seul le transport change (IPC, 03-04).

## 2. Objectif

Implémenter le composant Core `IRuntimeManager` (spawn, terminate avec grâce, status), brancher la création idempotente du venv dans le pipeline d'installation, intégrer le mode subprocess au LifecycleManager avec les mêmes transitions qu'en in-process, et appliquer les rlimits (16 §6) — aboutissant au mode subprocess complet, démontré de bout en bout avec un plugin réel.

## 3. Prérequis à vérifier

- **03-04 VALIDATED** : Host Agent `orbit.sdk.host`, protocole `orbit.ipc/1`, faux hôte de test.
- Pipeline d'installation de 02-05 (InstallationWatcher, INSTALL-001..003) et LifecycleManager de 02-04 opérationnels.
- Le plugin `hello-world` (03-03) sert de sujet réel ; sa fixture subprocess de test existe.
- Le journal `prompts/reports/decisions-journal.md` est disponible (détails d'exécution des modes, limites rlimits par plateforme).

Sinon : s'arrêter avec **BLOCKED**.

## 4. Documents à consulter

1. `documentation/architecture/09-runtime-and-dependencies.md` — **§3 (contrat IRuntimeManager), §5 (gestion des dépendances, DEC-V04), §6 (matrice de décision)** et rappel §4 (Host Agent, 03-04).
2. `documentation/architecture/08-plugin-installation.md` — **§5** (création/alimentation du venv à l'installation, idempotent et rejouable), §8 (scénarios d'erreur, création venv échouée).
3. `documentation/architecture/16-monitoring-and-errors.md` — **§6 (rlimits subprocess)**, §2 (détection subprocess : exit, mémoire, CPU), §5 (timeout RPC → terminaison forcée).
4. `documentation/architecture/06-plugin-lifecycle.md` §3.3/§3.4 (séquences Activate/Stop identiques quel que soit le mode), §4 (timeouts de référence).
5. `documentation/architecture/03-core-components.md` §1 (RuntimeManager : responsabilités et non-responsabilités).
6. `documentation/architecture/17-security.md` §4 (le subprocess n'est pas non plus un sandbox — honnêteté ARCH-007).

## 5. Tâches à réaliser

1. **Composant `IRuntimeManager`** (09 §3) : `spawn(manifest, data_dir, identity) -> SubprocessHandle`, `terminate(handle, grace) -> TerminationReport`, `status(plugin_id)` (pid, mémoire, cpu, up_since). Une seule responsabilité : posséder les processus satellites, ni résoudre des dépendances ni exécuter du plugin.
2. **Venv dédié dans le pipeline d'installation** (08 §5) : pour `runtime.mode: subprocess`, création et alimentation de `.orbit/venv/` depuis `requirements.txt`/`dependencies.packages`, **idempotent et rejouable** ; exécution par l'étape d'installation (pas un composant Core permanent) ; échec de création → `InstalledInvalid` cause runtime (08 §8). Respecter INSTALL-003 : n'écrire que sous `.orbit/`.
3. **Spawn du Host Agent** : lancer `python -m orbit.sdk.host` avec **l'interpréteur du venv du plugin**, argv/env selon la séquence de 09 §4 (manifeste, data_dir, jeton d'identité — RT-003). RT-001 : le mode vient du manifeste ; RT-002 : un venv implique subprocess, jamais deux SDK dans un interpréteur.
4. **Intégration au LifecycleManager** : les transitions in-process et subprocess sont **identiques vues du Core** (06 §3.3/§3.4) — Initialize/Start/Pause/Resume/Stop passent par l'IPC (`lifecycle/*`, `registry/*`) ; retrait des capacités avant `on_stop` (LC-006) au travers de la désinscription IPC prévue en 03-04 ; compensation Core en cas d'échec (06 §6) ; le plugin subprocess ne participe jamais à sa propre compensation.
5. **rlimits** (16 §6) : appliquer au spawn, subprocess uniquement — mémoire (RLIMIT_AS ou cgroups si disponibles), CPU (nice/cgroups), fichiers ouverts et processus enfants (RLIMIT_NOFILE, RLIMIT_NPROC) ; valeurs configurables, défauts documentés ; sur les plateformes où un mécanisme manque, le documenter honnêtement (ARCH-007) plutôt que de le simuler.
6. **Nettoyage des processus enfants** : chaque plugin subprocess dans son **process group** ; à l'arrêt : fermeture stdin (arrêt gracieux), délai de grâce (défaut 20 s, 06 §4), puis terminaison forcée (SIGKILL du groupe) — pas de zombies, pas d'orphelins ; les enfants re-parentés sont détectés et terminés.
7. **Détection d'exit** : sortie inattendue du processus → incident structuré (`process_killed`, 16 §2/§9), publié sur l'EventBus, plugin marqué selon la machine d'incidents ; le HealthMonitor complet reste en 10-01 — livrer ici la détection et l'événement, pas les politiques de redémarrage automatique.
8. **Cohérence ApiGateway/inscriptions** : les inscriptions d'un plugin subprocess passent par le Core via IPC et sont vérifiées au manifeste (MANIFEST-001) comme en in-process — aucune différence visible côté consommateur (10 §11 : mêmes préfixes, même auth, même format d'erreur).

## 6. Contraintes techniques

- **Interdiction de modifier `documentation/`** ; toute correction nécessaire est proposée à la validation humaine.
- Toute modification imprévue d'un composant des phases précédentes (02-04, 02-05, 03-04) : expliquer pourquoi, identifier les conséquences, proposer la correction, demander validation si une décision VALIDATED est remise en cause.
- Pas de commit ni de push git automatiques.
- Règles : RT-001..RT-006, INSTALL-001/002/003, DEC-V03/V04/V05, LC-001..006, MON-001/005/006, STOR-002, STRUCT-002, ARCH-007, CORE-001/006.
- En in-process, aucune limite par plugin (16 §6) : ne pas prétendre le contraire ; les limites de 16 §6 ne s'appliquent qu'au subprocess.
- La supervision in-process reste best-effort (MON-005) : ne pas la « renforcer » dans ce prompt.

## 7. Fichiers et composants concernés

- Créés : composant Core `RuntimeManager` (`IRuntimeManager` + implémentation), étape venv du pipeline d'installation, gestion des process groups et rlimits, gestionnaire d'exit/incident subprocess.
- Modifiés : LifecycleManager (02-04) pour déléguer au RuntimeManager quand `runtime.mode: subprocess` ; pipeline d'installation (02-05) pour l'étape venv.
- Créés : tests subprocess de bout en bout.

## 8. Tests attendus

- **Subprocess de bout en bout** : la fixture hello-world subprocess (venv créé par le pipeline) suit Activate → Active → Stop → Unload : inscriptions via IPC visibles au registre, stockage proxifié fonctionnel, événements reçus.
- **Crash confiné** : un plugin de test subprocess qui provoque un exit brutal (ou une sortie OOM simulée) → incident `process_killed` publié, Core **inchangé** et fonctionnel (le crash reste dans le subprocess) ; état du plugin stable et documenté (LC-003).
- **Arrêt gracieux puis forcé** : `terminate` avec grâce courte sur un plugin qui ignore `on_stop` → SIGTERM/grâce → terminaison forcée du process group, aucun zombie résiduel (vérification OS dans le test).
- **Venv idempotent** : rejouer l'étape venv deux fois → résultat identique, pas d'installation partielle ; échec volontaire de création (paquet inexistant) → `InstalledInvalid` cause runtime, INSTALL-001 respecté (aucun code exécuté).
- **Transitions identiques** : le même scénario de cycle de vie passe en in-process ET en subprocess sans adaptation du LifecycleManager (test paramétré par mode).
- **rlimits** : un plugin subprocess dépassant une limite (mémoire simulée) est tué et détecté comme exit ; documenter les plateformes non couvertes.
- **Échecs à couvrir** : jeton invalide au spawn (refus, RT-003) ; timeout RPC → terminaison forcée (16 §5) ; dossier supprimé pendant l'activité → arrêt rapide, `UninstalledData` (08 §8).

## 9. Critères d'acceptation

1. `IRuntimeManager` implémente spawn/terminate/status et n'exerce aucune autre responsabilité.
2. Le venv est créé à l'installation, idempotent, rejouable, échec explicite ; jamais d'écriture hors `.orbit/`.
3. Un plugin `runtime.mode: subprocess` fonctionne de bout en bout avec les mêmes transitions et le même contrat qu'en in-process.
4. Un crash de plugin subprocess est confiné (le Core survit et le journalise) — démontré par test.
5. L'arrêt gracieux (grâce) puis forcé (process group) ne laisse ni zombie ni orphelin.
6. Les rlimits applicables sont posées au spawn et documentées par plateforme ; les absences sont déclarées (ARCH-007).
7. La détection d'exit publie un incident structuré sur l'EventBus.
8. Aucune documentation ni fichier hors périmètre modifié.

## 10. Validation humaine

Le compte rendu doit contenir : statut proposé, résumé, fichiers créés/modifiés (retouches de 02-04/02-05 justifiées), tests et résultats (crash confiné, arrêt forcé, venv idempotent), critères validés avec preuve, limites par plateforme, risques, décisions à arbitrer.

- **VALIDATED** : subprocess complet de bout en bout, confinement démontré, arrêts vérifiés.
- **PARTIAL** : par exemple rlimits partielles selon la plateforme — restes listés avec justification.
- **BLOCKED** : prérequis manquant ou incompatibilité de plateforme non résoluble.

**Vibe s'arrête ici et attend la validation humaine ; aucun prompt ultérieur ne doit être exécuté sans elle.**

## 11. Ne pas modifier

- `documentation/` (intégralement) ; `prompts/` (hors rapports produits) ; les décisions VALIDATED.
- Le Host Agent et le protocole (03-04), sauf correction justifiée dans le compte rendu.
- Le plugin `hello-world` livré en 03-03 (fixture subprocess distincte).
- Le HealthMonitor et les politiques de redémarrage automatique (phase 10) : livrer la détection, pas les politiques.

## 12. Livrables et points de vigilance

- Livrables : les fichiers et composants décrits en section 7, créés ou modifiés
  lors de cette étape, avec leurs tests associés ; la liste exacte figure dans
  le compte rendu (fichiers créés / modifiés / supprimés).

- Ne jamais démarrer un plugin subprocess sans venv cohérent vérifié (09 §5) : un venv manquant doit donner un `InstalledInvalid` clair, pas un spawn qui échoue mystérieusement.
- Le process group est indispensable pour tuer les enfants du plugin (ex. un plugin qui spawn des workers) : tester ce cas explicitement, sinon des orphelins survivront au Stop.
- La grâce du Stop : fermer stdin AVANT de forcer, sinon le Host Agent ne termine jamais proprement (09 §4, séquence de fin).
- Éviter toute dépendance à des fonctionnalités Linux-only sans repli documenté (rlimits via cgroups) : la vertical slice doit rester exécutable sur l'environnement de développement cible.
- La latence IPC (~ms, 09 §1) est normale : ne pas l'optimiser prématurément, mais s'assurer qu'aucun test ne repose sur des délais inférieurs au budget IPC.
