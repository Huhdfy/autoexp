"""
AutoExp Core Analyzer (历史实验记录分析器)
=========================================
本脚本用于解析 results.tsv，统计和总结实验进度：
1. 实验总体情况（成功、失败、超时、崩溃数）。
2. 多指标从 baseline 到最佳分数的改进幅度和百分比。
3. 历史记录分析和优胜参数配置。
"""

import os
import sys
import json

if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
BOLD = "\033[1m"
RESET = "\033[0m"


def _parse_score(score_str):
    if not score_str or score_str == "N/A":
        return None
    score_str = score_str.strip()
    if score_str.startswith("{"):
        try:
            return json.loads(score_str)
        except Exception:
            return None
    else:
        try:
            return float(score_str)
        except ValueError:
            return None


def analyze(tsv_path):
    if not os.path.exists(tsv_path):
        print(f"{YELLOW}Warning: 找不到历史记录文件 {tsv_path}{RESET}")
        print("尚未进行过成功的实验。请先修改 candidate.py 并运行 python orchestrator.py 进行首次实验！")
        return

    runs = []
    metric_names = set()

    try:
        with open(tsv_path, "r", encoding="utf-8") as f:
            header = f.readline().strip().split("\t")
            for line in f:
                line = line.strip()
                if not line:
                    continue
                parts = line.split("\t")
                while len(parts) < len(header):
                    parts.append("")
                run = dict(zip(header, parts))
                score_data = _parse_score(run.get("score", ""))
                run["_parsed_score"] = score_data
                if isinstance(score_data, dict):
                    metric_names.update(score_data.keys())
                runs.append(run)
    except Exception as e:
        print(f"{RED}ERROR: 读取 {tsv_path} 失败: {e}{RESET}")
        return

    if not runs:
        print(f"{YELLOW}尚未录入任何有效实验记录。{RESET}")
        return

    total_runs = len(runs)

    status_counts = {}
    for run in runs:
        s = run.get("status", "UNKNOWN").upper()
        status_counts[s] = status_counts.get(s, 0) + 1

    print(f"\n{BLUE}{BOLD}{'='*50}{RESET}")
    print(f"{BLUE}{BOLD}[STATS] AutoExp 历史实验分析报告{RESET}")
    print(f"{BLUE}{BOLD}{'='*50}{RESET}")
    print(f"总运行次数 (Total Trials): {BOLD}{total_runs}{RESET}")
    print(f"状态统计 (Outcome Statistics):")
    for status, count in sorted(status_counts.items()):
        color = GREEN if status == "SUCCESS" else (RED if status in ("CRASH", "TIMEOUT", "OOM") else YELLOW)
        pct = (count / total_runs) * 100
        print(f"  - {color}{status:12s}{RESET}: {count:3d} 次 ({pct:5.1f}%)")
    print("-" * 50)

    success_runs = [r for r in runs if r.get("status") == "SUCCESS" and r["_parsed_score"] is not None]
    if not success_runs:
        print(f"{YELLOW}警告: 历史记录中尚无成功 (SUCCESS) 的评估得分。{RESET}")
        print(f"{BLUE}{'='*50}{RESET}\n")
        return

    config_path = os.path.join(os.path.dirname(tsv_path), "config.json")
    metrics_config = []
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if "metrics" in cfg:
                metrics_config = cfg["metrics"]
            else:
                name = cfg.get("metric_to_optimize", "objective_score")
                direction = "maximize" if cfg.get("maximize", True) else "minimize"
                metrics_config = [{"name": name, "direction": direction}]
        except Exception:
            pass

    all_metric_names = sorted(metric_names) if metric_names else [m["name"] for m in metrics_config]
    if not all_metric_names:
        all_metric_names = ["score"]

    primary = all_metric_names[0]

    mc_map = {m["name"]: m for m in metrics_config}

    baseline_run = success_runs[0]
    baseline_data = baseline_run["_parsed_score"]

    print(f"{BOLD}[指标演进 (Metrics Evolution)]:{RESET}")

    for mname in all_metric_names:
        cfg = mc_map.get(mname, {})
        direction = cfg.get("direction", "maximize")
        maximize = direction == "maximize"

        def get_score(run):
            sd = run["_parsed_score"]
            if isinstance(sd, dict):
                return sd.get(mname)
            elif isinstance(sd, (int, float)) and mname == primary:
                return sd
            return None

        scored_runs = [(r, get_score(r)) for r in success_runs if get_score(r) is not None]
        if not scored_runs:
            continue

        bl_val = get_score(baseline_run)
        if bl_val is None:
            bl_val = scored_runs[0][1]

        if maximize:
            best_run, best_val = max(scored_runs, key=lambda x: x[1])
        else:
            best_run, best_val = min(scored_runs, key=lambda x: x[1])

        improvement = best_val - bl_val
        pct_imp = (improvement / (abs(bl_val) + 1e-8)) * 100
        if not maximize:
            pct_imp = -pct_imp

        print(f"\n  {BOLD}{mname} ({direction}):{RESET}")
        print(f"    - 初始基线:  {bl_val:.6f}")
        print(f"    - 历史最佳:  {GREEN}{best_val:.6f}{RESET}  (Commit: {best_run.get('commit', 'N/A')[:8]})")

        color_imp = GREEN if improvement > 0 else (RED if improvement < 0 else RESET)
        print(f"    - 绝对改进:  {color_imp}{improvement:+.6f}{RESET}")
        print(f"    - 相对提升:  {color_imp}{pct_imp:+.2f}%{RESET}")

    print("-" * 50)

    print(f"{BOLD}[历史最佳超参配置 (Best Hyperparameters)]:{RESET}")
    first_success = success_runs[0]
    parsed = first_success["_parsed_score"]
    if isinstance(parsed, dict):
        best_for_hp = success_runs[0]
    else:
        best_for_hp = success_runs[0]

    try:
        best_hp = json.loads(best_for_hp.get("hyperparams", "{}"))
        print(json.dumps(best_hp, indent=4, ensure_ascii=False))
    except Exception:
        print("  无法解析超参数据")

    print("-" * 50)
    print(f"{BOLD}[迭代上升轨迹 (Evolution Trajectory)]:{RESET}")
    print(f"{'时间':<19} | {'Commit':<8} | {'Status':<11} | 指标摘要")
    print("-" * 75)

    for run in runs:
        t = run.get("timestamp", "N/A")
        c = run.get("commit", "N/A")[:8]
        s = run.get("status", "N/A")
        parsed = run["_parsed_score"]

        if isinstance(parsed, dict):
            parts = [f"{k}={v}" for k, v in sorted(parsed.items())[:3]]
            summary = ", ".join(parts) if parts else "N/A"
        elif isinstance(parsed, (int, float)):
            summary = f"{primary}={parsed:.6f}"
        else:
            summary = run.get("error_message", "N/A")[:40]

        color = GREEN if s == "SUCCESS" else (RED if s in ("CRASH", "TIMEOUT", "OOM") else YELLOW)
        print(f"{t} | {c:<8s} | {color}{s:<11s}{RESET} | {summary}")

    print(f"{BLUE}{BOLD}{'='*50}{RESET}\n")

    _print_state_summary(os.path.dirname(tsv_path))


