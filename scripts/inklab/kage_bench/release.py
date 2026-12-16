"""Export the public audit packet. Never copy full fonts or reference images."""

from argparse import ArgumentParser
from pathlib import Path
import shutil
from zipfile import ZipFile
from sources import hash_of
from .probe import LAB, PIN
from .book import SHEET
from .signals import single
from .weight.build import HOME
from .weight.port import PORT, PATCH
from .report import write

TARGET = Path("presets/ink-lab")
MODELS = ("uniform", "global", "stroke", "guarded", "balanced")


def copy(source, dest):
    if source.suffix in (".json", ".html"):
        s = source.read_text()
        assert not any(
            q in s
            for q in ("/home/", "file:///", "ref_png", "work/inklab", "data:image", "127.0.0.1")
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    dest.chmod(0o644)
    return dest


def packet():
    model = hash_of(HOME / "model.json")
    data = single(HOME / "balanced-render.json")
    other = single(HOME / "guard-render.json")
    assert data["sha"] == other["sha"] == model
    for group in ("example", "results"):
        for letter, row in data[group].items():
            gate = other[group][letter]
            assert row["stroke"] == gate["stroke"]
            row["guarded"] = gate["guarded"]
    files = {}
    order = {}
    for method in MODELS:
        order[method] = single(HOME / "family" / (method + ".json"))
        if method == "uniform":
            continue
        files[method] = {}
        for label in ["light", "medium"]:
            folder = HOME / "fonts" / method / label
            audit = single(folder / "audit.json")
            files[method][label] = dict(
                audit, elapsed=single(folder / "manifest.json")["total_seconds"]
            )
            for group, info in audit["tables"].items():
                for mode, entry in info["files"].items():
                    i = 0 if label == "light" else 2
                    assert entry["sha"] == order[method]["groups"][group][mode]["sha"][i]
    release = single(PORT / "results.json")
    assert set(release["results"]) == {"default", "regular", "light", "medium", "gothic"}
    assert release["patch"] == hash_of(PORT / PATCH)
    for label in ("light", "medium"):
        title = label.capitalize()
        for group in ("MJ", "GJ"):
            for suffix, mode in (("ttf", "ttf"), ("otf", "cff")):
                src = files["balanced"][label]["tables"][group]["files"][mode]
                f = release["results"][label]["files"][f"BunsenMincho-{title}-{group}.{suffix}"]
                assert f["control"] == src["sha"]
    return dict(pin=PIN, engine=data, files=files, order=order, release=release)


def build(target):
    target.mkdir(exist_ok=True, parents=True)
    assert single(HOME / "balanced-routing.json")["reviewSha"] == hash_of(LAB / "kage-review.json")
    rows = [
        copy(LAB / ("kage-" + key + ".json"), target / ("kage-" + key + ".json"))
        for key in ("checks", "parents", "review")
    ]
    for key in ("routing", "exceptions"):
        rows.append(copy(HOME / ("balanced-" + key + ".json"), target / ("kage-" + key + ".json")))
    for name in ("kage.html", "kage.png", "kage-review.png"):
        rows.append(copy(SHEET / name, target / name))
    model = target / "kage-weights"
    for name in (
        "model.json",
        "global.safetensors",
        "stroke.safetensors",
        "global-log.json",
        "stroke-log.json",
    ):
        rows.append(copy(HOME / name, model / name))
    with ZipFile(PORT / "kage-build.zip") as kit:
        assert kit.read(PATCH) == (PORT / PATCH).read_bytes() and kit.testzip() is None
    rows.append(copy(PORT / "kage-build.zip", target / "kage-build.zip"))
    weight = target / "kage-weights.json"
    write(weight, packet())
    rows.append(weight)
    write(
        target / "kage-files.json",
        dict(
            pin=PIN,
            files={
                p.relative_to(target).as_posix(): dict(sha256=hash_of(p), size=p.stat().st_size)
                for p in sorted(rows)
            },
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=TARGET)
    build(p.parse_args().out)
