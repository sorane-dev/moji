"""Check the smallest actual export preset on the additional family panel."""

from argparse import ArgumentParser
from base64 import b64encode
from pathlib import Path
from time import monotonic

from panel_context import read_json, write
from ribbon_external import trial
from ribbon_pack import OUT
from sources import hash_of, ROOT
from verify_field import browser
from verify_ribbon_coach import emit
from verify_syllables import connect


def run(root, shards, shard, chrome):
    place = root / OUT
    folder = place / "proof64"
    folder.mkdir(exist_ok=True)
    page = place / "coach.html"
    code = hash_of(page)
    assert 0 <= shard < shards
    start = monotonic()
    with browser(chrome) as b:
        q = b.new_page()
        q.context.set_offline(True)
        errors = connect(q, page)
        for i, (tag, name, samples, truth) in enumerate(trial(root)):
            if i % shards != shard:
                continue
            source = place / "adapted" / (name + ".json")
            policy = read_json(source)
            assert policy["page"] == code
            results = {}
            for key in dict.fromkeys(["main", policy["policy"]["tag"]]):
                file = folder / (name + "-" + key + ".otf")
                details = emit(
                    q, file, "kana", b64encode(samples.tobytes()).decode(), key, truth, "fine"
                )
                assert details["sha"] == hash_of(file)
                results[key] = details
                print(tag, name, key, round(monotonic() - start, 1), details["full"], flush=True)
            write(folder / (name + ".json"), dict(source=hash_of(source), results=results))
            assert not errors, errors


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--shards", type=int, default=1)
    p.add_argument("--shard", type=int, default=0)
    p.add_argument("--chrome", default="/usr/bin/google-chrome")
    run(**vars(p.parse_args()))
