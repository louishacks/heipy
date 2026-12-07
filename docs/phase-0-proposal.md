# Phase 0 — Analyse, architecture minimale, risques et plan

Statut : proposition à valider · 2026-12-06 · **Nom retenu : Peritus** (paquet `peritus`, ex-« Apertus Skills ») · Base factuelle : [ecosystem-review.md](ecosystem-review.md)

## 1. Analyse en bref

1. **L'hypothèse est testable et le terrain s'y prête.** Apertus 1.5 70B fait 70,1 sur BFCL v3 (single-turn),
   au niveau de Llama 3.3 70B ; le 8B est nettement plus faible (61,2, faible sur les appels parallèles). Le
   tool calling est indisponible en mode « thinking ». Un runtime qui n'exige pas de function calling natif
   a donc un vrai intérêt, et le 8B est un bon cobaye « modèle faible ».
2. **Le standard SKILL.md est minimal** (name, description, license, compatibility, metadata string→string,
   allowed-tools expérimental). Il ne couvre ni entrées typées, ni permissions, ni workflows. Les Workflow
   Skills sont un vrai manque dans l'écosystème, donc une contribution possible, à condition de rester petit.
3. **Le manifeste proposé dans le brief entre en conflit avec le standard** : `name` doit être le slug et égal
   au nom du dossier ; `languages`, `permissions` et `workflow` ne peuvent pas aller dans `metadata`.
4. **Infomaniak est compatible OpenAI** et annonce `json_schema` et `tools` « selon le modèle ». Le support réel
   pour Apertus n'est documenté nulle part : il faut le mesurer avec un script de sonde.
5. **Les serveurs MCP suisses existent** (portfolio malkreide : BFS, BNS, etc. ; mcp-swiss pour transport et
   météo), tous MIT mais en 0.x, mono-mainteneur, avec des schémas susceptibles de changer.
6. **Licences des données** : BFS = usage libre, source obligatoire, **usage commercial soumis à autorisation**.
   OK pour un projet de recherche open source, à surveiller pour tout service hébergé commercial.

## 2. Architecture minimale recommandée

### 2.1 Principe directeur

Un seul paquet Python, `peritus`, avec quatre modules réels au départ : `skills` (chargement et
validation), `tools` (registre et primitives), `workflow` (exécuteur séquentiel), `models` (adaptateurs).
Le traçage est un objet passé partout, pas un sous-système. Pas de `routing/` ni d'`api/` avant les phases 3 et 6.

```
peritus/
├── README.md  LICENSE  CLAUDE.md  ROADMAP.md  pyproject.toml  .env.example
├── src/peritus/
│   ├── runtime.py        # Runtime.from_env(), run_skill(), run()
│   ├── skills.py         # découverte + parsing SKILL.md + skill.yaml
│   ├── workflow.py       # exécuteur séquentiel, références ${step.output}
│   ├── trace.py          # RunTrace, StepTrace, filtrage des secrets
│   ├── models/           # base.py, openai_compat.py, mock.py
│   ├── tools/            # registry.py + primitives/ (finance, stats, data, charts)
│   ├── sources/          # adaptateurs de données (bfs.py, snb.py) + Provenance
│   └── cli.py
├── skills/               # skills de premier niveau (approuvées)
├── benchmarks/           # Phase 5
├── tests/
└── docs/
```

Changement par rapport au brief : `src/peritus` à la racine au lieu de `packages/runtime/…`. Un
monorepo multi-paquets ne se justifie qu'à l'arrivée de l'API et du frontend (Phase 6), où l'on ajoutera
`apps/api` et `apps/web`.

### 2.2 Format d'une Skill (compatible standard)

```
skills/financial-calculator/
├── SKILL.md         # obligatoire, 100 % conforme au standard
├── skill.yaml       # optionnel : extension runtime (inputs, outputs, permissions, workflow)
├── references/      # optionnel
└── tests/           # optionnel : cas d'exemple
```

`SKILL.md` :

```yaml
---
name: financial-calculator
description: Deterministic financial calculations (compound interest, inflation, present/future value, growth rates). Use when a question needs an exact financial figure.
license: Apache-2.0
metadata:
  title: Financial Calculator
  version: "0.1.0"
  category: finance
  level: workflow
---
(instructions pour le modèle)
```

`skill.yaml` (extension, ignorée par les autres outils) :

