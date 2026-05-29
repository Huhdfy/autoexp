"""
Evaluator — Import-Based Pattern (不可变评估器)
===============================================
这个文件对 AI 智能体来说是只读的。
负责：加载 candidate.py → 在测试集上运行 → 输出多指标评分

按你的项目需求修改 main() 中的评分逻辑。
"""

import os
import sys
import json
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from candidate import compute_prediction, HYPERPARAMS
except ImportError as e:
    print(f"FATAL: 无法导入 candidate.py: {e}")
    sys.exit(1)


def load_test_data():
    """
    加载/准备测试数据。
    返回 features 字典，传给 compute_prediction()。

    这里必须放"标准测试集"——每次评估都用同样的数据，
    保证不同实验之间可比。
    """
    from sklearn.datasets import load_digits
    from sklearn.model_selection import train_test_split

    data = load_digits()
    X_train, X_test, y_train, y_test = train_test_split(
        data.data, data.target, test_size=0.3, random_state=42
    )
    return {
        "X_train": X_train,
        "y_train": y_train,
        "X_test": X_test,
        "y_test": y_test,
    }


def evaluate(prediction_result, features):
    """
    计算所有指标。
    返回值：{"metric_name": float_value, ...}

    metrics 命名规则：
    - 用有意义的英文名：accuracy, mse, f1_score, latency_ms
    - orchestrator 的 config.json 中 metrics[].name 必须与这里一致
    """
    y_test = features["y_test"]
    preds = prediction_result["predictions"]

    from sklearn.metrics import accuracy_score

    accuracy = float(accuracy_score(y_test, preds))
    return {
        "accuracy": accuracy,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=str, default="metrics.json")
    args = parser.parse_args()

    output_path = args.output

    # 1. 加载测试数据（每次评估必须用同样的数据）
    features = load_test_data()

    # 2. 运行候选算法
    try:
        result = compute_prediction(features)
    except Exception as e:
        print(f"ERROR: compute_prediction 运行异常!")
        raise e

    # 3. 计算所有指标
    scores = evaluate(result, features)

    # 4. 输出 metrics.json（格式固定）
    output = {
        "metrics": scores,
        "hyperparams_snapshot": dict(HYPERPARAMS),
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"=== 评估完成 ===")
    for name, val in scores.items():
        print(f"  {name}: {val:.6f}")
    print(f"输出: {output_path}")


if __name__ == "__main__":
    main()