def _print_state_summary(base_dir):
    state_path = os.path.join(base_dir, "state.json")
    if not os.path.exists(state_path):
        return
    try:
        with open(state_path, "r", encoding="utf-8") as f:
            state = json.load(f)
    except Exception:
        return

    param_space = state.get("param_space", {})
    if param_space:
        print(f"{BOLD}[参数空间覆盖 (Param Space Coverage)]:{RESET}")
        for key, info in sorted(param_space.items()):
            if info["type"] == "numeric":
                coverage = "100%" if info["min"] != info["max"] else "0%"
                print(f"  - {key}: [{info['min']:.4g}, {info['max']:.4g}] (已探索)")
            else:
                vals = info.get("values", [])
                print(f"  - {key}: {{{', '.join(str(v) for v in vals)}}} (共{len(vals)}种)")
        print()

    excluded = state.get("excluded", [])
    if excluded:
        n_patterns = len(excluded)
        total_hits = sum(len(e["rounds"]) for e in excluded)
        print(f"{BOLD}[已排除方向 (Excluded Directions)]: {n_patterns}种模式, 共{total_hits}次{RESET}")
        for excl in excluded:
            rounds_str = "R" + ",R".join(str(r) for r in excl["rounds"])
            print(f"  {RED}✗{RESET} {excl['desc'][:70]}")
            print(f"    {excl['reason']} | {rounds_str}")
        print()

    conv = state.get("convergence")
    if conv:
        phase_labels = {
            "exploration": GREEN + "探索期" + RESET,
            "exploitation": YELLOW + "收敛中" + RESET,
            "stagnation": RED + "停滞期" + RESET,
        }
        phase_str = phase_labels.get(conv["phase"], conv["phase"])
        print(f"{BOLD}[收敛状态]:{RESET} {conv['rounds_since_last_improvement']}轮未提升, 阶段: {phase_str}")

    agent_notes = state.get("agent_notes", [])
    if agent_notes:
        print(f"\n{BOLD}[Agent 实验笔记] (共{len(agent_notes)}条):{RESET}")
        for note in agent_notes[-5:]:
            print(f"  [R{note['round']}][{note['type']}] {note['content'][:100]}")

    print()


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    tsv_path = os.path.join(base_dir, "results.tsv")
    analyze(tsv_path)
