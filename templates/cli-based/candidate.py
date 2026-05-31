"""
Candidate File — CLI-Based Pattern (AI 可修改的配置文件)
=========================================================
适用于：非 Python 项目，或核心逻辑通过命令行调用

AI 智能体只需要修改 HYPERPARAMS 字典。
compute_prediction 大概率不会被调用——evaluator 自己跑 CLI。
"""

# ═══════════════════════════════════════════════════════════════════
# EXPERIMENT NOTES — 每轮更新此区域，记录实验意图与结果
# ═══════════════════════════════════════════════════════════════════
# [当前假设]
# [预期变化]
# [上次结果]
# [排雷] 不要尝试的方向
# ═══════════════════════════════════════════════════════════════════

HYPERPARAMS = {
    # 这些值会被 evaluator.py 写入配置文件，供目标项目读取
    "connection_pool_size": 10,
    "cache_ttl_seconds": 300,
    "compression_level": 6,
    "worker_threads": 4,
}

def compute_prediction(placeholder=None):
    """CLI 模式下通常不需要这个函数，保留签名以兼容 evaluator 的 import。"""
    return None
