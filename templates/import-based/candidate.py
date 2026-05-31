"""
Candidate File — Import-Based Pattern (AI 可修改的主战场)
========================================================
适用于：Python 项目，核心算法逻辑可以被 import 调用

AI 智能体可以自由修改：
1. HYPERPARAMS 字典（增删改键值对）
2. 核心函数的实现逻辑

必须保留以下接口契约：
- HYPERPARAMS 变量名不变
- 核心函数签名不变（此处为 compute_prediction，可按需改名）
- 不要在 candidate.py 中引入文件 I/O、绘图、评估逻辑
"""

# ═══════════════════════════════════════════════════════════════════
# EXPERIMENT NOTES — 每轮更新此区域，记录实验意图与结果
# ═══════════════════════════════════════════════════════════════════
# [当前假设]
# [预期变化]
# [上次结果]
# [排雷] 不要尝试的方向
# ═══════════════════════════════════════════════════════════════════

# ============================================================
# 超参：AI 可以增删改这里的所有键值对
# ============================================================
HYPERPARAMS = {
    "learning_rate": 0.001,
    "batch_size": 32,
    "epochs": 10,
    "dropout": 0.1,
}

# ============================================================
# 核心函数：AI 可以完全重写这里的逻辑
# 输入/输出格式由你的 evaluator.py 约定
# ============================================================
def compute_prediction(features):
    """
    features: dict，包含你的评估所需的输入数据

    返回值由 evaluator.py 定义，可以是：
    - 预测结果 (list/numpy array)
    - 模型对象
    - 字典
    - 任意自定义对象
    """
    # ─── 从 features 中取出数据（evaluator 负责准备）───
    X_train = features["X_train"]
    y_train = features["y_train"]
    X_test  = features["X_test"]

    # ─── 用 HYPERPARAMS 构建/训练模型 ───
    from sklearn.ensemble import RandomForestClassifier

    model = RandomForestClassifier(
        n_estimators=HYPERPARAMS.get("n_estimators", 100),
        max_depth=HYPERPARAMS.get("max_depth", 5),
        min_samples_split=HYPERPARAMS.get("min_samples_split", 2),
    )
    model.fit(X_train, y_train)

    # ─── 返回评估需要的结果 ───
    return {
        "predictions": model.predict(X_test),
        "model": model,
    }
