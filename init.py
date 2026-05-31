"""
AutoExp Project Initializer
============================
Deploys the autoexp framework into a target project.

=== For AI Agents ===

  python init.py --guide                    # Print the analysis reference
  python init.py /target --from-dir ./cfg   # Deploy AI-generated files

=== For Humans (interactive) ===

  python init.py /path/to/project           # Walk through setup questions
  python init.py /path/to/project -m A -y   # Non-interactive, import-based
"""

import os
import sys
import json
import shutil

GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
BLUE = "\033[94m"
BOLD = "\033[1m"
RESET = "\033[0m"

AUTOEXP_FRAMEWORK_FILES = ["orchestrator.py", "analyzer.py", "state.py"]
PROJECT_FILES = ["candidate.py", "evaluator.py", "config.json"]


def _b(s):
    return "{}{}{}".format(BOLD, s, RESET)


def _y(s):
    return "{}{}{}".format(YELLOW, s, RESET)


def _g(s):
    return "{}{}{}".format(GREEN, s, RESET)


def _print_box(title, lines, color=GREEN):
    print("")
    print("{}{}{:=^60}{}".format(color, BOLD, "", RESET))
    print("{}{}{:^60}{}".format(color, BOLD, title, RESET))
    print("{}{}{:=^60}{}".format(color, BOLD, "", RESET))
    for line in lines:
        print(line)
    print("{}{}{:=^60}{}".format(color, BOLD, "", RESET))
    print("")


def ask(prompt, default=None):
    hint = " [{}]".format(default) if default else ""
    return input("{}{}{}: {}".format(BLUE, prompt, hint, RESET)).strip() or default


# ─── analysis guide for AI agents ───────────────────────────────

