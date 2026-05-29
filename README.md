# AutoExp

Autonomous experiment iteration framework. An AI agent edits your code → the framework evaluates in a sandbox → automatically keeps improvements or reverts regressions → logs everything.

## Quick start

```bash
# 1. Deploy the framework into your project
python autoexp/init.py /path/to/your/project -m A -y

# 2. Edit candidate.py, evaluator.py, config.json to match your project

# 3. Run
python autoexp/orchestrator.py
```

Or let the AI do it for you:

```
User: "为这个项目配置 AutoExp"
AI:  reads project → generates files → deploys → verifies → ready
```

## Architecture

```
                ┌──────────────┐
   AI edits →  │ candidate.py │  the "battlefield" — AI rewrites hyperparams & algorithms
                └──────┬───────┘
                       │ import
                ┌──────▼───────┐
  sandbox →     │ evaluator.py │  the "referee" — immutable, deterministic, computes metrics
                └──────┬───────┘
                       │ metrics.json
                ┌──────▼──────────────┐
                │   orchestrator.py   │  the "gatekeeper"
                │                     │
                │  git diff detection │
                │  subprocess sandbox │
                │  timeout/OOM kill   │
                │  weighted decision  │
                │  git revert / stage │
                │  → results.tsv      │
                │  → state.json       │
                └─────────────────────┘
                               ↑
                ┌──────────────┴──────┐
                │    analyzer.py      │  experiment history & metrics evolution
                │    state.py         │  persistent knowledge base (auto-generated)
                └─────────────────────┘
```

## User flow

| Step | Human | AI Agent |
|------|-------|----------|
| Setup | Tells AI "configure this project" | Reads project, generates config, deploys |
| Iterate | — | Modifies candidate, runs orchestrator, commits if improved |
| Review | `python analyzer.py` | — |

## AI agent flow

```
modify candidate.py
  → python orchestrator.py
    → [SUCCESS] improved → auto git add → AI commits
    → [REGRESSION] worse → auto git checkout (revert)
    → [CRASH/TIMEOUT/OOM] → auto revert + state tracking
  → python analyzer.py (review progress)
  → repeat
```

Each run:
- **Pre-run**: injected context packet (best values, param space, excluded directions, convergence status)
- **Post-run**: structured reflection prompts (attribution, exclusion, next direction)

## Project structure

```
autoexp/
├── orchestrator.py      # gatekeeper: sandbox, decision, git ops (do not edit)
├── analyzer.py          # reporter: experiment history & metrics evolution (do not edit)
├── state.py             # knowledge base: auto-derived from results.tsv (do not edit)
├── init.py              # deployer: setup framework in new projects
├── program.md           # AI agent's standard operating procedure
│
├── candidate.py         # YOUR CODE — AI rewrites this freely
├── evaluator.py         # YOUR CODE — immutable scoring script
├── config.json          # YOUR CONFIG — metrics, timeout, candidate_files
│
├── results.tsv          # auto-generated: per-round experiment log
├── state.json           # auto-generated: persistent experiment state
│
├── templates/           # boilerplate for init.py interactive mode
└── docs/                # integration guide with real-world examples
```

## Config fields

```json
{
  "candidate_files": ["candidate.py", "src/model.py"],   // AI-editable files
  "evaluator_file": "evaluator.py",                       // immutable
  "timeout_seconds": 120,
  "max_memory_mb": 4096,
  "metrics": [
    {"name": "accuracy", "direction": "maximize", "weight": 0.7, "improvement_threshold": 1e-4},
    {"name": "latency_ms", "direction": "minimize", "weight": 0.3, "improvement_threshold": 0.5}
  ]
}
```

- `candidate_files`: every file the AI may modify. Uses `git diff` + `git checkout` + `git add`.
- `metrics[].name`: **must** match the keys in evaluator's output dict exactly.
- `improvement_threshold`: scale-appropriate (1e-4 for ratios, 1.0 for latencies, 0.01 for %).

## Two integration patterns

| Pattern | When | Candidate | Evaluator |
|---------|------|-----------|-----------|
| Import-based | Python, logic can be imported | Export `HYPERPARAMS` + `compute_prediction()` | `from candidate import ...`, runs in-process |
| CLI-based | Non-Python or CLI-driven | Export `HYPERPARAMS` (config only) | `subprocess.run(cmd)`, parses stdout |

## Prerequisites

- Git
- Python 3
- A quantifiable goal (accuracy, latency, coverage, loss, etc.)
- Test data that can run on a single machine
