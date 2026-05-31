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

Immutable. Same structure every time.

注：AI 不可修改此文件。但 evaluator 可以从项目导入模块做只读使用（数据加载、指标计算等），只要导入的文件不在 candidate_files 列表中。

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
  cat autoexp/agent_prompt.md      # creativity reference

Read Phase 6 for the full exploration strategy.
Edit candidate.py (or files in candidate_files) to propose improvements.
Orchestrator automatically reverts regressions and stages improvements.
```
```

---

## Phase 6 — Exploration Strategy (持续生效)

Phase 5 之后的实验探索阶段，本文档持续指导 AI 智能体的行为。

### 实验循环

```
LOOP FOREVER:

  1. [上下⽂] 阅读 orchestrator.py 输出的"实验态势"块（含最佳成绩、已探索空间、排除方向）
  2. [假设] 提出一个可验证的假设（参考下方创新层次确定改动级别）
  3. [改动] 修改 candidate.py（或 candidate_files 中的文件）
  4. [评估] python orchestrator.py
  5. [反思] 阅读 orchestrator 的反思提示，根据结果决策
  6. [提交] SUCCESS → 按规范 git commit；其他 → 换方向继续
```

### 运行纪律

- 每轮实验输出后**立即**进入下一轮，不要停下来讨论方案、等待人工确认或输出中途汇报
- 以下理由**不构成停止条件**：分数进入平台期、暂时找不到更好方向、已经超过之前最高分
- 禁止主动向用户请求反馈、确认或下一步方向
- 唯一的停止条件：`state.json` 中 `total_runs >= max_rounds`（预算耗尽）或用户手动干预

### 实验预算

- 预算定义在 `state.json` 的 `max_rounds` 字段（默认 100 轮）
- orchestrator 每轮启动时打印 `第 X / Y 轮` 进度条
- 剩余 ≤5 轮时标注 ⚠ 预算即将耗尽
- 预算耗尽后打印停止信号，运行 `python autoexp/analyzer.py` 查看完整实验报告
- 若需调整预算：编辑 `state.json` 中 `max_rounds` 的值

### 简化阶段

每当 orchestrator 输出 SUCCESS 后：

1. 先按规范 git commit
2. **进入简化阶段**：审视 candidate.py 及 candidate_files 中的所有文件
3. 删除对本轮提升无贡献的代码（冗余分支、无效状态、过度参数化、未使用的辅助逻辑）
4. 再次运行 `python orchestrator.py`，验证简化前后指标不掉分
5. 重复步骤 3-4，直到代码不能再压缩
6. 然后继续下一轮实验

只增长不压缩的代码库最终会变成不可维护的屎山——简化阶段是防止熵增的关键。

### 模型/权重持久化

如果 `compute_prediction` 返回了训练后的模型对象（如 PyTorch/sklearn 模型）：

- orchestrator 和 evaluator **不会**自动保存模型权重到磁盘
- 需要在 evaluator.py 或 candidate.py 中显式调用 `torch.save()` / `joblib.dump()` / `pickle.dump()`
- 推荐做法：在 evaluator 的 `main()` 中，拿到 predictions 之后保存模型：
  ```python
  if "model" in predictions:
      import torch
      torch.save(predictions["model"].state_dict(), "best_model.pth")
  ```
- 或者在 candidate.py 的 `compute_prediction()` 内部自行保存

### Phase 0-5 检查点

如果在探索过程中发现任何 Phase 0-5 的问题（如 candidate.py 接口不匹配、evaluator 不收敛），及时告知用户。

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

### Large project (multi-file exploration)
```
Pattern: C (混合型). candidate.py 只做路由入口，真正的创新在 candidate_files 中的项目文件里。

candidate.py:
  from src.model import build_model, HYPERPARAMS as MODEL_HP
  HYPERPARAMS = {**MODEL_HP, "lr": 0.001}
  def compute_prediction(features):
      model = build_model(features, HYPERPARAMS)
      return model(features)

config.json:
  candidate_files: ["candidate.py", "src/model.py", "src/losses.py", "src/data.py"]

AI 可以在 src/model.py 中重构模型、在 src/losses.py 中新增损失函数、
在 src/data.py 中改造预处理管线。orchestrator 对所有 listed 文件统一
做 git diff 检测、git checkout 回滚、git add 暂存。
```

---

## Common mistakes

1. Non-deterministic evaluator → loop can't converge (use fixed seeds everywhere)
2. Metric name mismatch → config says "accuracy", evaluator says "acc"
3. candidate.py contains I/O → all data loading belongs in evaluator
4. Slow evaluation (>3 min) → use a subset of test data
5. Missing HYPERPARAMS export → evaluator crashes on import
