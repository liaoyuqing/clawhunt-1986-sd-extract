"""Reverse controls: mutate one rule at a time and prove the matching test goes red.

Each case copies the repository source into a scratch directory, applies one
textual mutation that breaks a single post-processing rule, runs the AC test
that is supposed to catch it, and records the outcome. A mutation that leaves
the test green means the test is not actually enforcing that rule.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PY = sys.executable

CASES = [
    {
        "id": "M1", "ac": "AC1",
        "target": "src/sd_extract/postprocess.py",
        "old": "if not taxonomy.is_valid_code(code):",
        "new": "if False:",
        "test": "tests/test_postprocess_dictionary.py::test_dropped_codes",
        "why": "dictionary check removed: an out-of-dictionary code would reach the payload",
    },
    {
        "id": "M2", "ac": "AC2",
        "target": "src/sd_extract/postprocess.py",
        "old": "        if not is_grounded(evidence, source_text):",
        "new": "        if False:",
        "test": "tests/test_evidence_grounding.py::test_evidence_not_substring_clears_field",
        "why": (
            "field-level evidence grounding removed (first occurrence, which is the "
            "grounding-first branch): fabricated evidence would survive instead of "
            "clearing the whole field"
        ),
    },
    {
        "id": "M3", "ac": "AC3",
        "target": "src/sd_extract/service.py",
        "old": "    for _ in range(2):",
        "new": "    for _ in range(1):",
        "test": "tests/test_schema_retry.py::test_schema_retry_then_failed",
        "why": "retry dropped: the validator error would never be sent back to the gateway",
    },
    {
        "id": "M4", "ac": "AC4",
        "target": "src/sd_extract/stubs/review_queue.py",
        "old": "        self.l1.append(record)",
        "new": "        self.l1.append(record)\n        self.l1.append(record)",
        "test": "tests/test_review_queue.py::test_l1_record_created",
        "why": "double enqueue: two L1 records for one extraction instead of exactly one",
    },
    {
        "id": "M5", "ac": "AC5",
        "target": "src/sd_extract/service.py",
        "old": "        result = postprocess(",
        "new": (
            "        session.add(TagLink(org_id=ctx.org_id, site_id=ctx.site_id, "
            "created_by=ctx.created_by, item_id=item.id, extract_id=item.id, "
            "tag_code=\"SUP-PRIVATE-OFFICE\", approved_by=\"ai\"))\n"
            "        result = postprocess("
        ),
        "test": "tests/test_tag_link_gate.py::test_no_tag_link_before_review",
        "why": "tag_link written on the extraction path: a tag would exist before review",
        "prelude": {
            "target": "src/sd_extract/service.py",
            "old": "from .models import AiExtract, ReviewL1, SdItem",
            "new": "from .models import AiExtract, ReviewL1, SdItem, TagLink",
        },
    },
]


def run_case(case):
    work = Path(tempfile.mkdtemp(prefix=f"revctl_{case['id']}_")) / "repo"
    shutil.copytree(REPO, work, ignore=shutil.ignore_patterns("docs", ".git", "__pycache__", ".pytest_cache"))
    prelude = case.get("prelude")
    if prelude:
        path = work / prelude["target"]
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace(prelude["old"], prelude["new"], 1), encoding="utf-8")
    path = work / case["target"]
    text = path.read_text(encoding="utf-8")
    if case["old"] not in text:
        return {**case, "applied": False, "outcome": "MUTATION_NOT_APPLIED"}
    path.write_text(text.replace(case["old"], case["new"], 1), encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(work / "src")
    env.pop("SD_TEST_DB_URL", None)
    proc = subprocess.run(
        [PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", case["test"]],
        cwd=str(work),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    out = proc.stdout or ""
    errtext = proc.stderr or ""
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    err = [ln for ln in errtext.strip().splitlines() if ln.strip()][-1:]
    return {
        **case,
        "applied": True,
        "exit_code": proc.returncode,
        "last_line": lines[-1] if lines else (err[0] if err else ""),
        "outcome": "RED_AS_EXPECTED" if proc.returncode != 0 else "STILL_GREEN_LEAK",
    }


def main():
    rows = [run_case(c) for c in CASES]
    for row in rows:
        print(
            f"{row['id']} {row['ac']} {row['outcome']} exit={row.get('exit_code')} "
            f"| {row.get('last_line', '')}"
        )
    leaks = [r for r in rows if r["outcome"] != "RED_AS_EXPECTED"]
    out = Path(__file__).resolve().parent / "reverse-controls.log"
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print("RESULT:", "OK" if not leaks else f"LEAK {len(leaks)}")
    return 0 if not leaks else 1


if __name__ == "__main__":
    sys.exit(main())