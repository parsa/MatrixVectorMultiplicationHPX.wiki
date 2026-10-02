#!/usr/bin/env python3
"""Serial, randomized process-level trials; retain every successful measurement."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import re
import resource
import subprocess
import time

from prepare import WIKI, clean_env


def configurations():
    cases = []
    for workers in (1, 2, 4, 8, 10):
        for exponent in range(13):
            block_rows = 2 ** exponent
            cases.append(dict(experiment="granularity", rows=4096, columns=4096,
                              blocks=4096 // block_rows, workers=workers))
    for n in (256, 1024, 4096):
        for workers in (1, 2, 4, 6, 8, 10):
            cases.append(dict(experiment="strong", rows=n, columns=n,
                              blocks=128, workers=workers))
    # Near-square matrices; round N to a multiple of 32*p. Exactly 32 blocks
    # per worker and no dropped rows; actual work imbalance is recorded.
    for workers in (1, 2, 4, 6, 8, 10):
        multiple = 32 * workers
        n = multiple * round(2048 * math.sqrt(workers) / multiple)
        cases.append(dict(experiment="weak", rows=n, columns=n,
                          blocks=32 * workers, workers=workers))
    return cases


def run(exe, case, iterations, verbose=False):
    cmd = [str(exe), f"--rows={case['rows']}", f"--columns={case['columns']}",
           f"--num_blocks={case['blocks']}", f"--iterations={iterations}",
           f"--hpx:threads={case['workers']}", "--hpx:bind=none"]
    if verbose:
        cmd.append("--verbose")
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.perf_counter()
    proc = subprocess.run(cmd, text=True, capture_output=True, timeout=120,
                          env=clean_env())
    wall = time.perf_counter() - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    output = proc.stdout + proc.stderr
    record = dict(case, command=cmd, wall_s=wall,
                  process_cpu_s=(after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime),
                  iterations=iterations, returncode=proc.returncode, output=output)
    if proc.returncode:
        raise RuntimeError(json.dumps(record, indent=2))
    for key, label in (("avg_s", "Avg time (s):"), ("min_s", "Min time (s):"),
                       ("max_s", "Max time (s):"), ("reported_MBps", "Rate (MB/s):")):
        match = re.search(re.escape(label) + r"\s*([0-9.eE+-]+)", output)
        if not match:
            raise RuntimeError(f"Missing {label}: {output}")
        record[key] = float(match[1])
    expected = f"{case['rows']}x{case['columns']}"
    if expected not in output or record["avg_s"] <= 0:
        raise RuntimeError("Unexpected dimensions/timing: " + output)
    if verbose and ("data is wrong" in output or output.count("data is correct") != case["blocks"]):
        raise RuntimeError("Numerical verification failed: " + output)
    # Same nominal-byte model as the app; all cases here are square.
    record["nominal_bytes"] = 8 * (case["rows"] * case["columns"] + case["rows"] + case["columns"])
    record["effective_GBps"] = record["nominal_bytes"] / record["avg_s"] / 1e9
    record["whole_process_cpu_cores"] = record["process_cpu_s"] / wall
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--iterations", type=int, default=9)
    p.add_argument("--seed", type=int, default=20261002)
    p.add_argument("--pilot", action="store_true")
    args = p.parse_args()
    exe = WIKI / ".build/matrix_vector_benchmark"
    data = WIKI / "data"
    if args.pilot:
        case = dict(experiment="pilot", rows=4096, columns=4096, blocks=128, workers=4)
        r = run(exe, case, args.iterations)
        print(json.dumps(r, indent=2))
        return
    path = data / "trials.jsonl"
    if path.exists():
        raise SystemExit("trials.jsonl already exists; archive/remove it explicitly before recollecting")
    verification = []
    for workers in (1, 4, 10):
        verification.append(run(exe, dict(experiment="verification", rows=32, columns=32,
                                         blocks=8, workers=workers), 3, verbose=True))
    (data / "verification.json").write_text(json.dumps(verification, indent=2) + "\n")
    plan = [dict(case, repeat=repeat) for repeat in range(args.repeats) for case in configurations()]
    random.Random(args.seed).shuffle(plan)
    (data / "plan.json").write_text(json.dumps({
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "binary_sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
        "seed": args.seed, "iterations": args.iterations, "repeats": args.repeats,
        "order": plan,
    }, indent=2) + "\n")
    with path.open("w") as f:
        for i, case in enumerate(plan):
            record = run(exe, case, args.iterations)
            record["sequence"] = i
            record["finished_utc"] = datetime.now(timezone.utc).isoformat()
            f.write(json.dumps(record) + "\n")
            f.flush()
            print(f"{i+1}/{len(plan)} {case['experiment']} p={case['workers']} "
                  f"N={case['rows']} blocks={case['blocks']}: {record['avg_s']*1e3:.3f} ms "
                  f"(process {record['wall_s']:.2f} s)", flush=True)


if __name__ == "__main__":
    main()
