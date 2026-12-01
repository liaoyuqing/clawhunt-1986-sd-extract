"""Regenerate every evidence log as UTF-8 with a machine-readable header.

Each log starts with four lines: command / cwd / exit_code / last_line, then the
verbatim output. Written this way because PowerShell redirection defaults to
UTF-16 and the platform reads UTF-8 only.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CHECKS = REPO / "docs" / "checks"
PY = sys.executable
CHECKS.mkdir(parents=True, exist_ok=True)
LOG_LINES: list[str] = []


def record(name, args, cwd, env_extra, note):
    env = dict(os.environ)
    env.pop("SD_TEST_DB_URL", None)
    env.pop("SD_DB_URL", None)
    env.update(env_extra)
    # Decode child output as UTF-8 explicitly: the Windows console default (cp936)
    # cannot decode Chinese payloads printed by the demo scripts.
    proc = subprocess.run(
        args,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1800,
    )
    body = ((proc.stdout or "") + (proc.stderr or "")).rstrip()
    # Absolute local paths are machine-specific noise in a public repository and
    # reveal nothing useful about the delivery; replace them with markers.
    body = body.replace(str(REPO), "<repo root>")
    body = body.replace(str(Path(PY).resolve().parent.parent), "<python env>")
    # Any absolute or relative path that still names the interpreter environment
    # (drive letter optional, ".." segments allowed) is machine-specific.
    body = re.sub(
        r"(?:[A-Za-z]:)?(?:[.\\/]|\\\\)*Users[\\/][^\\/\s\"']+[\\/][.]venvs[\\/][^\\/\s\"']+",
        lambda m: "<python env>",
        body,
    )
    lines = [ln for ln in body.splitlines() if ln.strip()]
    last = lines[-1] if lines else ""
    header = [
        f"command: {note}",
        "cwd: <repo root>",
        f"exit_code: {proc.returncode}",
        f"last_line: {last}",
        "--- output ---",
    ]
    (CHECKS / f"{name}.log").write_text("\n".join(header) + "\n" + body + "\n", encoding="utf-8")
    line = f"{name}: exit={proc.returncode} last={last[:110]}"
    LOG_LINES.append(line)
    print(line)
    return proc.returncode


def main():
    results = []
    results.append(record(
        "pytest-sqlite",
        [PY, "-m", "pytest", "-p", "no:cacheprovider", "-v"],
        REPO,
        {"PYTHONPATH": str(REPO / "src"), "SD_TEST_DB_URL": ""},
        "python -m pytest -p no:cacheprovider -v   (SQLite backend, per-test temp file)",
    ))
    results.append(record(
        "pytest-pg16",
        [PY, "-m", "pytest", "-p", "no:cacheprovider", "-v"],
        REPO,
        {"PYTHONPATH": str(REPO / "src"), "SD_TEST_DB_URL": os.environ["PG16_TEST_URL"]},
        "python -m pytest -p no:cacheprovider -v   (PostgreSQL 16 backend via SD_TEST_DB_URL)",
    ))
    results.append(record(
        "alembic-downgrade",
        [PY, "-m", "alembic", "downgrade", "base"],
        REPO,
        {"PYTHONPATH": str(REPO / "src"), "SD_DB_URL": os.environ["PG16_APP_URL"]},
        "python -m alembic downgrade base   (PostgreSQL 16)",
    ))
    results.append(record(
        "alembic-upgrade",
        [PY, "-m", "alembic", "upgrade", "head"],
        REPO,
        {"PYTHONPATH": str(REPO / "src"), "SD_DB_URL": os.environ["PG16_APP_URL"]},
        "python -m alembic upgrade head   (PostgreSQL 16)",
    ))
    results.append(record(
        "schema-probe",
        [PY, "docs/checks/schema_probe.py"],
        REPO,
        {"PG16_DSN": os.environ["PG16_DSN"]},
        "python docs/checks/schema_probe.py   (information_schema + pgvector check)",
    ))
    results.append(record(
        "demo-extract",
        [PY, "samples/demo_extract.py"],
        REPO,
        {"PYTHONPATH": str(REPO / "src")},
        "python samples/demo_extract.py   (end-to-end demo on fictional data, SQLite)",
    ))
    results.append(record(
        "reverse-controls",
        [PY, "docs/checks/reverse_controls.py"],
        REPO,
        {},
        "python docs/checks/reverse_controls.py   (five mutation cases, SQLite)",
    ))
    summary = {
        "generated_by": "docs/checks/run_all.py",
        "entries": dict(zip(
            ["pytest-sqlite", "pytest-pg16", "alembic-downgrade", "alembic-upgrade", "schema-probe", "demo-extract", "reverse-controls"],
            results,
        )),
    }
    (CHECKS / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    console_lines = [line for line in LOG_LINES] + [f"ALL EXIT CODES: {results}"]
    (CHECKS / "run_all-console.txt").write_text("\n".join(console_lines) + "\n", encoding="utf-8")
    print("ALL EXIT CODES:", results)
    return 0 if all(code == 0 for code in results) else 1


if __name__ == "__main__":
    sys.exit(main())