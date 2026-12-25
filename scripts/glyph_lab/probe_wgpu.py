"""Train both small baselines, then check encoder inference on CPU and GPU."""

import argparse
import json
import math
import subprocess
from pathlib import Path

from replay_inverse import INPUTS, ROOT, build, check_file, measure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    source = "glyphwiki/dump_newest_only.txt"
    parser.add_argument(
        "--dump", type=Path, default=ROOT / "work/type-lab/sources" / source
    )
    parser.add_argument(
        "--vram", type=Path, help="optional device mem_info_vram_used file"
    )
    args = parser.parse_args()
    check_file(args.dump, INPUTS[source])
    release = build("--bin", "moji-kage-ai", "--example", "glyph_backend")
    cli = release / "moji-kage-ai"
    root = args.output
    root.mkdir(parents=True, exist_ok=False)
    for model, expected in (("encoder", 256), ("stroke", 242)):
        cmd = [
            cli,
            "train",
            "--dump",
            args.dump,
            "--model",
            model,
            "--device",
            "wgpu",
            "--max-samples",
            "256",
            "--batch-size",
            "16",
            "--epochs",
            "3",
            "--holdout-per-script",
            "6",
            "--out",
            root / f"{model}.bpk",
        ]
        stats = measure(cmd, root / f"{model}.log", args.vram)
        metrics = json.loads((root / f"{model}.metrics.json").read_text())
        losses = metrics["epoch_losses"]
        if (
            metrics["num_samples"] != expected
            or metrics["device"] != "wgpu"
            or len(losses) != 3
            or not all(math.isfinite(x) for x in losses)
        ):
            raise ValueError(f"unexpected training result for {model}")
        print(json.dumps({"model": model, **stats, "losses": losses}), flush=True)

    checkpoint = root / "encoder.bpk"
    subprocess.run([release / "examples/glyph_backend", checkpoint], check=True)
    index = subprocess.check_output(
        [
            cli,
            "index-glyphwiki",
            "--dump",
            args.dump,
            "--max-entries",
            "32",
            "--encoder-model",
            checkpoint,
            "--out",
            root / "encoder.mki",
        ]
    )
    if json.loads(index)["indexed_entries"] != 32:
        raise ValueError("incomplete encoder index")


if __name__ == "__main__":
    main()
