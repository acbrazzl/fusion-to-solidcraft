#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Render the example's pictures: the rebuild after each solid step, and the mistaken record.

    python examples/bracket/render_steps.py [--out docs/images]

Needs solidcraft-cli (set SOLIDCRAFT_CLI if it is not on PATH)."""

import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
import timeline_to_solidcraft as t2s  # noqa: E402


def render(cli, commands, out, work):
    path = os.path.join(work, "prefix.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"commands": commands}, fh)
    p = subprocess.run([cli, "render", path, "--out", out, "--width", "900", "--height", "560",
                        "--overwrite"], capture_output=True, text=True, timeout=300)
    if p.returncode != 0:
        sys.exit("render failed for {}:\n{}".format(out, p.stderr))
    print("wrote", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=os.path.join(REPO, "docs", "images"))
    ap.add_argument("--cli", default=t2s.DEFAULT_CLI)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        for name, stem in (("bracket.timeline.json", "bracket"),
                           ("bracket-mistake.timeline.json", "bracket-mistake")):
            with open(os.path.join(HERE, name), encoding="utf-8") as fh:
                doc = json.load(fh)
            script, report = t2s.translate(doc)
            ends = {s["index"]: s.get("command_end") for s in report["steps"]}
            if stem == "bracket":
                # one picture per step that changes the solid
                for idx, label in ((1, "step1"), (3, "step3"), (4, "step4")):
                    render(args.cli, script["commands"][:ends[idx]],
                           os.path.join(args.out, "{}-{}.png".format(stem, label)), work)
            else:
                render(args.cli, script["commands"],
                       os.path.join(args.out, "{}.png".format(stem)), work)


if __name__ == "__main__":
    main()
