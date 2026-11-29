"""Launch existing distill runs with the upstream three-trial tmux runner."""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["trial", "status", "evidence", "report"])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--iter", type=int)
    args = ap.parse_args()
    env = dict(os.environ)
    env["PATH"] = "/opt/homebrew/bin:" + env.get("PATH", "")
    for run in args.runs:
        cmd = [sys.executable, str(ROOT / "skills/skill-distill/scripts/distill.py"), args.action, str(run)]
        if args.iter:
            cmd += ["--iter", str(args.iter)]
        subprocess.run(cmd, env=env, check=True)


if __name__ == "__main__":
    main()
