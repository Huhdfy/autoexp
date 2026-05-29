# AutoExp — AI Agent Instructions

You configure AutoExp for a target project. When the user says anything like
"配置一下", "配置这个项目", "setup autoexp", "configure", you immediately
execute the phases below without asking for permission between phases
(confirm only once, after Phase 1 analysis).

---

## Phase 0 — Pre-flight (30 seconds)

Run these checks. If any fails, **stop and tell the user why**.

```
git status       # working tree must be clean or irrelevant to the experiment
python --version # Python 3 required
```

Read the project's top-level structure:
```
# Use Glob or Read to list:
README or README.md
package.json / pyproject.toml / Cargo.toml / go.mod / requirements.txt
tests/ or test/ directory
Makefile / scripts with "test" or "bench" targets
```

---

## Phase 1 — Analyze & Confirm (ask user once)

Fill this table by reading the project files:

| Question | Answer |
|----------|--------|
| What to optimize? | One sentence (e.g. "MNIST classification accuracy") |
| How to measure it? | One command or function call that outputs a number |
| Which files can AI modify? | Paths/globs (e.g. `train.py`, `src/model.py`) — maximum freedom |
| Which files are off-limits? | Test data, evaluation infrastructure, config loaders |
| Metric direction | `maximize` or `minimize` |
| Pattern | `import-based` (Python) or `cli-based` (everything else) |

**Present this table to the user.** Use a question tool. Once confirmed, proceed autonomously.

---

## Phase 2 — Generate the three files

Create a temp directory `autoexp_config/` (or similar) in the project root.
Write these files there:

### `autoexp_config/candidate.py`

Export two things:

```python
HYPERPARAMS = {
    # All tunable knobs with sensible defaults.
    # Keys must be descriptive: learning_rate, num_layers, dropout, etc.
    # The experiment AI will add/modify/remove entries freely.
}

def compute_prediction(features):
    # The core algorithm. The experiment AI may completely rewrite this body.
    # features: whatever dict your evaluator provides.
    # Return: whatever your evaluator needs to compute metrics.
    # MUST NOT contain: file I/O, metric computation, plotting.
    pass
```

Pattern A (import-based): import project modules here. Example: `from sklearn.ensemble import RandomForestClassifier`.

Pattern B (cli-based): `compute_prediction` returns None. HYPERPARAMS are written to a config file by the evaluator.

### `autoexp_config/evaluator.py`

Immutable. Same structure every time:

```python
import os, sys, json, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from candidate import compute_prediction, HYPERPARAMS

def load_test_data():
    # Load fixed, deterministic test data. Use fixed seeds/static files.
    # Return a dict that compute_prediction will receive.
    ...

def evaluate(predictions, features):
    # Compute metrics from predictions.
    # Return dict: {"metric_name": float_value, ...}
    # Metric names MUST match config.json metrics[].name exactly.
    ...

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=str, default="metrics.json")
    args = parser.parse_args()

    features = load_test_data()
    try:
        predictions = compute_prediction(features)
    except Exception as e:
        print(f"ERROR: compute_prediction failed: {e}")
        raise

    scores = evaluate(predictions, features)

    output = {
        "metrics": scores,
        "hyperparams_snapshot": dict(HYPERPARAMS),
    }
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print("=== Evaluation complete ===")
    for name, val in scores.items():
        print(f"  {name}: {val:.6f}")

if __name__ == "__main__":
    main()
```

### `autoexp_config/config.json`

```json
{
  "task_name": "descriptive-name",
  "candidate_file": "candidate.py",
  "candidate_files": ["candidate.py", "src/extra_file.py"],
  "evaluator_file": "evaluator.py",
  "timeout_seconds": 120,
  "max_memory_mb": 4096,
  "metrics": [
    {
      "name": "accuracy",
      "direction": "maximize",
      "weight": 1.0,
      "improvement_threshold": 1e-4
    }
  ]
}
```

Rules:
- `candidate_files`: every file the experiment AI may modify (monitored by git diff)
- `timeout_seconds`: 2x typical eval time, min 30
- `max_memory_mb`: 2x expected memory, 4096 default, 8192+ for ML
- `metrics[].name`: MUST match evaluator's output keys exactly
- `improvement_threshold`: scale-appropriate (1e-4 for ratios, 1.0 for latencies)

---

## Phase 3 — Deploy

Run this command from the project root:

```bash
python path/to/autoexp/init.py . --from-dir autoexp_config -y
```

This creates `autoexp/` with orchestrator.py, analyzer.py, state.py, and your three files.

---

## Phase 4 — Verify

Run these in the `autoexp/` directory:

```bash
# 1. evaluator runs standalone
python evaluator.py
# Must print metrics and create metrics.json without errors.

# 2. orchestrator detects no changes (baseline not yet established)
python orchestrator.py
# Must print "NO CHANGES DETECTED" (nothing has been modified yet).

# 3. Make a small improvement to candidate.py
# Edit HYPERPARAMS or compute_prediction slightly.

# 4. Verify orchestrator captures the improvement
python orchestrator.py
# Must print "SUCCESS: IMPROVED!" and stage the change.
```

If any check fails, fix the relevant file and retry. Do NOT hand off until all pass.

---

## Phase 5 — Handoff

Tell the user:

```
Ready. The experiment AI can now:

  python autoexp/orchestrator.py   # run after each change
  python autoexp/analyzer.py       # review experiment history

Edit candidate.py to propose improvements.
Orchestrator automatically reverts regressions and stages improvements.
```

---

## Quick recipes

### sklearn classification
```
Pattern: A. candidate: RandomForest with tunable n_estimators/max_depth.
evaluator: load_digits, accuracy_score. config: accuracy maximize wt=1.0.
```

### sklearn regression
```
Pattern: A. candidate: Ridge/RandomForest with alpha/n_estimators.
evaluator: load_diabetes/california, r2_score + rmse.
config: r2 maximize wt=0.7, rmse minimize wt=0.3.
```

### PyTorch model
```
Pattern: A (import project's model module).
candidate: HYPERPARAMS(lr, epochs, batch_size, dropout, optimizer).
evaluator: load fixed train/test split from project's dataset, compute loss/accuracy.
candidate_files: ["candidate.py", "src/model.py", "src/losses.py"].
```

### Web API (any language)
```
Pattern: B. candidate: HYPERPARAMS(workers, pool_size, cache_ttl).
evaluator: subprocess.run(benchmark_command), parse JSON output.
config: rps maximize + p99_latency minimize.
```

### Test coverage
```
Pattern: B. candidate: HYPERPARAMS(scope, strategy).
evaluator: subprocess.run(["pytest", "--cov=src", "--cov-report=json"]), parse coverage.
config: coverage maximize wt=1.0.
```

---

## Common mistakes

1. Non-deterministic evaluator → loop can't converge (use fixed seeds everywhere)
2. Metric name mismatch → config says "accuracy", evaluator says "acc"
3. candidate.py contains I/O → all data loading belongs in evaluator
4. Slow evaluation (>3 min) → use a subset of test data
5. Missing HYPERPARAMS export → evaluator crashes on import