def print_guide():
    print("""
{blue}{bold}╔══════════════════════════════════════════════════════════╗
║         AutoExp — AI Agent Analysis Reference            ║
╚══════════════════════════════════════════════════════════╝{reset}

You are about to configure AutoExp for a target project.
Read the project first (README, source tree, tests, benchmarks),
then generate the three files below.

────────────────────────────────────────────────────────────
{blue}{bold}Step 1 — Determine the pattern{reset}

  {bold}Import-Based{reset}  →  Python project, core logic can be imported
  {bold}CLI-Based{reset}     →  Non-Python, or driven by command-line invocation

────────────────────────────────────────────────────────────
{blue}{bold}Step 2 — Fill in config.json{reset}

  All fields required unless marked optional.

  {{
    "task_name":          "short descriptive name",
    "candidate_file":     "candidate.py",
    "candidate_files":    ["candidate.py", "src/model.py"],
    "evaluator_file":     "evaluator.py",
    "timeout_seconds":    120,
    "max_memory_mb":      4096,
    "metrics": [
      {{
        "name":               "accuracy",
        "direction":          "maximize",
        "weight":             0.7,
        "improvement_threshold": 1e-4
      }},
      {{
        "name":               "latency_ms",
        "direction":          "minimize",
        "weight":             0.3,
        "improvement_threshold": 0.5
      }}
    ]
  }}

  Rules:
  - candidate_files:   list of files AI may modify (monitored by orchestrator)
  - timeout_seconds:    2x typical evaluation time, minimum 30
  - max_memory_mb:      2x expected memory, default 4096
  - metrics[].name:     MUST match the keys in evaluator's output dict
  - metrics[].direction: "maximize" or "minimize"
  - sum of weights:     recommended 1.0

────────────────────────────────────────────────────────────
{blue}{bold}Step 3 — Write candidate.py{reset}

  Requirements:
  - Export HYPERPARAMS dict    → AI may add/remove/modify entries
  - Export a callable           → default name: compute_prediction
  - Must NOT contain:           file I/O, metric computation, plotting

  Import-Based example:
  ┌─────────────────────────────────────────────────────────┐
  │ HYPERPARAMS = {{"lr": 0.001, "layers": 3}}              │
  │                                                         │
  │ def compute_prediction(features):                       │
  │     model = build_model(HYPERPARAMS)                    │
  │     model.fit(features["X_train"], features["y_train"]) │
  │     return model.predict(features["X_test"])            │
  └─────────────────────────────────────────────────────────┘

  CLI-Based example:
  ┌─────────────────────────────────────────────────────────┐
  │ HYPERPARAMS = {{"workers": 4, "batch": 32}}             │
  │                                                         │
  │ def compute_prediction(placeholder=None):               │
  │     return None  # evaluator calls CLI directly         │
  └─────────────────────────────────────────────────────────┘

────────────────────────────────────────────────────────────
{blue}{bold}Step 4 — Write evaluator.py{reset}

  Requirements:
  - Immutable — AI will NOT modify this file
  - Deterministic — same candidate → same score (use fixed seeds)
  - Self-contained — no human input needed during execution
  - Fast — prefer < 60 seconds per evaluation
  - Output metrics.json in this format:

  {{
    "metrics": {{"accuracy": 0.953, "latency_ms": 12.5}},
    "hyperparams_snapshot": {{"lr": 0.001, "layers": 3}}
  }}

  Mandatory skeleton:
  ┌─────────────────────────────────────────────────────────┐
  │ import os, sys, json, argparse                          │
  │ sys.path.insert(0, os.path.dirname(__file__))           │
  │ from candidate import compute_prediction, HYPERPARAMS   │
  │                                                         │
  │ def load_test_data():                                   │
  │     ...   # fixed test set, deterministic               │
  │                                                         │
  │ def evaluate(predictions, features):                    │
  │     ...   # compute metrics, return dict                │
  │                                                         │
  │ def main():                                             │
  │     parser = argparse.ArgumentParser()                  │
  │     parser.add_argument("--output", default="metrics")  │
  │     args = parser.parse_args()                          │
  │     features = load_test_data()                         │
  │     predictions = compute_prediction(features)          │
  │     scores = evaluate(predictions, features)            │
  │     json.dump({{"metrics": scores, "hyperparams_snapshot": HYPERPARAMS}}, ...) │
  └─────────────────────────────────────────────────────────┘

────────────────────────────────────────────────────────────
{blue}{bold}Step 5 — Deploy{reset}

  Save the three files in a directory, then run:

    {bold}python init.py /path/to/project --from-dir ./your_config_dir -y{reset}

  This copies orchestrator.py + analyzer.py + state.py + your files.

────────────────────────────────────────────────────────────
{blue}{bold}Checklist before deploying{reset}

  [ ] evaluator.py runs standalone:  python evaluator.py
  [ ] metrics.json output matches config.json metric names
  [ ] candidate.py exports HYPERPARAMS and compute_prediction
  [ ] test data is fixed and deterministic (seeds, static files)
  [ ] evaluation completes in < timeout_seconds
  [ ] candidate_files list covers all files AI should modify
""".format(blue=BLUE, bold=BOLD, reset=RESET, yellow=YELLOW, green=GREEN))


# ─── deployment ──────────────────────────────────────────────

