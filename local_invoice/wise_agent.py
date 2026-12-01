"""Run the bounded Wise Playwright tool with a local Ollama or MLX model."""

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from local_invoice.agent import infer, parse_json


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/networkx-wise-statements"
SCRIPT = SKILL / "scripts/wise_playwright.py"
CONTRACT = """You run the Wise statement workflow. Read the user task and skill.
Your only action tool is wise_playwright. Send a JSON object with exactly two fields,
operation and months. Months is an array of YYYY-MM strings. First call the permitted
collection operation, and then call status with the same months. End with
{"result":"verified"} only after both operations verify every requested month.
If the tool reports an error, end with {"result":"failed"}.
For each turn output one bare JSON object only. No markdown, prose, tool
simulation, or future actions. Wait for tool output before the next action.
"""


def invoke(args, action, completed_operation):
    operation = action.get("operation")
    months = action.get("months")
    primary = "replay" if args.sources else "live"
    if operation != (primary if not completed_operation else "status"):
        raise ValueError(f"Next operation must be {primary if not completed_operation else 'status'}")
    if set(action) != {"operation", "months"} or not isinstance(months, list) or not 1 <= len(months) <= 12:
        raise ValueError("Invalid action format")
    year = re.escape(args.year_dir.name)
    if not all(isinstance(month, str) and re.fullmatch(rf"{year}-(0[1-9]|1[0-2])", month)
               for month in months) or len(months) != len(set(months)):
        raise ValueError("Expected distinct YYYY-MM values in the accounting year")
    allowed = args.month if not completed_operation else completed_operation
    if allowed and set(months) != set(allowed):
        raise ValueError("The operation must use the exact requested months")

    command = [sys.executable, str(SCRIPT), "--year-dir", str(args.year_dir)]
    for month in months:
        command.extend(["--month", month])
    command.append(operation)
    if operation == "replay":
        command.extend(["--sources", str(args.sources)])
    if operation == "live":
        command.extend(["--link-file", str(args.link_file), "--transport", args.transport])

    ran = subprocess.run(command, capture_output=True, text=True, timeout=160 + len(months) * 70)
    output = json.loads(ran.stdout)
    for statement in output["verified"]:
        statement["directory"] = str(Path(statement["directory"]).relative_to(args.year_dir.parent))
    return {"operation": operation, "exit_code": ran.returncode, **output}


def emit(trace, kind, **fields):
    if trace is None:
        return
    with trace.open("a", encoding="utf-8") as file:
        file.write(json.dumps({"type": "item.completed", "item": {"type": kind, **fields}},
                              ensure_ascii=False) + "\n")


def run(args, messages):
    collected = []
    verified = {}
    for _ in range(5):
        raw, _ = infer(messages, args.model, args.backend)
        emit(args.trace, "agent_message", text=raw)
        try:
            reply = parse_json(raw)
        except ValueError:
            messages.extend([{"role": "assistant", "content": raw},
                             {"role": "user", "content": "Return one JSON object for the current step only."}])
            continue
        if isinstance(reply, dict) and set(reply) == {"result"}:
            if verified and reply["result"] == "verified":
                print("verified" if args.sources else json.dumps(verified, ensure_ascii=False))
                return 0
            return 1
        try:
            if not isinstance(reply, dict) or verified:
                raise ValueError("Expected an action object or a final report")
            result = invoke(args, reply, collected)
        except ValueError as error:
            result = {"exit_code": 2, "errors": [str(error)]}
        emit(args.trace, "command_execution",
             command=reply.get("operation", "") if isinstance(reply, dict) else "",
             aggregated_output=json.dumps(result), exit_code=result["exit_code"])
        if result["exit_code"] == 1:
            print(json.dumps(result, ensure_ascii=False))
            return 1
        if result["exit_code"] == 0:
            if result["operation"] in {"live", "replay"}:
                collected = [statement["month"] for statement in result["verified"]]
            else:
                verified = result
        messages.extend([{"role": "assistant", "content": raw},
                         {"role": "user", "content": "Tool output: " + json.dumps(result)}])
    return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year-dir", type=Path, required=True)
    parser.add_argument("--month", action="append")
    parser.add_argument("--prompt", type=Path)
    parser.add_argument("--student-skill", type=Path)
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--backend", choices=["ollama", "mlx"], required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--sources", type=Path)
    source.add_argument("--link-file", type=Path)
    parser.add_argument("--transport", choices=["extension", "cdp"], default="extension")
    args = parser.parse_args()
    args.year_dir = args.year_dir.absolute()
    operation = "replay" if args.sources else "live"
    if args.link_file and not args.month:
        parser.error("--month is required for a live run")
    if args.backend == "mlx" and not Path(args.model).is_dir():
        parser.error("Provide the installed MLX checkpoint directory as --model")
    if args.prompt:
        prompt = args.prompt.read_text(encoding="utf-8")
    else:
        prompt = "Collect the requested Networkx Wise statements and verify the quarterly archive."
    skill = (args.student_skill or SKILL / "references/local-model.md").read_text(encoding="utf-8")
    if args.month:
        inventory = "Requested exact months: " + ", ".join(args.month)
    else:
        today = datetime.now(ZoneInfo("Europe/Bratislava")).date()
        year = args.year_dir.name
        listed = set()
        for path in args.sources.iterdir():
            match = re.search(r"_(\d{4}-\d{2})-01_", path.name)
            if match:
                listed.add(match[1])
        inventory = (f"Today is {today} in Europe/Bratislava. Accounting year: {year}. "
                     f"Replay input months: {', '.join(sorted(listed))}.")
    messages = [{"role": "system", "content": CONTRACT + "Permitted collection operation: " + operation},
                {"role": "user", "content": "\n\n".join((prompt, skill, inventory))}]
    with (Path(tempfile.gettempdir()) / f"skill-distill-wise-{os.getuid()}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return run(args, messages)


if __name__ == "__main__":
    sys.exit(main())
