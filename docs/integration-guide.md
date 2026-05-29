# AutoExp 项目集成指南

## 核心理念

AutoExp 是一个**外壳框架**。你只需要填两样东西：

```
你的项目        autoexp 框架       AI 智能体
─────────      ────────────       ────────
candidate.py → evaluator.py  →  orchestrator.py → 判定提升/退步/崩溃
  (你写)         (你写)            (不改)           自动记录 + Git 回滚
```

**你永远不改的文件**：`orchestrator.py`（调度器）、`analyzer.py`（分析器）

**你需要为新项目替换的文件**：`candidate.py`（可优化代码）、`evaluator.py`（评分脚本）、`config.json`（指标配置）

---

## 三步集成流程

### Step 1: 写 candidate.py —— 定义"战场"

这是 AI 智能体唯一可以修改的文件。它必须**导出两个东西**：

```python
# candidate.py —— AI 的可编辑战场

# 1. HYPERPARAMS 字典：AI 可以增删改里面的键值对
HYPERPARAMS = {
    "learning_rate": 0.001,
    "batch_size": 32,
    "dropout": 0.1,
}

# 2. 核心函数：AI 可以重写这个函数的逻辑
def compute_prediction(input_data):
    ...
    return output
```

**关键契约**：`HYPERPARAMS` 和 `compute_prediction` 的名字必须保留，因为 `evaluator.py` 会 `from candidate import HYPERPARAMS, compute_prediction`。

---

### Step 2: 写 evaluator.py —— 定义"裁判"

`evaluator.py` 是**不可变的**（AI 不能改它）。它负责：

1. 导入 `candidate.py` 的 `HYPERPARAMS` 和核心函数
2. 用标准测试集运行评分
3. 输出 `metrics.json`

**输出格式（固定合同）**：

```json
{
  "metrics": {
    "accuracy": 95.3,
    "latency_ms": 12.5
  },
  "hyperparams_snapshot": {"learning_rate": 0.001, ...}
}
```

**骨架模板**：

```python
import sys, json, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from candidate import compute_prediction, HYPERPARAMS

def main():
    output_path = sys.argv[2] if len(sys.argv) > 2 else "metrics.json"

    # ========== 你的评分逻辑 ==========
    test_cases = load_your_test_data()
    results = [compute_prediction(x) for x in test_cases]
    score = evaluate(results, ground_truth)
    # =================================

    result = {
        "metrics": {
            "accuracy": score,
            # 可以有多个指标
        },
        "hyperparams_snapshot": dict(HYPERPARAMS)
    }
    with open(output_path, "w") as f:
        json.dump(result, f, indent=2)

if __name__ == "__main__":
    main()
```

---

### Step 3: 配 config.json —— 定义"规则"

```json
{
  "candidate_file": "candidate.py",
  "evaluator_file": "evaluator.py",
  "timeout_seconds": 120,
  "max_memory_mb": 4096,
  "metrics": [
    {
      "name": "accuracy",
      "direction": "maximize",
      "weight": 0.7,
      "improvement_threshold": 1e-4
    },
    {
      "name": "latency_ms",
      "direction": "minimize",
      "weight": 0.3,
      "improvement_threshold": 0.5
    }
  ]
}
```

**字段说明**：

| 字段 | 说明 |
|------|------|
| `candidate_file` | AI 修改的文件名 |
| `evaluator_file` | 评分脚本（不改） |
| `timeout_seconds` | 单次评估超时上限 |
| `max_memory_mb` | 子进程内存上限（需 psutil） |
| `metrics[].name` | 指标名 |
| `metrics[].direction` | `"maximize"` 或 `"minimize"` |
| `metrics[].weight` | 综合评分中的权重 |
| `metrics[].improvement_threshold` | 进步判定阈值（按指标量纲设） |

---

## 三种集成模式

根据你的项目类型，选择一种改造 `candidate.py` 和 `evaluator.py` 的方式：

### 模式 A：导入型（推荐用于 Python 项目）

> `candidate.py` 导出函数/配置 → 你的项目直接 `import` → `evaluator.py` 驱动测试

**适用**：你的项目也是 Python 项目，核心算法逻辑可以被 import 调用

**示例**：优化 scikit-learn 模型的超参数

`candidate.py`：
```python
HYPERPARAMS = {
    "n_estimators": 100,
    "max_depth": 5,
    "min_samples_split": 2,
}
from sklearn.ensemble import RandomForestClassifier

def compute_prediction(features):
    model = RandomForestClassifier(
        n_estimators=HYPERPARAMS["n_estimators"],
        max_depth=HYPERPARAMS["max_depth"],
        min_samples_split=HYPERPARAMS["min_samples_split"],
    )
    model.fit(features["X_train"], features["y_train"])
    return model.predict(features["X_test"])
```

`evaluator.py`：
```python
from candidate import compute_prediction, HYPERPARAMS
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score

def main():
    data = load_digits()
    X_train, X_test, y_train, y_test = train_test_split(
        data.data, data.target, test_size=0.3
    )
    features = {"X_train": X_train, "y_train": y_train, "X_test": X_test}
    preds = compute_prediction(features)
    acc = accuracy_score(y_test, preds)

    result = {
        "metrics": {"accuracy": acc},
        "hyperparams_snapshot": dict(HYPERPARAMS)
    }
    with open(output_path, "w") as f:
        json.dump(result, f, indent=2)
```

**优点**：AI 可以直接引用你项目里的类/函数，改动范围大
**注意**：`evaluator.py` 不能依赖 candidate.py 以外的项目代码做**评分逻辑**（但可以从项目导入模型/数据）

