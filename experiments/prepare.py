#!/usr/bin/env python3
"""Build a benchmark-only copy. Never edit the parent application's sources."""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess

WIKI = Path(__file__).resolve().parents[1]


def clean_env():
    # HPX exception diagnostics can dump the entire environment. Do not expose
    # credentials inherited from an interactive shell in archival raw logs.
    return {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG", "SDKROOT")
            if k in os.environ}


def capture(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, env=clean_env())
    return (p.stdout + p.stderr).strip()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=WIKI.parent)
    p.add_argument("--hpx-prefix", type=Path, required=True)
    args = p.parse_args()
    repo, prefix = args.repo.resolve(), args.hpx_prefix.resolve()
    source = repo / "matrix_vector_product/src/matrix_vector_product.cpp"
    original = source.read_text()
    anchor = """        [&](boost::uint64_t b)
        {                
                std::shared_ptr<block_component> A_ptr ="""
    replacement = anchor.replace("                std::shared_ptr", "                rand_double rd(low, high);\n                std::shared_ptr")
    if original.count(anchor) != 1:
        raise RuntimeError("Source changed: review the initialization patch before proceeding")
    patched = original.replace(anchor, replacement)
    build = WIKI / ".build"
    data = WIKI / "data"
    build.mkdir(exist_ok=True)
    data.mkdir(exist_ok=True)
    generated = build / "matrix_vector_benchmark.cpp"
    generated.write_text(patched)
    (data / "benchmark-only.patch").write_text("".join(difflib.unified_diff(
        original.splitlines(True), patched.splitlines(True),
        fromfile="a/matrix_vector_product/src/matrix_vector_product.cpp",
        tofile="b/matrix_vector_product/src/matrix_vector_product.cpp")))
    commands = [
        ["cmake", "-S", str(WIKI / "experiments"), "-B", str(build),
         "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_PREFIX_PATH={prefix}",
         f"-DBENCHMARK_SOURCE={generated}"],
        ["cmake", "--build", str(build), "--parallel", "2"],
    ]
    logs = []
    for cmd in commands:
        result = subprocess.run(cmd, capture_output=True, text=True, env=clean_env())
        logs.append("$ " + " ".join(cmd) + "\n" + result.stdout + result.stderr)
        (data / "build.log").write_text("\n".join(logs))
        result.check_returncode()
    exe = build / "matrix_vector_benchmark"
    metadata = {
        "platform": platform.platform(),
        "cpu": capture("sysctl", "-n", "machdep.cpu.brand_string"),
        "hardware": capture("sysctl", "hw.physicalcpu", "hw.logicalcpu", "hw.memsize",
                            "hw.perflevel0.physicalcpu", "hw.perflevel1.physicalcpu"),
        "os": capture("sw_vers"),
        "compiler": capture("c++", "--version"),
        "cmake": capture("cmake", "--version"),
        "python": platform.python_version(),
        "repo_commit": capture("git", "-C", str(repo), "rev-parse", "HEAD"),
        "source_sha256": hashlib.sha256(original.encode()).hexdigest(),
        "benchmark_source_sha256": hashlib.sha256(patched.encode()).hexdigest(),
        "binary_sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
        "hpx_version": capture(str(exe), "--hpx:version"),
        "hpx_prefix": str(prefix),
        "build_commands": commands,
        "affinity": "--hpx:bind=none; OS scheduling; no core-type pinning",
        "idle_rate": "Unavailable: installed HPX_WITH_THREAD_IDLE_RATES=OFF",
        "patch": "One block-private RNG inside parallel initialization; no kernel/timing changes",
    }
    cache = prefix / "lib/cmake/HPX/HPXCacheVariables.cmake"
    if cache.exists():
        metadata["hpx_relevant_config"] = [line for line in cache.read_text().splitlines()
            if any(x in line for x in ("HPX_WITH_THREAD_IDLE_RATES ", "HPX_WITH_CXX_STANDARD ",
                                       "HPX_WITH_DISTRIBUTED_RUNTIME ", "HPX_WITH_NETWORKING "))]
    (data / "environment.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(exe)


if __name__ == "__main__":
    main()
