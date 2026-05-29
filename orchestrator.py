"""
AutoExp Core Orchestrator (安全防线调度器与版本网关)
===================================================
这是一个通用的外部管理器。它以"一键式命令网关"的形式为终端编码智能体（如 Claude Code, OpenCode）服务。
负责：
1. 监控 candidate.py 是否被修改。
2. 启动沙盒跑评估（限制超时、捕获崩溃、内存监控）。
3. 自动根据多指标加权综合判定提升/退步，执行 Git 安全回滚或暂存代码。
4. 在终端打印精美 Markdown 报告，供 AI 智能体直接阅读。
"""

import os
import sys
import json
import time
import subprocess
import signal
import uuid

from state import (load_state, rebuild_state, read_runs_from_tsv,
                   generate_context_packet, update_state, save_state,
                   generate_reflection_prompt)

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

_child_process = None


def _cleanup_handler(signum, frame):
    global _child_process
    if _child_process is not None:
        try:
            _child_process.kill()
        except Exception:
            pass
    sys.exit(1)


signal.signal(signal.SIGINT, _cleanup_handler)
signal.signal(signal.SIGTERM, _cleanup_handler)


def log_markdown(title, content, color=BLUE):
    print(f"\n{color}{BOLD}{'='*50}{RESET}")
    print(f"{color}{BOLD}# {title}{RESET}")
    print(f"{color}{BOLD}{'='*50}{RESET}")
    print(content)
    print(f"{color}{BOLD}{'='*50}{RESET}\n")


def get_git_commit():
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL
        ).decode().strip()
        return commit
    except Exception:
        return "no-git"


def get_git_diff(file_paths):
    try:
        diff = subprocess.check_output(
            ["git", "diff", "HEAD", "--"] + list(file_paths),
            stderr=subprocess.DEVNULL
        ).decode().strip()
        return diff
    except Exception:
        return ""


def get_git_changes(file_paths):
    try:
        output = subprocess.check_output(
            ["git", "status", "--porcelain", "--"] + list(file_paths),
            stderr=subprocess.DEVNULL
        ).decode().strip()
        return output
    except Exception:
        return ""


def git_safe_checkout(file_paths):
    try:
        subprocess.check_call(
            ["git", "checkout", "--"] + list(file_paths),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE
        )
        return True, ""
    except subprocess.CalledProcessError as e:
        msg = e.stderr.decode(errors="replace") if e.stderr else str(e)
        return False, msg
    except FileNotFoundError:
        return False, "git 命令未找到，请确认 Git 已安装且在 PATH 中"
    except Exception as e:
        return False, str(e)


def git_safe_add(file_paths):
    try:
        subprocess.check_call(
            ["git", "add", "--"] + list(file_paths),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE
        )
        return True, ""
    except subprocess.CalledProcessError as e:
        msg = e.stderr.decode(errors="replace") if e.stderr else str(e)
        return False, msg
    except FileNotFoundError:
        return False, "git 命令未找到，请确认 Git 已安装且在 PATH 中"
    except Exception as e:
        return False, str(e)


def load_config():
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if not os.path.exists(config_path):
        print(f"{RED}ERROR: 找不到配置文件 {config_path}{RESET}")
        sys.exit(1)
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve_editable_files(config, base_dir):
    if "candidate_files" in config and config["candidate_files"]:
        files = config["candidate_files"]
    else:
        files = [config.get("candidate_file", "candidate.py")]
    resolved = []
    for f in files:
        abs_path = f if os.path.isabs(f) else os.path.join(base_dir, f)
        resolved.append(os.path.normpath(abs_path))
    return resolved


def normalize_metrics_config(config):
    if "metrics" in config:
        metrics = []
        for m in config["metrics"]:
            entry = dict(m)
            entry.setdefault("direction", "maximize")
            entry.setdefault("weight", 1.0)
            entry.setdefault("improvement_threshold", 1e-6)
            metrics.append(entry)
        return metrics
    else:
        name = config.get("metric_to_optimize", "objective_score")
        direction = "maximize" if config.get("maximize", True) else "minimize"
        return [{
            "name": name,
            "direction": direction,
            "weight": 1.0,
            "improvement_threshold": 1e-6
        }]