```yaml
inputs: schemas/input.json      # ou schéma inline
outputs: schemas/output.json
languages: [en, fr, de, it]
permissions: { network: false }
tools: [finance.compound_interest, finance.future_value]
workflow:
  - id: compute
    tool: finance.compound_interest
    input:
      principal: "${inputs.principal}"
      rate: "${inputs.annual_rate}"
      years: "${inputs.years}"
  - id: check
    validate: { schema: outputs }
  - id: explain
    llm: { prompt: explain.md, context: [compute] }
    optional: true                 # échec → on renvoie quand même le résultat déterministe
```

Trois niveaux, sans configuration superflue :

- **Knowledge Skill** = `SKILL.md` seul (fonctionne aussi dans Claude Code, Codex, Gemini CLI…).
- **Tool Skill** = + `skill.yaml` avec `tools`.
- **Workflow Skill** = + `workflow` dans le même `skill.yaml` (un seul fichier d'extension au lieu de
  `skill.yaml` + `workflow.yaml`).

### 2.3 Outils

- Les outils sont des fonctions Python **définies dans le paquet** et enregistrées par décorateur, avec
  identifiant, description, modèles Pydantic d'entrée/sortie et permissions.
- **Pas de code Python propre à une Skill dans le MVP.** Une Skill ne fait que *référencer* des outils
  enregistrés. C'est plus sûr (aucun code tiers exécuté) et cela force la réutilisation des primitives.
- Les outils MCP et REST deviennent des types d'outils en Phase 4, derrière la même interface.

### 2.4 Adaptateur de modèle

- Une interface `ModelAdapter` : `generate()` et `generate_structured(schema)`.
- **Une seule implémentation réelle, `OpenAICompatAdapter`** (httpx), qui couvre Infomaniak, Public AI,
  le routeur HF, vLLM local et les modèles frontier. Infomaniak n'est qu'un préréglage de configuration.
- `generate_structured` : essaie `response_format=json_schema` si la capacité est déclarée, sinon JSON en
  prompt → parsing → validation Pydantic → jusqu'à N corrections → erreur explicite.
- Capacités (`json_schema`, `tools`) déclarées dans la config du modèle et **mesurées** par une commande
  `peritus probe`, jamais supposées.
- `MockAdapter` pour les tests, déterministe.
- Usage, latence et coût estimé (tarifs en config) enregistrés dans la trace.

### 2.5 Workflow

Séquentiel uniquement ; types d'étape `tool`, `llm`, `validate` ; références `${inputs.x}` et
`${step.output.y}` résolues par un petit résolveur (pas d'eval, pas d'expressions) ; timeout et retries
bornés par étape ; arrêt à la première erreur sauf étape `optional`. Si une seule étape `llm` échoue, le
résultat déterministe est quand même renvoyé.

### 2.6 Résultat et trace

`RunResult { status, data, answer, sources[], trace }`, avec chaque valeur étiquetée `retrieved`,
`computed` ou `generated`. Chaque `Source` porte URL, institution, id de dataset, date de récupération,
période, unités et licence. Trace JSON par exécution, secrets masqués.

### 2.7 Données suisses

Décision : **utiliser directement les serveurs MCP existants** (`swiss-statistics-mcp`, `swiss-snb-mcp`) via
un client MCP, comme type d'outil du registre. Pour la reproductibilité : version de chaque serveur épinglée,
réponses enregistrées (fixtures) pour les tests et le benchmark, date de récupération dans la provenance.
Un adaptateur direct (PxWeb BFS, portail BNS) n'est ajouté que si une série nécessaire n'est pas couverte.

### 2.8 Benchmark (Phase 5)

Démarrer avec un runner maison minimal (JSONL de tâches → exécution par configuration → évaluateurs
déterministes → résultats JSON/CSV versionnés). Réévaluer Inspect AI (MIT) si le runner maison dépasse
quelques centaines de lignes.

## 3. Risques

