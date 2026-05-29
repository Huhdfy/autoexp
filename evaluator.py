"""
AutoExp Immutable Evaluator (不可变评估器)
=========================================
这个文件是不可变的，AI 智能体不允许对其进行任何修改。
它负责加载 candidate.py 中的预测逻辑，在标准测试集上进行评测，并输出统一格式的 metrics.json。

支持多指标输出，由 orchestrator 通过 --output 参数指定输出路径。
"""

import os
import json
import math
import sys
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from candidate import compute_prediction, HYPERPARAMS
except ImportError as e:
    print(f"ERROR: 无法载入 candidate.py. 请确保文件存在且无语法错误。")
    print(f"详情: {e}")
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="AutoExp Evaluator")
    parser.add_argument("--output", type=str, default=None,
                        help="metrics.json output path (default: metrics.json in script dir)")
    args = parser.parse_args()

    base_dir = os.path.dirname(os.path.abspath(__file__))
    output_path = args.output if args.output else os.path.join(base_dir, "metrics.json")

    test_inputs = [1.0, 2.0, 5.0, 10.0]
    targets = [3.14159 * val + 2.71828 for val in test_inputs]

    predictions = []
    for val in test_inputs:
        try:
            pred = compute_prediction(val)
            predictions.append(pred)
        except Exception as e:
            print(f"ERROR: compute_prediction({val}) 运行异常!")
            raise e

    squared_errors = [(pred - target) ** 2 for pred, target in zip(predictions, targets)]
    mse = sum(squared_errors) / len(squared_errors)

    objective_score = 100.0 / (1.0 + mse)

    metrics_result = {
        "metrics": {
            "accuracy": round(objective_score, 6),
            "mse": round(mse, 6)
        },
        "hyperparams_snapshot": HYPERPARAMS
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(metrics_result, f, indent=2, ensure_ascii=False)

    print(f"--- 评估完成 ---")
    print(f"Accuracy (objective_score): {objective_score:.6f}")
    print(f"MSE: {mse:.6f}")
    print(f"写盘成功 -> {output_path}")


if __name__ == "__main__":
    main()
