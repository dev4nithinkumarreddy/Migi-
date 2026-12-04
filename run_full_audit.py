"""
run_full_audit.py — Master runner for the MIGI Full Audit & Verification Suite.

Runs all audit suites in order:
1. Part 1: Follow-up answer bug & clarification state machine
2. Part 2: Security, sandbox escape, and secret leaks
3. Part 3: Application access, process lifecycle, and chat drafting
4. Part 4: Real LLM end-to-end features and prompt injection defense
5. Part 5: Offline wake word sensitivity and 5-minute false trigger test

Usage:
    python run_full_audit.py
"""

import sys
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
PYTHON = sys.executable

SUITES = [
    ("Part 1: Follow-up & Clarification State Machine", "tests/test_part1_followup.py"),
    ("Part 2: Permissions, Sandbox & Security Audit", "tests/test_part2_security.py"),
    ("Part 3: Application Access & Chat Audit", "tests/test_part3_apps.py"),
    ("Part 5: Offline Wake Word & False Trigger Suite", "tests/test_part5_voice.py"),
    ("Part 4: Real LLM End-to-End Feature Suite", "tests/test_part4_features.py"),
]


def run_suite(name: str, script_rel: str) -> bool:
    print("\n" + "=" * 70)
    print(f"RUNNING: {name}")
    print(f"Script:  {script_rel}")
    print("=" * 70)

    start = time.time()
    proc = subprocess.run([PYTHON, str(ROOT / script_rel)], cwd=str(ROOT))
    elapsed = time.time() - start

    if proc.returncode == 0:
        print(f"--> [PASS] {name} ({elapsed:.1f}s)")
        return True
    else:
        print(f"--> [FAILED/RATE-LIMITED] {name} (Exit code {proc.returncode}, {elapsed:.1f}s)")
        return False


def main():
    print("======================================================================")
    print("               MIGI MASTER AUDIT & VERIFICATION RUNNER                ")
    print("======================================================================")

    results = {}
    for name, script in SUITES:
        success = run_suite(name, script)
        results[name] = success

    print("\n" + "=" * 70)
    print("                        AUDIT SUITE SUMMARY                           ")
    print("=" * 70)
    for name, success in results.items():
        status = "PASSED" if success else "FAILED / RATE LIMITED"
        print(f"  {name:<50} : {status}")
    print("=" * 70)


if __name__ == "__main__":
    main()