| # | Risque | Impact | Mitigation |
|---|---|---|---|
| R1 | Apertus ne supporte pas `json_schema` chez Infomaniak | sorties structurées fragiles | chemin de repli parse+valide+corrige ; sonde dès la Phase 3 ; Public AI / vLLM local en alternative |
| R2 | Seul le 70B est servi chez Infomaniak | pas de test « modèle faible » via Infomaniak | 8B via Public AI, HF ou local |
| R3 | Licence Apertus / AUP pas claire | communication, éventuelles obligations | lire la licence sur HF avant publication ; ne jamais redistribuer les poids |
| R4 | Licence des données BFS/BNS (usage commercial sur autorisation) | limite un service hébergé commercial | métadonnées de licence partout ; pas de redistribution en masse ; vérifier avant toute offre payante |
| R5 | API publiques qui changent ou tombent | benchmarks non reproductibles | réponses enregistrées, ids de séries épinglés, date de récupération |
| R6 | Fuite des réponses du benchmark dans les Skills | résultats biaisés | séparer tâches dev/éval, revue, dataset versionné |
| R7 | Comparaison inéquitable avec les modèles frontier | conclusions contestables | mêmes tâches, mêmes ressources, paramètres d'inférence publiés, résultats négatifs publiés |
| R8 | Nom « Apertus Skills » perçu comme officiel | réputation, marque | avertissement clair ; décision sur le nom avant release publique |
| R9 | Coût des runs frontier et Apertus | budget | tarifs en config, budget par expérience, cache des réponses |
| R10 | Sur-ingénierie du DSL de workflow | maintenance | séquentiel seulement ; nouvelle fonctionnalité uniquement si une Skill réelle la demande |
| R11 | Injection de prompt via les données externes | sorties manipulées | les données passent au modèle comme contexte délimité, jamais comme instructions ; le modèle ne choisit pas les outils dans les workflows |

## 4. Plan d'implémentation

**Phase 1 — Core runtime (≈ 1 à 2 semaines de travail solo)**
1. Init repo : `pyproject.toml` (uv, ruff, pytest), Apache-2.0, CLAUDE.md, ROADMAP.md, CI GitHub Actions.
2. `skills.py` : parsing SKILL.md conforme au standard (règles de `skills-ref` reprises en tests) + `skill.yaml`.
3. `tools/registry.py` : décorateur, schémas Pydantic, permissions.
4. `workflow.py` : exécuteur séquentiel, résolveur de références, timeouts, retries.
5. `trace.py` + `RunResult` + provenance.
6. `models/mock.py`, CLI `list | inspect | validate | run`.
7. Tests unitaires de chaque élément.

**Phase 2 — Vertical slice : Financial Calculator**
Primitives finance (numpy-financial), Skill complète, sortie déterministe sans LLM, étape `explain`
optionnelle avec le Mock, tests de bout en bout, exemple CLI. Critère de sortie : `peritus run
financial-calculator --input examples/compound-interest.json` donne un résultat exact, tracé et testé.

**Phase 3 — Intégration modèle**
`OpenAICompatAdapter`, commande `probe` (models, json_schema, tools, latence), tests réels sur Apertus 70B
(Infomaniak) et 8B (Public AI ou local), routage automatique (choix parmi les candidats + extraction des
paramètres en sortie structurée + clarification), documentation des limites mesurées.

**Phases 4 à 7** : comme dans le brief (4 Skills restantes, benchmark, API + Playground, release), avec le
client MCP (serveurs suisses épinglés) en Phase 4.

## 5. Décisions (validées par Louis le 2026-12-07)

1. ✅ **Format de Skill** : SKILL.md conforme (slug dans `name`, titre/version/catégorie dans `metadata`) + un
   seul fichier d'extension `skill.yaml` contenant aussi le workflow.
2. ✅ **Pas de code Python propre aux Skills dans le MVP** : uniquement des outils enregistrés dans le paquet.
3. ✅ **Un seul adaptateur OpenAI-compatible** (Infomaniak = préréglage) + Mock.
4. ✅ **Données suisses : MCP en direct.** Les Skills 4 et 5 appellent `swiss-statistics-mcp` et `swiss-snb-mcp`
   via le client MCP, versions épinglées, réponses enregistrées pour rejouer le benchmark. Adaptateur direct
   seulement si un serveur ne couvre pas une série nécessaire.
5. ✅ **Structure du repo** simplifiée (`src/peritus`, monorepo seulement en Phase 6).
6. ✅ **Benchmark** : runner maison minimal d'abord, Inspect AI réévalué plus tard.
7. ⏳ **Accès inférence** : compte Infomaniak (product id + token) et budget ; source pour le 8B. Nécessaire en Phase 3.
8. ⏳ **Modèle frontier de comparaison** et budget. Nécessaire en Phase 5.
9. ✅ **Nom du projet : Peritus**. Reste à vérifier GitHub, domaines et Swissreg ; contact éventuel avec Swiss AI / Public AI avant publication.
10. ✅ **Repo GitHub** : créé maintenant, privé.
11. ✅ **Licence** : Apache-2.0.
12. ✅ **Langue de la documentation du repo** : anglais ; discussion de travail en français.