def read_latest_baseline(results_tsv_path):
    if not os.path.exists(results_tsv_path):
        return None
    try:
        with open(results_tsv_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
            if len(lines) <= 1:
                return None
            header = lines[0].strip().split("\t")
            score_idx = header.index("score")
            status_idx = header.index("status")

            for line in reversed(lines[1:]):
                parts = line.strip().split("\t")
                if len(parts) > max(score_idx, status_idx):
                    if parts[status_idx].strip() == "SUCCESS":
                        score_str = parts[score_idx].strip()
                        if score_str.startswith("{"):
                            return json.loads(score_str)
                        else:
                            try:
                                return float(score_str)
                            except ValueError:
                                return None
    except Exception as e:
        print(f"{YELLOW}Warning: 读取历史基线失败: {e}{RESET}")
    return None


def _to_single_metric_baseline(baseline, metric_name):
    if baseline is None:
        return None
    if isinstance(baseline, dict):
        return baseline
    if isinstance(baseline, (int, float)):
        return {metric_name: baseline}
    return None


def log_experiment(results_tsv_path, commit, score_data, status, error_msg, hyperparams, elapsed_time):
    file_exists = os.path.exists(results_tsv_path)

    if score_data is not None:
        score_str = json.dumps(score_data, ensure_ascii=False)
    else:
        score_str = "N/A"

    hp_str = json.dumps(hyperparams, ensure_ascii=False) if hyperparams else "N/A"
    err_str = error_msg.replace("\n", " | ").replace("\t", " ") if error_msg else "N/A"

    row = [
        commit,
        score_str,
        status,
        err_str,
        hp_str,
        time.strftime("%Y-%m-%d %H:%M:%S"),
        f"{elapsed_time:.2f}s"
    ]

    with open(results_tsv_path, "a", encoding="utf-8") as f:
        if not file_exists:
            f.write("commit\tscore\tstatus\terror_message\thyperparams\ttimestamp\telapsed_time\n")
        f.write("\t".join(row) + "\n")


def run_evaluator(evaluator_script, timeout, max_memory_mb, output_path):
    global _child_process
    start_time = time.time()
    evaluator_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), evaluator_script)

    _child_process = subprocess.Popen(
        [sys.executable, evaluator_path, "--output", output_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )

    has_psutil = False
    psutil_warned = False
    if max_memory_mb:
        try:
            import psutil  # noqa: F811
            has_psutil = True
        except ImportError:
            if not psutil_warned:
                print(f"{YELLOW}[WARN] 内存限制已配置 ({max_memory_mb} MB) 但 psutil 未安装，不做内存监控{RESET}")
                psutil_warned = True

    while _child_process.poll() is None:
        elapsed = time.time() - start_time
        if elapsed > timeout:
            _child_process.kill()
            stdout, stderr = _child_process.communicate()
            _child_process = None
            return "TIMEOUT", f"运行超时（{timeout}s 限制）", elapsed, stderr

        if has_psutil and max_memory_mb:
            try:
                p = psutil.Process(_child_process.pid)
                mem_mb = p.memory_info().rss / (1024 * 1024)
                if mem_mb > max_memory_mb:
                    _child_process.kill()
                    stdout, stderr = _child_process.communicate()
                    _child_process = None

                    over_pct = (mem_mb / max_memory_mb - 1) * 100
                    oom_msg = (
                        f"内存超限 (Memory Limit Exceeded)!\n"
                        f"  - 当前峰值占用:      {mem_mb:.1f} MB\n"
                        f"  - 配置限额:          {max_memory_mb:.1f} MB\n"
                        f"  - 超出幅度:          +{mem_mb - max_memory_mb:.1f} MB (+{over_pct:.1f}%)\n"
                        f"  - 子进程已强制终止并回滚代码\n\n"
                        f"[诊断建议]\n"
                        f"  - 检查 compute_prediction 是否创建了大量中间列表/张量\n"
                        f"  - 尝试分批处理输入数据而非一次性全部加载\n"
                        f"  - 检查是否存在无限递归或循环引用导致的内存泄漏\n"
                        f"  - 若数据量确实需要更大内存，请在 config.json 中调高 max_memory_mb"
                    )
                    return "OOM", oom_msg, elapsed, stderr
            except Exception:
                pass

        time.sleep(0.2)

    elapsed = time.time() - start_time
    stdout, stderr = _child_process.communicate()
    returncode = _child_process.returncode
    _child_process = None

    if returncode != 0:
        return "CRASH", f"Python 子进程崩溃，退出码: {returncode}", elapsed, stderr

    return "SUCCESS", "", elapsed, stdout


def compute_weighted_decision(metrics_config, current_metrics, baseline_dict):
    per_metric = {}
    total_weighted = 0.0
    has_improved = False
    all_known = True

    for m in metrics_config:
        name = m["name"]
        direction = m["direction"]
        weight = m.get("weight", 1.0)
        threshold = m.get("improvement_threshold", 1e-6)

        current = current_metrics.get(name)
        if current is None:
            per_metric[name] = {
                "error": f"指标 '{name}' 未在 evaluator 输出中找到",
                "improved": False,
                "direction": direction,
                "weight": weight,
                "baseline": None,
                "current": None,
                "raw_delta": None,
                "normalized_delta": None,
                "weighted_delta": None
            }
            all_known = False
            continue

        baseline = baseline_dict.get(name) if baseline_dict else None

        if baseline is None:
            per_metric[name] = {
                "raw_delta": None,
                "improved": True,
                "baseline": None,
                "current": current,
                "direction": direction,
                "weight": weight,
                "normalized_delta": None,
                "weighted_delta": None
            }
            has_improved = True
            continue

        if direction == "maximize":
            raw_delta = current - baseline
        else:
            raw_delta = baseline - current

        normalized_delta = raw_delta / (abs(baseline) + 1e-12)
        weighted = normalized_delta * weight
        total_weighted += weighted

        improved = raw_delta > threshold if threshold >= 0 else False

        per_metric[name] = {
            "raw_delta": raw_delta,
            "normalized_delta": normalized_delta,
            "weighted_delta": weighted,
            "improved": improved,
            "baseline": baseline,
            "current": current,
            "direction": direction,
            "weight": weight
        }
        if improved:
            has_improved = True

    return total_weighted, per_metric, has_improved


def format_metrics_table(per_metric):
    lines = []
    header = f"{'Metric':<16} | {'Dir':<10} | {'Baseline':>12} | {'Current':>12} | {'Delta':>13} | {'Weight':>8} | Status"
    lines.append(header)
    lines.append("-" * (len(header) + 8))

    for name, info in per_metric.items():
        if info.get("error"):
            lines.append(f"{RED}{name:<16} | ERROR: {info['error']}{RESET}")
            continue

        direction = info["direction"]
        w = info["weight"]

        if info["baseline"] is None:
            c_str = f"{info['current']:>12.6f}" if info['current'] is not None else "N/A"
            lines.append(f"{name:<16} | {direction:<10} | {'N/A':>12} | {c_str} | {'NEW':>13} | {w:>8.2f} | {GREEN}NEW{RESET}")
        else:
            b_str = f"{info['baseline']:>12.6f}"
            c_str = f"{info['current']:>12.6f}"
            d_str = f"{info['raw_delta']:>+13.6f}"
            w_str = f"{w:>8.2f}"
            if info["improved"]:
                status = f"{GREEN}[^]{RESET}"
            else:
                status = f"{RED}[v]{RESET}"
            lines.append(f"{name:<16} | {direction:<10} | {b_str} | {c_str} | {d_str} | {w_str} | {status}")

    return "\n".join(lines)


def main():
    config = load_config()
    metrics_config = normalize_metrics_config(config)

    evaluator_file = config["evaluator_file"]
    timeout = config["timeout_seconds"]
    max_memory_mb = config.get("max_memory_mb")

    base_dir = os.path.dirname(os.path.abspath(__file__))
    editable_files = resolve_editable_files(config, base_dir)
    results_tsv_path = os.path.join(base_dir, "results.tsv")
    state_path = os.path.join(base_dir, "state.json")

    state = load_state(state_path)
    if state is None:
        runs = read_runs_from_tsv(results_tsv_path)
        state = rebuild_state(runs, metrics_config)
    if state and state.get("total_runs", 0) > 0:
        print(generate_context_packet(state, metrics_config))

    changes = get_git_changes(editable_files)
    if not changes:
        file_list = ", ".join(os.path.basename(f) for f in editable_files)
        log_markdown(
            "[WARN] NO CHANGES DETECTED",
            f"未检测到可编辑文件的修改: {YELLOW}{file_list}{RESET}\n"
            f"请编辑上述文件，然后再次运行本命令。",
            color=YELLOW
        )
        return

    editable_files_display = ", ".join(os.path.basename(f) for f in editable_files)

    raw_baseline = read_latest_baseline(results_tsv_path)
    primary_metric = metrics_config[0]["name"]
    baseline_dict = _to_single_metric_baseline(raw_baseline, primary_metric)

    print(f"{BLUE}{BOLD}[START] AutoExp 开始执行评估程序...{RESET}")
    print(f"待测文件: {', '.join(os.path.basename(f) for f in editable_files)}")
    print(f"优化指标: {', '.join(m['name'] for m in metrics_config)} (加权综合模式)")
    if baseline_dict:
        print(f"历史基线 (Baseline): {GREEN}{json.dumps(baseline_dict, ensure_ascii=False)}{RESET}")
    else:
        print(f"尚未检测到历史记录，本次运行将作为初始基线建立。")
    print("-" * 60)

    unique_id = uuid.uuid4().hex[:8]
    metrics_output = os.path.join(base_dir, f"metrics_{unique_id}.json")

    status, status_desc, elapsed, proc_stdout = run_evaluator(
        evaluator_file, timeout, max_memory_mb, metrics_output
    )

    commit_hash = get_git_commit()

    if status != "SUCCESS":
        ok, err = git_safe_checkout(editable_files)
        if not ok:
            print(f"{RED}[CRITICAL] Git 回滚失败！请手动执行: git checkout -- {editable_files_display}{RESET}")
            print(f"{RED}错误: {err}{RESET}")

        err_report = f"{status_desc}\n\n[子进程 stderr]:\n{proc_stdout}"
        log_experiment(results_tsv_path, commit_hash, score_data=None, status=status,
                       error_msg=err_report, hyperparams=None, elapsed_time=elapsed)

        log_markdown(
            f"[{status}] AUTOEXP RUN: CODE REVERTED",
            f"{RED}{BOLD}您的修改导致 {status}！系统已自动回滚代码。{RESET}\n\n"
            f"{RED}[详情]:{RESET}\n{err_report}\n\n"
            f"[TIPS] 请阅读错误信息，修正 bug 后重新修改并测试。",
            color=RED
        )

        current_round = state.get("total_runs", 0) + 1
        run_record = {
            "round": current_round,
            "status": status,
            "commit": commit_hash,
            "metrics": None,
            "hyperparams": {},
            "composite": None,
            "error": status_desc,
        }
        state = update_state(state, run_record)
        save_state(state, state_path)
        print(generate_reflection_prompt(status))

        sys.exit(1)

    if not os.path.exists(metrics_output):
        ok, err = git_safe_checkout(editable_files)
        if not ok:
            print(f"{RED}[CRITICAL] Git 回滚失败！请手动执行: git checkout -- {editable_files_display}{RESET}")

        err_msg = "评估器运行成功但未能生成 metrics 输出文件，疑似写盘被拦截或逻辑被篡改！"
        log_experiment(results_tsv_path, commit_hash, score_data=None, status="CRASH",
                       error_msg=err_msg, hyperparams=None, elapsed_time=elapsed)

        log_markdown(
            "[ERROR] AUTOEXP RUN: INVALID_OUTPUT | CODE REVERTED",
            f"{RED}{err_msg}{RESET}\n已自动恢复上一版本代码。",
            color=RED
        )

        current_round = state.get("total_runs", 0) + 1
        run_record = {
            "round": current_round,
            "status": "CRASH",
            "commit": commit_hash,
            "metrics": None,
            "hyperparams": {},
            "composite": None,
            "error": err_msg,
        }
        state = update_state(state, run_record)
        save_state(state, state_path)
        print(generate_reflection_prompt("CRASH"))

        sys.exit(1)

    try:
        with open(metrics_output, "r", encoding="utf-8") as f:
            metrics_data = json.load(f)
        current_metrics = metrics_data["metrics"]
        hp_snapshot = metrics_data.get("hyperparams_snapshot", {})
    except Exception as e:
        ok, err = git_safe_checkout(editable_files)
        if not ok:
            print(f"{RED}[CRITICAL] Git 回滚失败！请手动执行: git checkout -- {editable_files_display}{RESET}")

        err_msg = f"解析 metrics 输出文件失败: {e}"
        log_experiment(results_tsv_path, commit_hash, score_data=None, status="CRASH",
                       error_msg=err_msg, hyperparams=None, elapsed_time=elapsed)
        log_markdown(
            "[ERROR] AUTOEXP RUN: PARSE_ERROR | CODE REVERTED",
            f"{RED}{err_msg}{RESET}\n已自动回滚代码。",
            color=RED
        )

        current_round = state.get("total_runs", 0) + 1
        run_record = {
            "round": current_round,
            "status": "CRASH",
            "commit": commit_hash,
            "metrics": None,
            "hyperparams": {},
            "composite": None,
            "error": err_msg,
        }
        state = update_state(state, run_record)
        save_state(state, state_path)
        print(generate_reflection_prompt("CRASH"))

        sys.exit(1)
    finally:
        try:
            os.remove(metrics_output)
        except Exception:
            pass

    if baseline_dict is None:
        is_improved = True
        improvement_desc = "新基线建立 (所有指标)"
        per_metric = {}
        for m in metrics_config:
            name = m["name"]
            val = current_metrics.get(name)
            per_metric[name] = {
                "raw_delta": None,
                "improved": True,
                "baseline": None,
                "current": val,
                "direction": m["direction"],
                "weight": m.get("weight", 1.0),
                "normalized_delta": None,
                "weighted_delta": None
            }
        composite = None
    else:
        composite, per_metric, has_improved = compute_weighted_decision(
            metrics_config, current_metrics, baseline_dict
        )
        is_improved = composite > 0
        improvement_desc = f"加权综合变动: {composite:+.6f}"

    if is_improved:
        ok, err = git_safe_add(editable_files)
        if not ok:
            print(f"{RED}[CRITICAL] Git add 失败！请手动执行: git add {editable_files_display}{RESET}")
            print(f"{RED}错误: {err}{RESET}")
            log_experiment(results_tsv_path, commit_hash, score_data=current_metrics, status="SUCCESS",
                           error_msg=f"Git add 失败: {err}", hyperparams=hp_snapshot, elapsed_time=elapsed)
        else:
            log_experiment(results_tsv_path, commit_hash, score_data=current_metrics, status="SUCCESS",
                           error_msg="", hyperparams=hp_snapshot, elapsed_time=elapsed)

        metrics_table = format_metrics_table(per_metric)

        log_markdown(
            "[SUCCESS] AUTOEXP RUN: IMPROVED! | CHANGES STAGED",
            f"{GREEN}{BOLD}新算法修改大获成功！指标提升！{RESET}\n"
            f"变动说明: {BOLD}{improvement_desc}{RESET}\n\n"
            f"{BOLD}[指标对比表]:{RESET}\n{metrics_table}\n\n"
            f"{BOLD}[超参快照]:{RESET}\n"
            f"  {json.dumps(hp_snapshot, indent=2, ensure_ascii=False)}\n\n"
            f"[ACTION] [智能体必读指令]:\n"
            f"当前代码已自动加入 Git 暂存。请您立刻使用 Git 提交工具执行以下命令：\n"
            f"  {YELLOW}git commit -m \"描述您刚才的改进假设与参数 (例如: 调大 x 至 3.14)\"{RESET}\n"
            f"然后开始设计下一轮全新修改！",
            color=GREEN
        )

        current_round = state.get("total_runs", 0) + 1
        run_record = {
            "round": current_round,
            "status": "SUCCESS",
            "commit": commit_hash,
            "metrics": current_metrics,
            "hyperparams": hp_snapshot,
            "composite": composite if composite is not None else 0.0,
            "error": "",
        }
        state = update_state(state, run_record)
        save_state(state, state_path)
        print(generate_reflection_prompt("SUCCESS",
              is_new_baseline=(baseline_dict is None)))
    else:
        ok, err = git_safe_checkout(editable_files)
        if not ok:
            print(f"{RED}[CRITICAL] Git 回滚失败！请手动执行: git checkout -- {editable_files_display}{RESET}")
            print(f"{RED}错误: {err}{RESET}")

        log_experiment(results_tsv_path, commit_hash, score_data=current_metrics, status="REGRESSION",
                       error_msg="指标变差，自动舍弃", hyperparams=hp_snapshot, elapsed_time=elapsed)

        metrics_table = format_metrics_table(per_metric)

        log_markdown(
            "[REGRESSION] AUTOEXP RUN: REGRESSION | CODE REVERTED",
            f"{YELLOW}您的修改未能超越最佳基准或导致指标退步。{RESET}\n"
            f"变动说明: {BOLD}{improvement_desc}{RESET}\n\n"
            f"{BOLD}[指标对比表]:{RESET}\n{metrics_table}\n\n"
            f"[SHIELD] 调度器已自动回滚 {editable_files_display} 代码以保护最佳基线。\n"
            f"[TIPS] 建议: 您的假设可能不成立，请换个思路进行修改（如调整超参数或逻辑），然后再次运行本测试。",
        )

        current_round = state.get("total_runs", 0) + 1
        run_record = {
            "round": current_round,
            "status": "REGRESSION",
            "commit": commit_hash,
            "metrics": current_metrics,
            "hyperparams": hp_snapshot,
            "composite": composite,
            "error": "指标变差，自动舍弃",
        }
        state = update_state(state, run_record)
        save_state(state, state_path)
        print(generate_reflection_prompt("REGRESSION"))


if __name__ == "__main__":
    main()