def deploy_from_dir(autoexp_dir, target_dir, source_dir):
    for fname in AUTOEXP_FRAMEWORK_FILES:
        src = os.path.join(autoexp_dir, fname)
        dst = os.path.join(target_dir, fname)
        if os.path.exists(src):
            shutil.copy2(src, dst)

    for fname in PROJECT_FILES:
        src = os.path.join(source_dir, fname)
        dst = os.path.join(target_dir, fname)
        if not os.path.exists(src):
            print("{}ERROR: {} not found in {}{}".format(RED, fname, source_dir, RESET))
            sys.exit(1)
        shutil.copy2(src, dst)

    state = {
        "_version": 1, "total_runs": 0, "max_rounds": 100,
        "status_counts": {},
        "best": None, "initial_baseline": None,
        "param_space": {}, "excluded": [], "agent_notes": [],
        "convergence": None, "last": None,
    }
    with open(os.path.join(target_dir, "state.json"), "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)

    docs_dir = os.path.join(target_dir, "docs")
    os.makedirs(docs_dir, exist_ok=True)
    guide = os.path.join(autoexp_dir, "docs", "integration-guide.md")
    if os.path.exists(guide):
        shutil.copy2(guide, os.path.join(docs_dir, "integration-guide.md"))

    _print_box("DEPLOYED", [
        "  Target    : {}".format(target_dir),
        "  Source    : {}".format(source_dir),
        "",
        "  Framework (do not edit):",
        "    orchestrator.py, analyzer.py, state.py",
        "",
        "  AI playground:",
        "    candidate.py, evaluator.py, config.json",
        "",
        "  Next:  cd {} && python orchestrator.py".format(target_dir),
    ])


def deploy_templates(autoexp_dir, target_dir, mode):
    pattern = "import-based" if mode == "A" else "cli-based"
    source_dir = os.path.join(autoexp_dir, "templates", pattern)
    deploy_from_dir(autoexp_dir, target_dir, source_dir)


# ─── arg parsing ─────────────────────────────────────────────

def parse_args(argv):
    args = {
        "target": None,
        "from_dir": None,
        "mode": None,
        "force_yes": False,
        "guide": False,
    }
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--from-dir", "-d"):
            i += 1
            if i < len(argv):
                args["from_dir"] = os.path.abspath(argv[i])
        elif a in ("--mode", "-m"):
            i += 1
            if i < len(argv):
                args["mode"] = argv[i].upper()
        elif a in ("-y", "--yes"):
            args["force_yes"] = True
        elif a == "--guide":
            args["guide"] = True
        elif not a.startswith("-") and args["target"] is None:
            args["target"] = os.path.abspath(a)
        i += 1
    return args


# ─── main ────────────────────────────────────────────────────

def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--guide":
        print_guide()
        return

    args = parse_args(sys.argv[1:])

    if args["guide"]:
        print_guide()
        return

    if args["from_dir"]:
        if not os.path.isdir(args["from_dir"]):
            print("{}--from-dir path not found: {}{}".format(RED, args["from_dir"], RESET))
            sys.exit(1)
        if args["target"] is None:
            print("{}Target project path required with --from-dir{}".format(RED, RESET))
            sys.exit(1)
        target_dir = os.path.join(args["target"], "autoexp")
        os.makedirs(target_dir, exist_ok=True)
        deploy_from_dir(os.path.dirname(os.path.abspath(__file__)), target_dir, args["from_dir"])
        return

    # ── interactive mode ──

    autoexp_dir = os.path.dirname(os.path.abspath(__file__))

    target = args["target"]
    if target is None:
        target = ask("Target project directory", os.getcwd())
        target = os.path.abspath(target)

    if not os.path.isdir(target):
        print("{}Directory not found, creating: {}{}".format(YELLOW, target, RESET))
        os.makedirs(target, exist_ok=True)

    autoexp_subdir = os.path.join(target, "autoexp")
    if os.path.exists(autoexp_subdir):
        if args["force_yes"]:
            print("{}Overwriting: {}{}".format(YELLOW, autoexp_subdir, RESET))
        else:
            ans = ask("autoexp/ already exists. Overwrite? (y/N)", "n")
            if ans.lower() != "y":
                print("Cancelled.")
                return
    os.makedirs(autoexp_subdir, exist_ok=True)

    mode = args["mode"]
    if mode is None:
        print("")
        print("{}Select integration mode:{}".format(BLUE, BOLD, RESET))
        print("  {}[A] Import-Based{} — Python, algorithms can be imported")
        print("  {}[B] CLI-Based{}    — Non-Python, driven by command line")
        mode = ask("Choose (A/B)", "A").upper()
    if mode not in ("A", "B"):
        print("{}Invalid, defaulting to A{}".format(YELLOW, RESET))
        mode = "A"

    deploy_templates(autoexp_dir, autoexp_subdir, mode)


if __name__ == "__main__":
    main()
