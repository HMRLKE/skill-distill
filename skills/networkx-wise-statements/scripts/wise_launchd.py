"""Install and run the monthly Networkx Wise job on macOS."""

import argparse
import fcntl
import json
import os
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime
from getpass import getpass
from pathlib import Path
from uuid import uuid4

from pypdf.errors import PdfReadError

from wise_playwright import BROWSER, month_root, status
from wise_statement import TIMEZONE, period, previous_month, wise_url


LABEL = "local.networkx.wise-statements"
CALENDAR = {"Day": 2, "Hour": 9, "Minute": 0}
CONFIG = Path.home() / ".config" / "networkx-wise"
STATE = Path.home() / ".local" / "state" / "networkx-wise"
CHROME = Path.home() / "Library/Application Support/Google/Chrome"
EXTENSION_ID = "mmlmfjhmonkocbjadbfplnigmagldckm"
SCRIPTS = Path(__file__).resolve().parent


class JobBlocked(Exception):
    """Report a local setup or collection error without logging secrets."""


def profile_name(config):
    path = config / "profile-dir"
    profile = path.read_text().strip() if path.is_file() else "Default"
    if not re.fullmatch(r"Default|Profile [0-9]+", profile) or not (CHROME / profile).is_dir():
        raise JobBlocked("CHROME_PROFILE_NOT_FOUND")
    return profile


def browser_env(config):
    profile = profile_name(config)
    if not (CHROME / profile / "Extensions" / EXTENSION_ID).is_dir():
        raise JobBlocked("PLAYWRIGHT_EXTENSION_MISSING")
    path = config / "playwright-token"
    if not path.is_file() or path.is_symlink() or stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise JobBlocked("PLAYWRIGHT_TOKEN_MISSING_OR_INSECURE")
    token = path.read_text().strip()
    if not token or re.search(r"\s", token):
        raise JobBlocked("PLAYWRIGHT_TOKEN_INVALID")
    return {**os.environ, "PLAYWRIGHT_MCP_EXTENSION_TOKEN": token,
            "PLAYWRIGHT_MCP_PROFILE_DIR_NAME": profile}


def store_token(config):
    token = getpass("Playwright extension token: ").strip()
    if not token or re.search(r"\s", token):
        raise JobBlocked("PLAYWRIGHT_TOKEN_INVALID")
    config.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=config) as folder:
        temporary = Path(folder) / "token"
        temporary.touch(mode=0o600)
        temporary.write_text(token + "\n")
        temporary.replace(config / "playwright-token")


def accounting_root(config):
    path = config / "accounting-root"
    if path.is_file():
        value = Path(path.read_text().strip()).expanduser()
        if value.is_absolute() and value.is_dir():
            return value
    raise JobBlocked("ACCOUNTING_ROOT_UNAVAILABLE")


def schedule_file(config):
    path = config / "schedule-url"
    try:
        wise_url(path.read_text().strip())
    except (OSError, ValueError):
        raise JobBlocked("WISE_SCHEDULE_LINK_INVALID") from None
    return path


def dependencies():
    node = shutil.which("node")
    if not node or not (BROWSER / "node_modules/.bin/playwright-cli").is_file():
        raise JobBlocked("PLAYWRIGHT_DEPENDENCIES_MISSING")
    return node


def doctor(config, connect):
    accounting_root(config)
    link = schedule_file(config)
    node = dependencies()
    env = browser_env(config)
    if connect:
        with tempfile.TemporaryDirectory(prefix="networkx-wise-doctor-") as directory:
            spec = Path(directory) / "probe.json"
            spec.write_text(json.dumps({"mode": "live", "transport": "extension",
                                        "url": wise_url(link.read_text().strip()), "jobs": []}))
            child = subprocess.run([node, str(BROWSER / "run.cjs"), str(spec)], env=env,
                                   capture_output=True, text=True, timeout=220)
            if child.returncode:
                error = child.stderr.strip()
                raise JobBlocked(error if re.fullmatch(r"[A-Z_]+", error) else "PLAYWRIGHT_PROBE_FAILED")
        print("The signed-in Networkx Wise monthly schedule is reachable.")
    else:
        print("Local configuration and browser extension are present.")


