"""Compile the learned constraints into a stand-alone CFF2 workbench."""

from hashlib import sha256
import zlib
import numpy as np
from scipy.sparse import diags, tril, vstack
from scipy.sparse.linalg import splu

from cut_motion import axis_groups
from section_edit import FORMAT, TRIAL
from viewer import WEB
from weight_page import template, encode, brief, COMMANDS


def data(x, kind="<f8"):
    return encode(np.asarray(x, dtype=kind).tobytes())


def sparse(a):
    a = a.copy().tocsr()
    a.eliminate_zeros()
    a.sort_indices()
    return [data(a.indptr, "<i4"), data(a.indices, "<i4"), data(a.data)]


def compact(session):
    lhs = session.lhs
    f = splu(lhs.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0)
    diag = f.U.diagonal()
    assert np.array_equal(f.perm_c, f.perm_r) and diag.min() > 0.0
    assert abs(f.U - diags(diag) @ f.L.T).max() < 1.0e-7
    e = session.edit
    graph = session.graph
    q = graph.links
    slack, cost = e.guard(TRIAL.guard)
    take = np.flatnonzero(cost > 0.0)
    matrix = vstack([e.a[take], graph.a, session.cross()], format="csr")
    zero = np.zeros(len(q.pair))
    ix = np.stack([axis_groups(v, e.next) for v in e.x.T], 1)
    doc = dict(
        x=data(e.x),
        order=data(f.perm_r, "<i4"),
        next=data(e.next, "<i4"),
        groups=data(ix, "<i4"),
        l=sparse(tril(f.L, k=-1)),
        d=data(diag),
        raw=data(session.raw),
        width=sparse(session.changes),
        a=sparse(matrix),
        parts=data(q.part, "<i4"),
        r=data(q.r),
        w=data(np.r_[cost[take], session.weight, zero]),
        b=data(np.r_[slack[take], session.slack, zero]),
        raster=data(q.origin, "<i4"),
        split=len(take),
    )
    return encode(zlib.compress(brief(doc).encode(), 7))


def glyph(row, info, packet):
    ops = "".join(COMMANDS[cmd] for commands, _ in row.paths for cmd in commands)
    take = np.concatenate(row.item["take"])
    start = row.master("initial")[take].ravel()
    end = row.master("bridge")[take].ravel()
    if (len(ops) - ops.count("Z") + 2 * ops.count("C")) * 2 != len(start):
        raise ValueError("invalid path")
    return dict(
        ops=ops,
        a=start.tolist(),
        b=(end - start).tolist(),
        info=info,
        bytes=packet,
        take=take.tolist() if info else [],
    )


def package(folder, glyphs, record, packed, title):
    block = template(folder / "variable.otf", both=False)
    meta = record["bridge"]
    rows = {c: glyph(row, meta["sections"].get(c), packed.get(c)) for c, row in glyphs.items()}
    assert set(block["order"]) == set(rows)
    notices = {
        str(x.relative_to(folder)): x.read_text(encoding="utf8")
        for x in (folder / "Sources").rglob("*")
        if x.is_file()
    }
    block.update(
        data=rows,
        credits=notices,
        title=title,
        weight=record["weight"],
        profile=record["profile"],
        seen=record["seen"],
        previous=meta["edits"],
        chars="".join(glyphs),
        source=record["source"],
        format=FORMAT,
    )
    raw = brief(block).encode()
    return dict(
        title=title, id=sha256(raw).hexdigest(), n=len(rows), bytes=encode(zlib.compress(raw, 8))
    )


def publish(profiles, out):
    page = (WEB / "sections.html").read_text()
    base = (WEB / "native_write.js").read_text()
    stack = [base[base.index("function formZip") : base.index("function validatePreset(")]]
    for name in ("weight_font.js", "section_solver.js", "sections.js"):
        stack.append((WEB / name).read_text())
    page = page.replace("/*__CSS__*/", (WEB / "sections.css").read_text()).replace(
        "__DOC__", brief(profiles)
    )
    page = page.replace("/*__PROGRAM__*/", "\n".join(stack))
    html = "\n".join(line.rstrip() for line in page.splitlines()) + "\n"
    out.write_text(html, encoding="utf8")


def emit(folder, glyphs, record, packed, title):
    profile = package(folder, glyphs, record, packed, title)
    publish({record["profile"]: profile}, folder / "editor.html")