---

### 模式 B：CLI 型（适用于任意语言项目）

> `candidate.py` 是配置文件（JSON/YAML）→ `evaluator.py` 调你项目的命令行跑评分

**适用**：你的项目不是 Python，或者核心逻辑通过命令行调用

**示例**：优化一个 Node.js API 的响应时间

`candidate.py`：
```python
HYPERPARAMS = {
    "connection_pool_size": 10,
    "cache_ttl_seconds": 300,
    "compression_level": 6,
}
# 不需要 compute_prediction，evaluator 自己跑 CLI
```

`evaluator.py`：
```python
import subprocess, json

def main():
    hp = dict(HYPERPARAMS)

    # 把超参写成配置文件供目标项目读取
    with open("tuning_config.json", "w") as f:
        json.dump(hp, f)

    # 启动目标项目
    proc = subprocess.run(
        ["node", "server.js", "--config", "tuning_config.json",
         "--benchmark", "--duration", "10"],
        capture_output=True, text=True, timeout=30
    )

    # 解析输出
    output = json.loads(proc.stdout)
    result = {
        "metrics": {
            "requests_per_sec": output["rps"],
            "p99_latency_ms": output["p99"],
        },
        "hyperparams_snapshot": hp
    }
    with open(output_path, "w") as f:
        json.dump(result, f, indent=2)
```

**优点**：语言无关，只要你的项目有命令行接口就能用
**缺点**：AI 改 `candidate.py` 只能改数值（超参），不能改算法逻辑

---

### 模式 C（混合型）：项目文件直改 + autoexp 监控

> 直接把你的项目文件树当作 `candidate.py` → `evaluator.py` 跑项目测试

**适用**：你的项目很大，AI 需要在多个文件中修改，但通过一个测试命令验证

**示例**：优化一个微服务的测试覆盖率

```python
# candidate.py —— AI 可以改任何项目文件，candidate.py 只存状态
HYPERPARAMS = {
    "focus_area": "src/api/",
    "strategy": "boundary_testing",
}
def compute_prediction(placeholder):
    # evaluator 不调用这个，直接跑项目测试
    return None
```

```python
# evaluator.py —— 跑项目测试套件
import subprocess, json

def main():
    hp = dict(HYPERPARAMS)
    scope = hp.get("focus_area", "src/")

    # 跑测试（只跑 AI 指定的范围）
    proc = subprocess.run(
        ["pytest", scope, "--cov", scope, "--cov-report=json",
         "--timeout=60", "-q"],
        capture_output=True, text=True
    )

    import xml.etree.ElementTree as ET
    if os.path.exists("coverage.json"):
        with open("coverage.json") as f:
            cov = json.load(f)
        coverage = cov["totals"]["percent_covered"] / 100.0
    else:
        coverage = 0.0

    passed = " passed" in proc.stdout[-200:] if proc.stdout else False

    result = {
        "metrics": {
            "coverage": coverage,
            "tests_passed": 1.0 if passed else 0.0,
        },
        "hyperparams_snapshot": hp
    }
    with open(output_path, "w") as f:
        json.dump(result, f, indent=2)
```

**优点**：最灵活，适合大型项目的全面优化
**注意**：`candidate.py` 更像 AI 的"记事本"，真正的修改在项目文件中进行

---

## 真实案例：PGDiff（父目录 autoresearch/）

你的父目录 `autoresearch/` 就是模式 A（导入型）的实际应用：

```
autoresearch/
├── prepare.py       ← 不可变（模型加载 + 图像 I/O + 质量指标）
├── train.py         ← AI 可改（超参 + PartialGuidance 类 + 采样逻辑）
├── program.md       ← AI 智能体操作手册（流程、约束、创新建议）
├── analysis.py      ← 分析报告脚本
└── autoexp/         ← 你当前在做的事：把上面这套模式抽象成通用框架
```

PGDiff 案例中：
- `train.py` 对应候选文件，包含 `PartialGuidance` 类（扩散模型引导算法）、5 种任务的损失函数、超参
- `prepare.py` 对应基础设施：加载预训练扩散模型/超分网络/人脸识别网络、图像预处理
- `program.md` 给 AI 详细指令：约 12 次实验/小时，目标是最小化 `quality_score = avg_guidance_loss / avg_sharpness`
- AI 可以添加新损失项（LPIPS、GAN、频域损失）、改变引导策略、甚至新增任务类型

**关键教训**：
1. `candidate.py` 不只是存超参！PGDiff 的 train.py 给了 AI 完整的函数体可以重写
2. `evaluator.py` 可以 import 你项目的库（PyTorch、diffusion 模块）——只要是只读的
3. 给 AI 的建议要有层次：先改超参热身，再改损失函数，最后重构架构

---

## 快速启动检查清单

- [ ] 你的项目有一个**可量化的目标**（准确率、延迟、覆盖率、FID...）
- [ ] 你能写一个**不到 100 行的 evaluator.py** 来测量这个目标
- [ ] 你知道 AI 应该改**哪个文件**的**什么接口**
- [ ] 你的项目可以在一台机器上**独立运行**评估（不需要集群/手工操作）
- [ ] 你有**测试数据**（不需要每次跑评估都重新下载/准备）
- [ ] 你的 Git 仓库是干净的（autoexp 依赖 Git 做回滚）

全部勾上？把 `autoexp/` 整个目录拷到你的项目根目录，改 `candidate.py` 和 `evaluator.py`，运行：

```bash
python orchestrator.py
```