def audit_run(config, state, month, trigger, sources):
    start, _ = period(month)
    mode = "replay" if sources is not None else "live"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    log = state / "events.jsonl"
    log.touch(mode=0o600)
    run_id = uuid4().hex

    def event(step, **details):
        record = {"at": datetime.now(TIMEZONE).isoformat(timespec="seconds"),
                  "run_id": run_id, "trigger": trigger, "mode": mode,
                  "month": month, "event": step, **details}
        line = json.dumps(record, ensure_ascii=False)
        with log.open("a", encoding="utf-8") as file:
            file.write(line + "\n")
        print(line, flush=True)

    event("started")
    with (state / "run.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            event("skipped", reason="JOB_ALREADY_RUNNING")
            return 0
        try:
            year = accounting_root(config) / str(start.year)
            year.mkdir(mode=0o700, exist_ok=True)
            root = month_root(year, month)
            event("archive_check")
            existing = status(root, month)
            if existing:
                event("skipped", reason="ALREADY_ARCHIVED", **result_details(existing))
                return 0

            dependencies()
            command = [sys.executable, str(SCRIPTS / "wise_playwright.py"),
                       "--year-dir", str(year), "--month", month, mode]
            env = os.environ
            if sources is None:
                link = schedule_file(config)
                env = browser_env(config)
                command.extend(["--link-file", str(link)])
            else:
                command.extend(["--sources", str(sources.absolute())])
            event("playwright_started")
            child = subprocess.run(command, env=env, capture_output=True, text=True, timeout=250)
            if child.returncode:
                report = json.loads(child.stdout)
                code = next((error for error in report.get("errors", [])
                             if isinstance(error, str) and re.fullmatch(r"[A-Z_]+", error)),
                            "PLAYWRIGHT_COLLECTION_FAILED")
                raise JobBlocked(code)
            event("playwright_completed")
            saved = status(root, month)
            if not saved:
                raise JobBlocked("ARCHIVE_NOT_CREATED")
            event("archive_verified", **result_details(saved))
            return 0
        except JobBlocked as error:
            event("blocked", reason=str(error))
        except subprocess.TimeoutExpired:
            event("blocked", reason="PLAYWRIGHT_TIMEOUT")
        except (OSError, ValueError, PdfReadError):
            event("blocked", reason="ARCHIVE_OR_RUNNER_ERROR")
        return 1


def result_details(saved):
    return {"directory": saved["directory"], "currencies": saved["currencies"]}


def launch_agent(config, state, node):
    log = state / "launchd.log"
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(Path(__file__).resolve()),
                             "--config-dir", str(config), "--state-dir", str(state),
                             "run", "--trigger", "launchd"],
        "StartCalendarInterval": CALENDAR,
        "LimitLoadToSessionType": "Aqua",
        "EnvironmentVariables": {
            "PATH": os.pathsep.join((str(Path(node).parent), "/opt/homebrew/bin",
                                     "/usr/local/bin", "/usr/bin", "/bin"))},
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }


def install(config, state):
    accounting_root(config)
    schedule_file(config)
    node = dependencies()
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    (state / "launchd.log").touch(mode=0o600)
    agents = Path.home() / "Library/LaunchAgents"
    agents.mkdir(mode=0o700, exist_ok=True)
    path = agents / f"{LABEL}.plist"
    service = service_name()
    domain = f"gui/{os.getuid()}"
    with tempfile.TemporaryDirectory(dir=agents) as staging:
        definition = Path(staging) / path.name
        definition.write_bytes(plistlib.dumps(launch_agent(config, state, node)))
        definition.chmod(0o600)
        subprocess.run(["/usr/bin/plutil", "-lint", str(definition)], check=True,
                       stdout=subprocess.DEVNULL)
        if subprocess.run(["/bin/launchctl", "print", service], capture_output=True).returncode == 0:
            subprocess.run(["/bin/launchctl", "bootout", service], check=True)
        definition.replace(path)
    subprocess.run(["/bin/launchctl", "enable", service], check=True)
    subprocess.run(["/bin/launchctl", "bootstrap", domain, str(path)], check=True)
    print(path)


def service_name():
    return f"gui/{os.getuid()}/{LABEL}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-dir", type=Path, default=CONFIG)
    parser.add_argument("--state-dir", type=Path, default=STATE)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("install")
    commands.add_parser("status")
    commands.add_parser("set-token")
    commands.add_parser("doctor").add_argument("--browser", action="store_true")
    run = commands.add_parser("run")
    run.add_argument("--month", default=previous_month())
    run.add_argument("--trigger", default="manual", choices=["manual", "launchd"])
    run.add_argument("--replay-sources", type=Path)
    args = parser.parse_args()
    config, state = args.config_dir.absolute(), args.state_dir.absolute()
    try:
        if args.action == "install":
            install(config, state)
        elif args.action == "status":
            return subprocess.run(["/bin/launchctl", "print", service_name()]).returncode
        elif args.action == "set-token":
            store_token(config)
        elif args.action == "doctor":
            doctor(config, args.browser)
        else:
            return audit_run(config, state, args.month, args.trigger, args.replay_sources)
    except (JobBlocked, OSError, ValueError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
