#!/usr/bin/env python3
"""Read the native gateway descriptors and exercise available C++ compilers."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)


def compile_and_run(compiler, out, run=True):
    cmd = [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror",
           "-I", os.path.join(ROOT, "include"),
           os.path.join(ROOT, "tests", "cpp", "interfaces_test.cpp"),
           "-o", out]
    build = subprocess.run(cmd, capture_output=True, text=True)
    result = {"compiler": compiler, "build_exit": build.returncode,
              "build_stderr": build.stderr.strip()[:300]}
    if build.returncode == 0 and run:
        exe = subprocess.run([out], capture_output=True, text=True)
        result["run_exit"] = exe.returncode
        result["run_stdout"] = exe.stdout.strip().splitlines()
    return result


def main():
    tmp = tempfile.mkdtemp(prefix="concordia-interfaces-")
    results = {"descriptors": json.loads(subprocess.check_output([os.environ.get("PULSAR_CONCORDIA", "pulsar-concordia"), "interfaces"])), "builds": []}
    if shutil.which("g++"):
        results["builds"].append(compile_and_run(
            "g++", os.path.join(tmp, "interfaces_test")))
    mingw = shutil.which("x86_64-w64-mingw32-g++")
    if mingw:
        # Cross-compile for Windows PE; cannot execute it in the VM.
        results["builds"].append(compile_and_run(
            mingw, os.path.join(tmp, "interfaces_test.exe"), run=False))
    results["msvc"] = "not exercised by this script"
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
