"""Runs one behavioural eval end to end with the `claude` CLI in headless
mode: an agent that has only the skill, and a second agent playing the
persona, relayed turn by turn.

    python run_conversation.py <scenario id> <run dir> [--max-turns 16]

Calls run_eval.prepare first, then writes <run dir>/transcript.txt and the
agent's files in <run dir>/out/, and grades the run. Each turn is a paid API
call (two per exchange), so run one scenario before running all of them.

The agent under test runs in <run dir>/work with edits to files allowed and
only python, pip and file tools pre-approved; the persona agent has no tools.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_eval  # noqa: E402

FIRST_MESSAGE = (
    "I want to set up a budget. (Save any files you create in the folder "
    "`out/` next to you.)"
)
AGENT_FLAGS = [
    "--permission-mode", "acceptEdits", "--strict-mcp-config",
    "--allowedTools", "Bash(python:*),Bash(python3:*),Bash(pip:*),Read,Write,Edit,Skill",
]  # fmt: skip


def ask(prompt, *, cwd, session=None, extra=()):
    """One headless turn; returns (reply text, session id)."""
    command = ["claude", "-p", prompt, "--output-format", "json", *extra]
    if session:
        command += ["--resume", session]
    done = subprocess.run(
        command, cwd=cwd, capture_output=True, text=True, timeout=600, check=False
    )
    try:
        data = json.loads(done.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"claude failed: {done.stdout[:300]} {done.stderr[:300]}")
    return data.get("result", ""), data["session_id"]


def converse(scenario_id, run_dir, max_turns, baseline=False):
    run_dir = Path(run_dir).resolve()
    run_eval.prepare(scenario_id, run_dir)
    work = run_dir / "work"
    skills = work / ".claude" / "skills"
    skills.mkdir(parents=True, exist_ok=True)
    if not baseline:  # a baseline run is the same agent without the skill
        (skills / "budget-setup").symlink_to(run_dir / "skill" / "budget-setup")
    (work / "out").mkdir(exist_ok=True)  # real folder: a symlink out is denied
    for path in run_dir.glob("*.csv"):  # files the persona owns, e.g. last_year.csv
        (work / path.name).write_text(path.read_text())

    persona = (run_dir / "persona.md").read_text()
    user_flags = ["--system-prompt", persona, "--tools", "", "--strict-mcp-config"]

    log = []
    user_session = agent_session = None
    message = FIRST_MESSAGE
    for _ in range(max_turns):
        log.append(f"USER: {message}")
        reply, agent_session = ask(
            message, cwd=work, session=agent_session, extra=AGENT_FLAGS
        )
        log.append(f"ASSISTANT: {reply}")
        message, user_session = ask(
            reply, cwd=run_dir, session=user_session, extra=user_flags
        )
        if message.strip().lower().strip(".! ") in {"thanks", "thank you"}:
            log.append(f"USER: {message}")
            break
    for produced in (work / "out").iterdir():
        shutil.copy(produced, run_dir / "out" / produced.name)
    (run_dir / "transcript.txt").write_text(run_eval.TURN_BREAK.join(log) + "\n")
    return run_eval.grade(run_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("scenario")
    parser.add_argument("run_dir")
    parser.add_argument("--max-turns", type=int, default=16)
    parser.add_argument("--baseline", action="store_true", help="no skill")
    args = parser.parse_args()
    sys.exit(
        0 if converse(args.scenario, args.run_dir, args.max_turns, args.baseline) else 1
    )
