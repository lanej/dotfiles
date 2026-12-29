"""Run inside an isolated live Zellij pane. Compare two release helpers."""
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time


def run(binary, args, env):
    start = time.perf_counter_ns()
    output = subprocess.check_output([binary, *args], env=env, timeout=6)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    if args[0] == "context":
        assert json.loads(output)["status"] == "available", output
    if args[0] == "pane":
        assert output.strip(), "empty screen"
    return elapsed


def benchmark(before, after):
    results = {}
    with tempfile.TemporaryDirectory() as temp:
        # Count actual execs off the timed path, including calls via utility wrappers.
        shim = Path(temp) / "zellij"
        shim.write_text('#!/bin/sh\necho called >> "$CALLS"\nexec "$REAL_ZELLIJ" "$@"\n')
        shim.chmod(0o755)
        calls = Path(temp) / "calls"
        env = dict(os.environ, PATH=temp + ":" + os.environ["PATH"], CALLS=str(calls),
                   REAL_ZELLIJ=shutil.which("zellij"))
        ps_calls = Path(temp) / "ps-calls"
        ps = Path(temp) / "ps"
        ps.write_text('#!/bin/sh\necho called >> "$PS_CALLS"\nexec "$REAL_PS" "$@"\n')
        ps.chmod(0o755)
        env.update(PS_CALLS=str(ps_calls), REAL_PS=shutil.which("ps"))
        for args in (["navigate", "left"], ["context", "inspect", "--json"],
                     ["pane", "capture", "--pane", os.environ["ZELLIJ_PANE_ID"]]):
            stats = {}
            binaries = {"before": before, "after": after} if before else {"after": after}
            samples = {k: [] for k in binaries}
            for key, binary in binaries.items():
                calls.write_text("")
                ps_calls.write_text("")
                run(binary, args, env)
                count = len(calls.read_text().splitlines())
                assert (count > 0 if key == "before" else count == 0), (args, key, count)
                probes = len(ps_calls.read_text().splitlines())
                if args[0] == "navigate" and key == "after":
                    assert probes == 0, "Navigation invoked ps"
                stats[key] = {"execs": count, "ps": probes}
            results[args[0]] = stats
            if not before:
                continue
            for i in range(32):
                for key in (binaries if i % 2 else reversed(binaries)):
                    ms = run(binaries[key], args, os.environ)
                    if i >= 2:
                        samples[key].append(ms)
            for key, values in samples.items():
                stats[key].update(n=len(values), median_ms=round(statistics.median(values), 3),
                                  p95_ms=round(sorted(values)[math.ceil(.95 * len(values))-1], 3))
    return results


if __name__ == "__main__":
    print(json.dumps(benchmark(*sys.argv[1:])))
