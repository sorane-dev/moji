"""Export vetted model checkpoints, without corpora, user paths or device logs."""

import argparse
from pathlib import Path

from pan_archive import LINK, Bundle, encode
from pan_notice import ofl_notice
from pan_package import guard
from pan_plan import digest, read

LEDGER = "15c775f8ef45ae117daf68642fbe1af19364100036e79c56850f2eb7d207d70b"
ROLES = {
    "lab2/motion/projected": "Mincho displacement, including Duo MJ inference",
    "lab2/motion/spatial": "Mincho displacement for the earlier GJ subset",
    "switch-book/pan/model-gothic": "Gothic displacement",
    "lab2/detail": "Gothic style transfer initializer",
    "lab2/polish128": "GJ Gothic style transfer",
    "lab2/quad": "GJ Gothic style transfer and initializer",
    "lab2/noto-quad": "GJ Gothic style transfer",
    "lab2/wide-cff": "Gothic style transfer initializer",
    "lab2/noto-wide": "GJ Gothic style transfer",
    "switch-book/pan/refinement/warp": "Experimental Mincho warp, excluded from the released fonts",
}


def redact(row):
    # Keep training hyperparameters, per-epoch losses and parent checkpoint
    # references. The content ledger carries the corpus identifiers.
    safe = {k: v for k, v in row.items() if k not in {"input", "target", "labels", "emphasis"}}
    if safe.get("initial"):
        safe["initial"] = safe["initial"].removeprefix("work/issue-133/")
        guard(safe["initial"].startswith("lab2/"), "unexpected initializer")
    return safe


def models(src, stage):
    file = src / "recipes/models.json"
    guard(digest(file) == LEDGER, "models not reviewed")
    info = read(file)
    package = Bundle(
        "Bunsen-Models",
        "models",
        "Both",
        "training",
        "Burn checkpoints, training parameters and provenance",
    )
    archive = src / "recipes/models"
    models = {}
    for folder, note in ROLES.items():
        refs = [k for k in info["files"] if k.startswith(folder + "/") and k.endswith(".bpk")]
        guard(len(refs) == 1, "unexpected checkpoints")
        path = refs[0]
        token = info["files"][path]
        data = (archive / path).read_bytes()
        guard(b"IPAmj" not in data and b"ipamj" not in data, "unexpected training source")
        package.add(path, data, token)
        history = folder + "/training.json"
        guard(digest(archive / history) == info["files"][history], "unverified history")
        rows = [redact(row) for row in read(archive / history)]
        last = int(Path(path).stem.split("-")[-1])
        guard(rows[last - 1]["epoch"] == last, "wrong training step")
        package.add(history, encode(rows[:last]))
        models[path] = {"sha256": token, "role": note, "epoch": last}
    guard(len(models) == len([p for p in info["files"] if p.endswith(".bpk")]), "unmapped checkpoint")
    for f in (archive / key for key in models):
        for row in read(f.parent / "training.json"):
            if row.get("initial"):
                guard(redact(row)["initial"] in models, "missing parent")
    folder = stage / "masters/Gothic"
    for name, token in read(folder / "approval.json")["licenses"].items():
        if "ACGJM" not in name:
            package.add(name, folder / name, token)
    package.add("NOTICE.txt", ofl_notice("Models", models=True))
    package.add(
        "README.txt",
        f"""文選の学習済みモデル

Burnのチェックポイント10本と、各エポックの設定と損失を収録しています。
manifest.json の role に各モデルの用途、selected に採用時の照合値を記録しました。
lab2/motion/projected は明朝用の変位モデル、switch-book/pan/model-gothic はゴシック用です。
例として、リポジトリの crates/moji-kage-ai-cli/examples/glyph_motion.rs と
scripts/glyph_lab/motion_study.py で入出力の形式を確認できます。
switch-book/pan/refinement/warp は比較実験用です。配布フォントの輪郭には適用していません。

学習画像や参照フォント、デバイスのログは含みません。
輪郭からフォントを再ビルドする場合は各書体の Sources パッケージを使ってください。
モデルはSIL Open Font License 1.1の下で提供します。実装にはリポジトリのコードの利用条件が適用されます。
{LINK}
""",
    )
    return package.write(
        stage / "out",
        {"models": models, "selected": info["selected"], "license": "OFL-1.1", "framework": "Burn"},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("src", type=Path)
    p.add_argument("stage", type=Path)
    models(**vars(p.parse_args()))
