"""
AutoExp Candidate File (AI 探索区)
==================================
这个文件是 AI 智能体可以自由修改和优化的主战场。
您可以修改超参数、自定义数学函数或重写核心逻辑，以最大化 evaluator.py 计算的指标。

请遵循以下规范：
1. 保持基础接口契约不变。
2. 保持 compute_prediction 函数名和签名不变。
"""

# ═══════════════════════════════════════════════════════════════════
# EXPERIMENT NOTES — 每轮更新此区域，记录实验意图与结果
# ═══════════════════════════════════════════════════════════════════
# [当前假设]
# [预期变化]
# [上次结果]
# [排雷] 不要尝试的方向
# ═══════════════════════════════════════════════════════════════════

# --- AI 可调超参数 ---
HYPERPARAMS = {
    "x": 0.0,
    "y": 0.0,
    "mode": "standard"
}

def compute_prediction(input_val):
    """
    待优化的预测核心逻辑。
    AI 智能体可以自由重构此逻辑以优化最终得分！
    """
    x = HYPERPARAMS["x"]
    y = HYPERPARAMS["y"]
    mode = HYPERPARAMS["mode"]
    
    base_val = input_val * x + y
    
    if mode == "precise":
        return base_val * 1.05
    elif mode == "aggressive":
        return base_val * 1.2
    
    return base_val
