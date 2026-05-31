"""
AutoExp State Manager
=====================
framwork-maintained persistent knowledge base for experiment context injection.
All state is auto-derived from results.tsv — no dependency on AI cooperation.

Provides:
  load_state / save_state          — persistence
  read_runs_from_tsv               — TSV parser
  rebuild_state                    — full rebuild from TSV
  update_state                     — incremental update (one round)
  append_agent_note                — let AI optionally annotate
  generate_context_packet          — pre-run context injection
  generate_reflection_prompt       — post-run structured reflection
"""

import os
import json


def _parse_score(score_str):
    if not score_str or score_str == "N/A":
        return None
    score_str = score_str.strip()
    if score_str.startswith("{"):
        try:
            return json.loads(score_str)
        except Exception:
            return None
    try:
        return float(score_str)
    except ValueError:
        return None


def _parse_hyperparams(hp_str):
    if not hp_str or hp_str == "N/A":
        return {}
    try:
        return json.loads(hp_str)
    except Exception:
        return {}


def _extract_error_pattern(error_msg):
    if not error_msg:
        return "Unknown"
    for line in error_msg.split("\n"):
        line = line.strip()
        if not line:
            continue
        for kw in ("Error:", "Error ", "Exception:", "Exception "):
            if kw in line:
                return line[:80]
        if "超时" in line or "timed out" in line.lower():
            return "Timeout"
        if "内存超限" in line or "memory" in line.lower():
            return "MemoryLimit"
    for line in error_msg.split("\n"):
        if line.strip():
            return line.strip()[:80]
    return "Unknown"


def _compute_composite(metrics, metrics_config):
    total = 0.0
    for m in metrics_config:
        name = m["name"]
        val = metrics.get(name)
        if val is None:
            continue
        direction = m.get("direction", "maximize")
        weight = m.get("weight", 1.0)
        baseline_val = m.get("_baseline")
        if baseline_val is None:
            continue
        if direction == "maximize":
            raw = val - baseline_val
        else:
            raw = baseline_val - val
        normalized = raw / (abs(baseline_val) + 1e-12)
        total += normalized * weight
    return total


def _classify_value(value):
    if isinstance(value, bool):
        return "categorical"
    if isinstance(value, (int, float)):
        return "numeric"
    return "categorical"


def load_state(state_path):
    if not os.path.exists(state_path):
        return None
    try:
        with open(state_path, "r", encoding="utf-8") as f:
            state = json.load(f)
        state.setdefault("_version", 1)
        state.setdefault("total_runs", 0)
        state.setdefault("status_counts", {})
        state.setdefault("best", None)
        state.setdefault("initial_baseline", None)
        state.setdefault("param_space", {})
        state.setdefault("excluded", [])
        state.setdefault("agent_notes", [])
        state.setdefault("convergence", None)
        state.setdefault("last", None)
        state.setdefault("max_rounds", 100)
        return state
    except Exception:
        return None


def save_state(state, state_path):
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


def empty_state():
    return {
        "_version": 1,
        "total_runs": 0,
        "status_counts": {},
        "best": None,
        "initial_baseline": None,
        "param_space": {},
        "excluded": [],
        "agent_notes": [],
        "convergence": None,
        "last": None,
        "max_rounds": 100,
    }


