"""Connect the editable ink constraints to the portable weight command."""

import json

from cut_geometry import prepare
from cut_export import Design, OPEN, kana
from ids_tree import Lexis
from section_edit import Session, FORMAT
from section_profiles import load, fit
from sources import hash_of


def ideograph(c):
    return any(
        lo <= ord(c) <= hi
        for lo, hi in (
            (0x3400, 0x4DBF),
            (0x4E00, 0x9FFF),
            (0xF900, 0xFAFF),
            (0x20000, 0x2FFFF),
            (0x30000, 0x3FFFF),
        )
    )


class Bridge:
    def __init__(self, a):
        self.heads, self.doc = load(a.kit)
        self.profile = self.doc["profiles"][a.profile] if not a.goal else None
        self.ids = Lexis(a.ids) if a.ids else None
        self.hash = hash_of(a.ids) if a.ids else None
        self.archive = hash_of(a.kit / "sections/profiles.json")
        self.requests = {}
        self.data = {}
        self.packed = {} if a.editor else None
        if a.edits:
            doc = json.loads(a.edits.read_text(encoding="utf8"))
            if (
                not isinstance(doc, dict)
                or doc.get("format") != FORMAT
                or not isinstance(doc.get("edits"), dict)
            ):
                raise ValueError("断面の編集記録を指定してください")
            self.requests = doc["edits"]

    def calibrate(self, rule, paths, regular, target, src, dst, first, second):
        self.profile = fit(
            self.heads, rule, paths, regular, target, src, dst, self.ids, first, second
        )

    def draw(self, model, c, paths, rule, methods):
        item = prepare(paths)
        moves = model.apply(item, rule, methods) if methods else {}
        record = Design(paths, moves, item)
        if kana(c) or not ideograph(c):
            if OPEN not in moves:
                moves.update(model.apply(item, rule, [OPEN]))
            moves["bridge"] = moves[OPEN]
            return record
        if self.profile is None:
            raise ValueError("漢字の手本が必要です")
        session = Session.setup(item, c, rule, self.heads, self.profile, model.gaps, self.ids)
        edit = self.requests.get(c)
        moves["bridge"] = session.outcome(edit)
        info = session.info
        info["joined"] = session.audit(record.pixels(record.master("bridge")))
        self.data[c] = info
        if self.packed is not None:
            from section_page import compact

            self.packed[c] = compact(session)
        return record

    def report(self):
        if not set(self.requests) <= set(self.data):
            raise ValueError("編集する字が出力対象にありません")
        return dict(
            format=FORMAT,
            edits=self.requests,
            sections=self.data,
            network=self.doc["models"],
            file=self.archive,
            ids=self.hash,
            fit=self.profile,
        )
