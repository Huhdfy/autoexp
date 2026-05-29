"""
Evaluator — CLI-Based Pattern (不可变评估器)
=============================================
把 candidate.py 的超参写成配置文件 → 跑目标项目的命令 → 解析输出 → 评分

关键思路：
- candidate.py 只存"要调什么参数"
- evaluator.py 负责：(1) 配置写入 (2) 启动项目 (3) 解析结果
"""

import os
import sys
import json
import subprocess
import argparse
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from candidate import HYPERPARAMS
except ImportError as e:
    print(f"FATAL: 无法导入 candidate.py: {e}")
    sys.exit(1)


def write_config(hp, config_path):
    """
    把 HYPERPARAMS 写入目标项目能读的配置文件格式。
    按你的项目格式改这里：JSON / YAML / TOML / .env / 命令行参数 ...
    """
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(hp, f, indent=2)


def run_target_project(config_path, timeout):
    """
    启动你的项目并跑基准测试。返回 (stdout, stderr, returncode, elapsed)。

    替换为你项目的命令，例如：
    - Node.js:   ["node", "benchmark.js", "--config", config_path]
    - Go:        ["./myapp", "-bench", "-config", config_path]
    - Python:    [sys.executable, "run_eval.py", "--config", config_path]
    - Docker:    ["docker", "run", "--rm", "myimage", ...]
    """
    start = time.time()

    proc = subprocess.run(
        [sys.executable, "-c", "'benchmark placeholder'"],
        capture_output=True, text=True, timeout=timeout
    )

    elapsed = time.time() - start
    return proc.stdout, proc.stderr, proc.returncode, elapsed


def parse_results(stdout, stderr, returncode):
    """
    从目标项目的输出中解析指标。

    stdout 格式取决于你的项目。这里展示两种常见模式：
    - JSON 输出：直接 json.loads
    - 文本 grep：用关键字提取数字

    返回值：{"metric_name": float, ...}
    """
    if returncode != 0:
        raise RuntimeError(f"目标项目退出码: {returncode}\n{stderr}")

    # 模式 1：目标项目输出 JSON
    # try:
    #     data = json.loads(stdout)
    #     return {
    #         "requests_per_sec": data["rps"],
    #         "p99_latency_ms": data["p99"],
    #     }
    # except json.JSONDecodeError:
    #     pass

    # 模式 2：从文本行中用关键字 grep 数字
    import re
    metrics = {}
    for line in stdout.split("\n"):
        m = re.search(r"requests_per_sec[:\s]+([\d.]+)", line)
        if m:
            metrics["requests_per_sec"] = float(m.group(1))
        m = re.search(r"p99_latency_ms[:\s]+([\d.]+)", line)
        if m:
            metrics["p99_latency_ms"] = float(m.group(1))

    if not metrics:
        raise RuntimeError(f"无法从输出解析任何指标。stdout: {stdout[:500]}")

    return metrics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=str, default="metrics.json")
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args()

    base_dir = os.path.dirname(os.path.abspath(__file__))
    config_path = os.path.join(base_dir, "_tuning_config.json")
    output_path = args.output

    hp = dict(HYPERPARAMS)

    try:
        write_config(hp, config_path)
        stdout, stderr, returncode, elapsed = run_target_project(
            config_path, args.timeout
        )
        scores = parse_results(stdout, stderr, returncode)
    except Exception as e:
        print(f"ERROR: 评估失败: {e}")
        raise e
    finally:
        try:
            os.remove(config_path)
        except Exception:
            pass

    if "latency_ms" not in scores:
        scores["latency_ms"] = elapsed * 1000

    output = {
        "metrics": scores,
        "hyperparams_snapshot": hp,
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"=== 评估完成 ===")
    for name, val in scores.items():
        print(f"  {name}: {val:.6f}")
    print(f"输出: {output_path}")


if __name__ == "__main__":
    main()
