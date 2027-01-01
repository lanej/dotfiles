#!/usr/bin/env python3
"""Measure matched document renders and preview dispatch with simulated graphics.

Run after installing the rich-preview set. The native-only option is for
execution environments that prohibit named Unix sockets. No terminal paint
latency is included, and timings are descriptive rather than CI gates.
"""
import argparse
import json
import math
import os
from pathlib import Path
import runpy
import statistics
import subprocess
import tempfile
import time
from unittest.mock import patch

import preview_worker

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = """# Preview routing

Selection {index:04d}: render documents without leaving the terminal.

| Format | Renderer | Fallback |
| --- | --- | --- |
| Markdown | Takumi | Source |
| HTML | Takumi | Source |
| PDF | Poppler | Text |

```sh
dotfiles-preview render -o note.png -- note.md
```

> Keep the source available.
"""


def report(label, values):
    ordered = sorted(values)
    print(f"{label:29} {statistics.median(values):7.1f} median  "
          f"{ordered[math.ceil(.95 * len(values)) - 1]:7.1f} p95  "
          f"{max(values):7.1f} max  n={len(values)}", flush=True)


def measure_native(resources, template, iterations):
    node, modules, font = resources
    script = f"""
import {{createDocumentRenderer}} from {json.dumps((ROOT / 'scripts/preview-worker.mjs').as_uri())};
import {{performance}} from 'node:perf_hooks';
const [modules, font, n] = process.argv.slice(1);
let input = '';
for await (const chunk of process.stdin) input += chunk;
const request = JSON.parse(input);
const render = await createDocumentRenderer(modules, font);
let times = [];
for (let i = 0; i <= Number(n); i++) {{
  const data = request.data.replace('0000', String(i).padStart(4, '0'));
  const start = performance.now();
  const png = await render({{...request, data}});
  if (png.subarray(0,4).toString('hex') !== '89504e47') throw new Error('no PNG');
  times.push(performance.now() - start);
}}
console.log(JSON.stringify(times));
"""
    request = {"kind": "markdown", "data": FIXTURE.format(index=0), "width": 720,
               "height": 580, "template": template}
    result = subprocess.run([node, "--input-type=module", "-e", script, str(modules), str(font),
                             str(iterations)], input=json.dumps(request), text=True,
                            capture_output=True, check=True, timeout=120)
    times = json.loads(result.stdout)
    report("Native worker first render", times[:1])
    report("Native worker resident", times[1:])


def measure_preview(root, iterations, native_only):
    # The transport still receives a real rendered file, but does not paint
    # terminal cells. All other dispatch/parse/render/cache code is real.
    kitten = root / "kitten"
    kitten.write_text("#!/bin/sh\nfor arg do last=$arg; done\n[ -s \"$last\" ] || exit 1\nprintf 'preview png\\n'\n")
    kitten.chmod(0o700)
    env = {**os.environ, "PATH": str(root) + os.pathsep + os.environ["PATH"],
           "DOTFILES_PREVIEW_GRAPHICS": "kitty", "FZF_PREVIEW_COLUMNS": "73", "FZF_PREVIEW_LINES": "30"}
    env.pop("NO_COLOR", None)
    source = root / "fixture.md"
    cmd = [str(ROOT / "bin/dotfiles-preview"), "path", "--", str(source)]
    modes = ["off"] if native_only else ["off", "auto"]
    for mode in modes:
        cache = root / mode
        execution = {**env, "DOTFILES_PREVIEW_WORKER": mode, "XDG_CACHE_HOME": str(cache)}

        def invoke(index):
            source.write_text(FIXTURE.format(index=index))
            start = time.perf_counter()
            result = subprocess.run(cmd, env=execution, capture_output=True, timeout=10)
            elapsed = (time.perf_counter() - start) * 1000
            if result.returncode or result.stdout != b"preview png\n":
                raise RuntimeError("preview did not reach graphics boundary: " + repr(result.stdout[:100]))
            return elapsed

        try:
            first = invoke(0)
            if mode == "auto":
                report("Preview worker startup", [first])
            misses, hits = [], []
            for index in range(1, iterations + 1):
                misses.append(invoke(index))
                hits.append(invoke(index))
            label = "CLI" if mode == "off" else "Worker"
            report(f"{label} preview cache miss", misses)
            report(f"{label} preview cache hit", hits)
        finally:
            with patch.dict(os.environ, execution):
                resources = preview_worker.worker_resources()
                if resources:
                    preview_worker.stop(resources)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=20)
    parser.add_argument("--native-only", action="store_true",
                        help="skip named-socket worker dispatch; still measure native rendering and CLI dispatch")
    args = parser.parse_args()
    if not 1 <= args.iterations <= 100:
        parser.error("iterations must be between 1 and 100")
    resources = preview_worker.worker_resources()
    if not resources:
        parser.error("install the rich-preview tool set before benchmarking")
    os.environ.setdefault("DOTFILES_THEME_DIR", str(ROOT / "design-system/generated"))
    template = runpy.run_path(str(ROOT / "scripts/rich-preview.py"))["markdown_template"](resources[2])
    print("720 x 580 px Markdown with code and table; wall-clock ms; graphics transport simulated", flush=True)
    measure_native(resources, template, args.iterations)
    with tempfile.TemporaryDirectory() as work:
        measure_preview(Path(work), args.iterations, args.native_only)


if __name__ == "__main__":
    main()