def read_runs_from_tsv(tsv_path):
    runs = []
    if not os.path.exists(tsv_path):
        return runs
    with open(tsv_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    if len(lines) <= 1:
        return runs
    header = lines[0].strip().split("\t")
    for i, line in enumerate(lines[1:]):
        parts = line.strip().split("\t")
        while len(parts) < len(header):
            parts.append("")
        run = dict(zip(header, parts))
        run["_round"] = i + 1
        run["_parsed_score"] = _parse_score(run.get("score", ""))
        run["_parsed_hyperparams"] = _parse_hyperparams(run.get("hyperparams", ""))
        runs.append(run)
    return runs


def rebuild_state(runs, metrics_config):
    state = empty_state()
    state["total_runs"] = len(runs)

    if not runs:
        return state

    for run in runs:
        s = run.get("status", "UNKNOWN").upper()
        state["status_counts"][s] = state["status_counts"].get(s, 0) + 1

    first_success = None
    for run in runs:
        if run.get("status") == "SUCCESS" and run["_parsed_score"] is not None:
            first_success = run
            break

    if first_success is None:
        state["last"] = _make_last(runs[-1])
        return state

    baseline_metrics = first_success["_parsed_score"]
    if isinstance(baseline_metrics, (int, float)):
        baseline_metrics = {metrics_config[0]["name"]: baseline_metrics}

    state["initial_baseline"] = {
        "round": first_success["_round"],
        "metrics": baseline_metrics,
        "hyperparams": first_success["_parsed_hyperparams"],
    }

    best_run = first_success
    best_composite = float("-inf")

    for run in runs:
        if run.get("status") != "SUCCESS":
            continue
        score = run["_parsed_score"]
        if score is None:
            continue
        if isinstance(score, (int, float)):
            score = {metrics_config[0]["name"]: score}

        annotated_config = []
        for m in metrics_config:
            entry = dict(m)
            entry["_baseline"] = baseline_metrics.get(m["name"])
            annotated_config.append(entry)
        composite = _compute_composite(score, annotated_config)

        if composite > best_composite:
            best_composite = composite
            best_run = run

    state["best"] = {
        "round": best_run["_round"],
        "commit": best_run.get("commit", "N/A"),
        "metrics": best_run["_parsed_score"],
        "hyperparams": best_run["_parsed_hyperparams"],
        "composite": best_composite,
    }

    for run in runs:
        hp = run["_parsed_hyperparams"]
        if not hp:
            continue
        for key, value in hp.items():
            if key not in state["param_space"]:
                vtype = _classify_value(value)
                if vtype == "numeric":
                    state["param_space"][key] = {
                        "type": "numeric",
                        "_count": 1,
                        "min": float(value),
                        "max": float(value),
                    }
                else:
                    state["param_space"][key] = {
                        "type": "categorical",
                        "_count": 1,
                        "values": [str(value)],
                    }
            else:
                entry = state["param_space"][key]
                entry["_count"] = entry.get("_count", 0) + 1
                if entry["type"] == "numeric" and isinstance(value, (int, float)) and not isinstance(value, bool):
                    entry["min"] = min(entry["min"], float(value))
                    entry["max"] = max(entry["max"], float(value))
                elif entry["type"] == "categorical":
                    sv = str(value)
                    if sv not in entry["values"]:
                        entry["values"].append(sv)

    error_buckets = {}
    for run in runs:
        status = run.get("status", "")
        if status in ("CRASH", "TIMEOUT", "OOM"):
            pattern = _extract_error_pattern(run.get("error_message", ""))
            if pattern not in error_buckets:
                error_buckets[pattern] = {"rounds": [], "statuses": set()}
            error_buckets[pattern]["rounds"].append(run["_round"])
            error_buckets[pattern]["statuses"].add(status)

    for pattern, info in error_buckets.items():
        if len(info["rounds"]) >= 2:
            status_label = "/".join(sorted(info["statuses"]))
            state["excluded"].append({
                "desc": pattern,
                "reason": f"{status_label} ({len(info['rounds'])}次)",
                "rounds": sorted(info["rounds"]),
            })

    last_improvement = state["best"]["round"]
    rounds_since = runs[-1]["_round"] - last_improvement

    if rounds_since <= 2:
        phase = "exploration"
    elif rounds_since >= 8:
        phase = "stagnation"
    else:
        phase = "exploitation"

    state["convergence"] = {
        "rounds_since_last_improvement": rounds_since,
        "phase": phase,
    }

    state["last"] = _make_last(runs[-1])

    return state


def update_state(state, run_record):
    state["total_runs"] += 1
    status = run_record["status"]
    state["status_counts"][status] = state["status_counts"].get(status, 0) + 1

    if status == "SUCCESS":
        candidate = {
            "round": run_record["round"],
            "commit": run_record.get("commit", "N/A"),
            "metrics": run_record.get("metrics"),
            "hyperparams": run_record.get("hyperparams", {}),
        }
        if state["best"] is None:
            state["best"] = candidate
        else:
            composite = run_record.get("composite")
            if composite is not None and composite > 1e-12:
                state["best"] = candidate

        if state["initial_baseline"] is None:
            state["initial_baseline"] = {
                "round": run_record["round"],
                "metrics": run_record.get("metrics"),
                "hyperparams": run_record.get("hyperparams", {}),
            }

    if run_record.get("hyperparams"):
        for key, value in run_record["hyperparams"].items():
            if key not in state["param_space"]:
                vtype = _classify_value(value)
                if vtype == "numeric":
                    state["param_space"][key] = {
                        "type": "numeric",
                        "_count": 1,
                        "min": float(value),
                        "max": float(value),
                    }
                else:
                    state["param_space"][key] = {
                        "type": "categorical",
                        "_count": 1,
                        "values": [str(value)],
                    }
            else:
                entry = state["param_space"][key]
                entry["_count"] = entry.get("_count", 0) + 1
                if entry["type"] == "numeric" and isinstance(value, (int, float)) and not isinstance(value, bool):
                    entry["min"] = min(entry["min"], float(value))
                    entry["max"] = max(entry["max"], float(value))
                elif entry["type"] == "categorical":
                    sv = str(value)
                    if sv not in entry["values"]:
                        entry["values"].append(sv)

    if status in ("CRASH", "TIMEOUT", "OOM"):
        pattern = _extract_error_pattern(run_record.get("error", ""))
        found = False
        for excl in state["excluded"]:
            if excl["desc"] == pattern:
                excl["rounds"].append(run_record["round"])
                excl["reason"] = f"{status} ({len(excl['rounds'])}次)"
                found = True
                break
        if not found:
            state["excluded"].append({
                "desc": pattern,
                "reason": f"{status} (1次)",
                "rounds": [run_record["round"]],
            })

    if state["best"]:
        rounds_since = run_record["round"] - state["best"]["round"]
    else:
        rounds_since = 0

    if rounds_since <= 2:
        phase = "exploration"
    elif rounds_since >= 8:
        phase = "stagnation"
    else:
        phase = "exploitation"

    state["convergence"] = {
        "rounds_since_last_improvement": rounds_since,
        "phase": phase,
    }

    state["last"] = {
        "round": run_record["round"],
        "status": run_record["status"],
        "metrics": run_record.get("metrics"),
        "hyperparams": run_record.get("hyperparams"),
        "error": run_record.get("error"),
    }

    return state


def append_agent_note(state, note_type, content):
    note = {
        "round": state["total_runs"],
        "type": note_type,
        "content": content,
    }
    state.setdefault("agent_notes", [])
    state["agent_notes"].append(note)
    return state


def _make_last(run):
    return {
        "round": run.get("_round", 0),
        "status": run.get("status", "UNKNOWN"),
        "metrics": run["_parsed_score"] if run.get("_parsed_score") is not None else None,
        "hyperparams": run.get("_parsed_hyperparams", {}),
        "error": run.get("error_message", ""),
    }


def generate_context_packet(state, metrics_config):
    if not state or state.get("total_runs", 0) == 0:
        return (
            "\n\033[94m\033[1m"
            "════════ 实验态势 (首轮) ════════\n"
            "[状态] 首轮实验，无历史记录\n"
            "[提示] 当前 candidate.py 的结果将作为初始基线\n"
            "════════════════════════════════\033[0m\n"
        )

    lines = []
    lines.append("\033[94m\033[1m════════ 实验态势 (第 {} 轮) ════════\033[0m".format(
        state["total_runs"] + 1
    ))

    best = state.get("best")
    if best:
        metric_strs = []
        bm = best["metrics"]
        if isinstance(bm, dict):
            for k, v in sorted(bm.items())[:3]:
                metric_strs.append("{}={}".format(k, v))
        elif isinstance(bm, (int, float)):
            metric_strs.append("{}={}".format(
                metrics_config[0]["name"] if metrics_config else "score", bm
            ))
        metric_line = ", ".join(metric_strs) if metric_strs else "N/A"
        lines.append("[最佳] R{} {} → {}".format(
            best["round"], best.get("commit", "N/A")[:8], metric_line
        ))
        hp = best.get("hyperparams", {})
        if hp:
            hp_parts = []
            for k, v in list(hp.items())[:6]:
                hp_parts.append("{}={}".format(k, v))
            lines.append("[超参] {}".format(", ".join(hp_parts)))

    param_space = state.get("param_space", {})
    if param_space:
        param_lines = []
        shown = 0
        for key, info in sorted(param_space.items()):
            if info.get("_count", 2) < 2:
                continue
            if shown >= 6:
                param_lines.append("  ... (+{} more)".format(len(param_space) - 6))
                break
            if info["type"] == "numeric":
                param_lines.append("  {}: [{:.4g} ~ {:.4g}]".format(key, info["min"], info["max"]))
            else:
                vals = info.get("values", [])
                param_lines.append("  {}: {{{}}}".format(key, ", ".join(vals[:5])))
            shown += 1
        lines.append("[搜索空间]")
        lines.extend(param_lines)

    excluded = state.get("excluded", [])
    if excluded:
        lines.append("[排除] {}条失败经验".format(len(excluded)))
        for excl in excluded[-5:]:
            rounds_str = "R" + ",R".join(str(r) for r in excl["rounds"])
            lines.append("  \033[91m✗\033[0m {} → {}".format(excl["desc"][:60], excl["reason"]))

    agent_notes = state.get("agent_notes", [])
    if agent_notes:
        latest = agent_notes[-1]
        lines.append("[备注] agent_notes 共{}条, 最新: [{}] {}".format(
            len(agent_notes), latest["type"], latest["content"][:60]
        ))

    convergence = state.get("convergence")
    if convergence:
        phase_labels = {
            "exploration": "\033[92m探索期\033[0m",
            "exploitation": "\033[93m收敛中\033[0m",
            "stagnation": "\033[91m停滞期\033[0m",
        }
        phase_str = phase_labels.get(convergence["phase"], convergence["phase"])
        lines.append("[状态] {}轮未提升 | 当前: {}".format(
            convergence["rounds_since_last_improvement"], phase_str
        ))

    lines.append("\033[94m\033[1m════════════════════════════════\033[0m")
    return "\n".join(lines)


def generate_reflection_prompt(status, state=None, is_new_baseline=False):
    conv = (state or {}).get("convergence", {})
    rounds_stale = conv.get("rounds_since_last_improvement", 0)
    phase = conv.get("phase", "exploration")

    if is_new_baseline:
        return (
            "\n\033[93m\033[1m════════ 实验反思 ════════\033[0m\n"
            "[基线已建立] 请提出第一个改进假设并修改 candidate.py\n"
            "\033[93m\033[1m══════════════════════════\033[0m\n"
        )

    if status == "SUCCESS":
        if phase == "stagnation" and rounds_stale >= 8:
            decision_hint = "(a) 跳出当前停滞方向 (b) 尝试全新算法范式 (c) 消融确认后再换方向"
        elif phase == "exploitation" and rounds_stale >= 3:
            decision_hint = "(a) 继续深入 (b) 消融确认因果 (c) 考虑跳转到算法重构层级"
        else:
            decision_hint = "(a) 继续深入 (b) 消融确认 (c) 新方向"
        return (
            "\n\033[92m\033[1m════════ 实验反思 ════════\033[0m\n"
            "[本轮结果: \033[92mIMPROVED\033[0m]\n\n"
            "请思考以下问题并指导下一步修改:\n\n"
            "  1. [归因] 改善是否符合预期？哪个具体改动导致提升？\n"
            "  2. [外推] 改善幅度超出预期？有额外效应被触发吗？\n"
            "  3. [决策] {}\n"
            "\033[92m\033[1m══════════════════════════\033[0m\n".format(decision_hint)
        )

    if status in ("CRASH", "TIMEOUT", "OOM"):
        return (
            "\n\033[91m\033[1m════════ 实验反思 ════════\033[0m\n"
            "[本轮结果: \033[91m{}\033[0m]\n\n"
            "请思考:\n\n"
            "  1. [诊断] 崩溃的根因是什么？\n"
            "  2. [决策] 可修复的 bug 还是方向不可行？\n"
            "  3. [行动] 若可修→修什么？若不可行→换什么？\n"
            "\033[91m\033[1m══════════════════════════\033[0m\n".format(status)
        )

    if phase == "stagnation" and rounds_stale >= 8:
        status_line = "REGRESSION (\033[91m已{}轮停滞\033[0m)".format(rounds_stale)
    elif phase == "exploitation" and rounds_stale >= 3:
        status_line = "REGRESSION (\033[93m已{}轮无提升\033[0m)".format(rounds_stale)
    else:
        status_line = "REGRESSION"

    return (
        "\n\033[93m\033[1m════════ 实验反思 ════════\033[0m\n"
        "[本轮结果: \033[93m{}\033[0m]\n\n"
        "请思考:\n\n"
        "  1. [归因] 为什么这个方向不奏效（原理层面）？\n"
        "  2. [排除] 这次失败排除了什么搜索空间？\n"
        "  3. [转向] 下一步选择哪个不同的假设？\n"
        "\033[93m\033[1m══════════════════════════\033[0m\n".format(status_line)
    )
