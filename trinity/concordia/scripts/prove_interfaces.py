#!/usr/bin/env python3
"""Hardware interface contract proof: Python descriptors refuse
explicitly, C++ header compiles+links+runs with g++ and (if present)
MinGW cross-compiler targeting Windows. MSVC is NOT available in the
VM: that limitation is printed, not hidden. No hardware media is
produced or simulated by this script."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)
from concordia.interfaces import describe_all  # noqa: E402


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
    results = {"descriptors": describe_all(), "builds": []}
    if shutil.which("g++"):
        results["builds"].append(compile_and_run(
            "g++", os.path.join(tmp, "interfaces_test")))
    mingw = shutil.which("x86_64-w64-mingw32-g++")
    if mingw:
        # Cross-compile for Windows PE; cannot execute it in the VM.
        results["builds"].append(compile_and_run(
            mingw, os.path.join(tmp, "interfaces_test.exe"), run=False))
    results["msvc"] = ("not available in this VM; header uses only "
                       "C++17 stdlib, no POSIX/Windows API -- MSVC "
                       "compile remains to verify on the Windows PC")
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
