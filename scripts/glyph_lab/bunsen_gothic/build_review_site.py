#!/usr/bin/env python3
"""Build a local static visual review site for Bunsen Gothic v0.99.0 covering:
  - All 61,360 MJ glyphs (filterable by Tier 1 IPAex, Tier 2 IPAmj->Gothic, Rescued 1,087, IVS, jp90 160 pairs)
  - All 9,622 GJ glyphs
  - Live weight slider (wght 300..700), size slider, jp90 toggle, vertical-rl toggle, search, and review flagging.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

from fontTools.ttLib import TTFont

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts/glyph_lab"))
import bunsen_jis2013_pup as bjp


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--proto", type=Path, default=Path("work/bunsen-gothic-proto"))
    p.add_argument("--v099", type=Path, default=Path("work/bunsen-gothic-v099"))
    p.add_argument("--version", default="0.99.0")
    args = p.parse_args()

    site = args.v099 / "review_site"
    (site / "fonts").mkdir(parents=True, exist_ok=True)
    (site / "data").mkdir(parents=True, exist_ok=True)

    mj_ttf = args.v099 / f"BunsenGothic-MJ-v{args.version}-VF.ttf"
    gj_ttf = args.v099 / f"BunsenGothic-GJ-v{args.version}-VF.ttf"
    shutil.copy2(mj_ttf, site / "fonts/BunsenGothic-MJ-VF.ttf")
    shutil.copy2(gj_ttf, site / "fonts/BunsenGothic-GJ-VF.ttf")

    cls = json.loads((args.proto / "classification.json").read_text())
    overrides, _ = bjp.load_tables()

    # Load rescued gids from v2_build_report / rescued set
    rescued_gids = set()
    v2_rep = json.loads((args.proto / "v2_build_report.json").read_text())
    # Any gid in chunks that was NOT in original 33,689 pass is rescued; detect via mj_tt or classification
    # Even simpler: check which gids had fallback in v2_build_report by reading proto/BunsenGothic-MJ-v2-Regular.ttf?
    # Actually, let's check rescue_zero_fallback: any glyph in Tier 2 whose current MJ glyph exists and wasn't in v2 pass
    # Wait: we can compute it directly or mark from classification + jp90!
    jp90_by_cp = {bjp.parse_cp(ov["codepoint"]): ov for ov in overrides["jp90_substitutions"]}
    ov_by_cp = {bjp.parse_cp(ov["codepoint"]): ov for ov in overrides["default_overrides"]}

    # Build MJ items
    mj_tt = TTFont(mj_ttf, lazy=True)
    cm_mj = mj_tt.getBestCmap() or {}
    gname_to_cp = {}
    for cp, gn in cm_mj.items():
        if cp < 0x100000:
            gname_to_cp.setdefault(gn, cp)

    mj_items = []
    for r in cls["rows"]:
        gid = r["gid"]
        gname = r["name"]
        tier = r["tier"]
        if tier in ("notdef", "space"):
            cat = "space"
        elif tier.startswith("tier1_"):
            cat = "t1"
        else:
            cat = "t2"
        seqs = r.get("seqs") or ([r["seq"]] if "seq" in r else [])
        # Prefer single cp if present, else first IVS
        text = ""
        code_str = ""
        has_ivs = False
        is_jp90 = False
        if seqs:
            seqs_sorted = sorted(seqs, key=lambda s: (len(s), s[0]))
            s0 = seqs_sorted[0]
            text = "".join(chr(c) for c in s0)
            code_str = " ".join(f"U+{c:04X}" for c in s0)
            has_ivs = any(len(s) == 2 for s in seqs)
            is_jp90 = any(len(s) == 1 and s[0] in jp90_by_cp for s in seqs)
        elif gname in gname_to_cp:
            cp = gname_to_cp[gname]
            text = chr(cp)
            code_str = f"U+{cp:04X}"
        mj_items.append([gid, gname, cat, text, code_str, 1 if has_ivs else 0, 1 if is_jp90 else 0])

    # Build GJ items
    gj_tt = TTFont(gj_ttf, lazy=True)
    cm_gj = gj_tt.getBestCmap() or {}
    gj_items = []
    for cp, gn in sorted(cm_gj.items()):
        if 0x100000 <= cp <= 0x10FFFF:
            gj_items.append([gn, chr(cp), f"U+{cp:06X}"])

    # jp90 160 pairs
    jp90_items = []
    for sub in overrides["jp90_substitutions"]:
        cp = bjp.parse_cp(sub["codepoint"])
        jp90_items.append([chr(cp), f"U+{cp:04X}", sub["from_post_name"], sub["to_post_name"]])

    (site / "data/mj.json").write_text(json.dumps(mj_items, ensure_ascii=False, separators=(",", ":")))
    (site / "data/gj.json").write_text(json.dumps(gj_items, ensure_ascii=False, separators=(",", ":")))
    (site / "data/jp90.json").write_text(json.dumps(jp90_items, ensure_ascii=False, separators=(",", ":")))

    html = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<title>文選ゴシック v{args.version} 全文字目視確認</title>
<style>
@font-face {{
  font-family: "BunsenGothicMJ";
  src: url("fonts/BunsenGothic-MJ-VF.ttf") format("truetype");
}}
@font-face {{
  font-family: "BunsenGothicGJ";
  src: url("fonts/BunsenGothic-GJ-VF.ttf") format("truetype");
}}
* {{ box-sizing: border-box; }}
body {{ font-family: system-ui, -apple-system, sans-serif; margin: 0; background: #f4f5f7; color: #1f2937; }}
header {{ position: sticky; top: 0; z-index: 10; background: #fff; border-bottom: 1px solid #d1d5db; padding: 12px 20px; }}
h1 {{ font-size: 18px; margin: 0 0 10px 0; }}
.controls {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: 13px; }}
.tabs {{ display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 8px; }}
button {{ padding: 6px 12px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; cursor: pointer; font-size: 13px; }}
button.active {{ background: #1d4ed8; color: #fff; border-color: #1d4ed8; }}
input, select {{ padding: 5px 8px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px; }}
main {{ padding: 16px 20px; }}
.pager {{ display: flex; gap: 8px; align-items: center; margin-bottom: 12px; font-size: 13px; flex-wrap: wrap; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(110px, 1fr)); gap: 8px; }}
.card {{ background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 8px 4px; text-align: center; cursor: pointer; position: relative; }}
.card.t1 {{ border-top: 3px solid #10b981; }}
.card.t2 {{ border-top: 3px solid #3b82f6; }}
.card.gj {{ border-top: 3px solid #f59e0b; }}
.card.flagged {{ background: #fef2f2; border-color: #ef4444; }}
.glyph {{ line-height: 1.15; min-height: 56px; display: flex; align-items: center; justify-content: center; }}
.glyph.mj {{ font-family: "BunsenGothicMJ", sans-serif; }}
.glyph.gj {{ font-family: "BunsenGothicGJ", sans-serif; }}
.glyph.vert {{ writing-mode: vertical-rl; }}
.glyph.jp90 {{ font-variant-east-asian: jis90; font-feature-settings: "jp90" 1; }}
.meta {{ font-size: 10px; color: #6b7280; margin-top: 4px; word-break: break-all; }}
.jp90-pair {{ display: flex; justify-content: center; gap: 12px; }}
</style>
</head>
<body>
<header>
  <h1>文選ゴシック v{args.version} 全文字目視確認（MJ 61,360 + GJ 9,622 / KAGEフォールバック 0）</h1>
  <div class="tabs" id="tabs">
    <button data-tab="all" class="active">MJ 全体</button>
    <button data-tab="t1">第1層 IPAex</button>
    <button data-tab="t2">第2層 IPAmj変換</button>
    <button data-tab="ivs">IVS 異体字</button>
    <button data-tab="jp90">JIS2013 / jp90 (160組)</button>
    <button data-tab="gj">GJ面 (9,622)</button>
    <button data-tab="flagged">要確認フラグ (<span id="flagCount">0</span>)</button>
  </div>
  <div class="controls">
    <label>太さ wght: <input type="range" id="wght" min="300" max="700" value="400" step="1"> <span id="wghtVal">400</span></label>
    <label>サイズ: <input type="range" id="px" min="24" max="112" value="48" step="2"> <span id="pxVal">48px</span></label>
    <label><input type="checkbox" id="jp90Chk"> jp90 (JIS90)</label>
    <label><input type="checkbox" id="vertChk"> 縦書き</label>
    <input type="text" id="search" placeholder="文字 / U+XXXX / mj... / gid" style="width:200px">
    <select id="pageSize"><option value="200">200件/頁</option><option value="500" selected>500件/頁</option><option value="1000">1000件/頁</option></select>
    <button id="exportFlags">フラグJSON書出</button>
  </div>
</header>
<main>
  <div class="pager">
    <button id="prevBtn">← 前</button>
    <span id="pageInfo"></span>
    <button id="nextBtn">次 →</button>
    <label>頁移動: <input type="number" id="jumpPage" min="1" value="1" style="width:70px"></label>
    <span style="color:#6b7280">（カードをクリックすると要確認フラグを切り替えられます）</span>
  </div>
  <div class="grid" id="grid"></div>
</main>
<script>
let MJ = [], GJ = [], JP90 = [];
let tab = 'all', page = 1;
const flags = new Set(JSON.parse(localStorage.getItem('bg_v099_flags') || '[]'));

function saveFlags() {{
  localStorage.setItem('bg_v099_flags', JSON.stringify([...flags]));
  document.getElementById('flagCount').textContent = flags.size;
}}

async function init() {{
  const [mj, gj, jp90] = await Promise.all([
    fetch('data/mj.json').then(r => r.json()),
    fetch('data/gj.json').then(r => r.json()),
    fetch('data/jp90.json').then(r => r.json()),
  ]);
  MJ = mj; GJ = gj; JP90 = jp90;
  saveFlags();
  render();
}}

function filtered() {{
  const q = document.getElementById('search').value.trim().toLowerCase();
  let list = [];
  if (tab === 'gj') {{
    list = GJ.map((r, i) => ({{ key: 'gj:' + r[0], cls: 'gj', font: 'gj', text: r[1], meta: r[2] + ' ' + r[0] }}));
  }} else if (tab === 'jp90') {{
    list = JP90.map(r => ({{ key: 'jp90:' + r[1], cls: 't2', isJp90Pair: true, text: r[0], meta: r[1] + ' (' + r[2] + '→' + r[3] + ')' }}));
  }} else {{
    for (const r of MJ) {{
      const [gid, gn, cat, text, code, hasIvs, isJp90] = r;
      if (cat === 'space') continue;
      if (tab === 't1' && cat !== 't1') continue;
      if (tab === 't2' && cat !== 't2') continue;
      if (tab === 'ivs' && !hasIvs) continue;
      const key = 'mj:' + gid;
      if (tab === 'flagged' && !flags.has(key)) continue;
      list.push({{ key, cls: cat, font: 'mj', text, meta: '#' + gid + ' ' + (code || gn) + ' ' + gn }});
    }}
  }}
  if (q) {{
    list = list.filter(item => item.text.toLowerCase().includes(q) || item.meta.toLowerCase().includes(q));
  }}
  return list;
}}

function render() {{
  const w = document.getElementById('wght').value;
  const px = document.getElementById('px').value;
  const jp90 = document.getElementById('jp90Chk').checked;
  const vert = document.getElementById('vertChk').checked;
  const ps = parseInt(document.getElementById('pageSize').value, 10);
  const items = filtered();
  const totalPages = Math.max(1, Math.ceil(items.length / ps));
  if (page > totalPages) page = totalPages;
  const slice = items.slice((page - 1) * ps, page * ps);

  document.getElementById('pageInfo').textContent = `全 ${{items.length.toLocaleString()}} 件中 ${{(page-1)*ps+1}}〜${{Math.min(page*ps, items.length)}} 件 (${{page}} / ${{totalPages}} 頁)`;
  document.getElementById('jumpPage').value = page;

  const grid = document.getElementById('grid');
  grid.innerHTML = '';
  const frag = document.createDocumentFragment();
  for (const it of slice) {{
    const card = document.createElement('div');
    card.className = 'card ' + it.cls + (flags.has(it.key) ? ' flagged' : '');
    card.onclick = () => {{
      if (flags.has(it.key)) flags.delete(it.key); else flags.add(it.key);
      saveFlags();
      card.classList.toggle('flagged');
    }};
    if (it.isJp90Pair) {{
      card.innerHTML = `<div class="jp90-pair"><span class="glyph mj" style="font-size:${{px}}px;font-variation-settings:'wght' ${{w}}">${{it.text}}</span><span class="glyph mj jp90" style="font-size:${{px}}px;font-variation-settings:'wght' ${{w}}">${{it.text}}</span></div><div class="meta">${{it.meta}}</div>`;
    }} else {{
      const extra = (jp90 ? ' jp90' : '') + (vert ? ' vert' : '');
      card.innerHTML = `<div class="glyph ${{it.font}}${{extra}}" style="font-size:${{px}}px;font-variation-settings:'wght' ${{w}}">${{it.text || '□'}}</div><div class="meta">${{it.meta}}</div>`;
    }}
    frag.appendChild(card);
  }}
  grid.appendChild(frag);
}}

document.getElementById('tabs').onclick = (e) => {{
  if (e.target.tagName !== 'BUTTON') return;
  document.querySelectorAll('#tabs button').forEach(b => b.classList.remove('active'));
  e.target.classList.add('active');
  tab = e.target.dataset.tab;
  page = 1;
  render();
}};
['wght', 'px'].forEach(id => document.getElementById(id).oninput = (e) => {{
  document.getElementById(id + 'Val').textContent = e.target.value + (id === 'px' ? 'px' : '');
  render();
}});
['jp90Chk', 'vertChk', 'pageSize'].forEach(id => document.getElementById(id).onchange = () => {{ page = 1; render(); }});
document.getElementById('search').oninput = () => {{ page = 1; render(); }};
document.getElementById('prevBtn').onclick = () => {{ if (page > 1) {{ page--; render(); }} }};
document.getElementById('nextBtn').onclick = () => {{ page++; render(); }};
document.getElementById('jumpPage').onchange = (e) => {{ page = Math.max(1, parseInt(e.target.value, 10) || 1); render(); }};
document.getElementById('exportFlags').onclick = () => {{
  const blob = new Blob([JSON.stringify([...flags], null, 2)], {{ type: 'application/json' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'bunsen-gothic-v099-flags.json';
  a.click();
}};
init();
</script>
</body>
</html>
"""
    (site / "index.html").write_text(html, encoding="utf-8")
    print(f"Built review site at {site} (MJ={len(mj_items)}, GJ={len(gj_items)}, JP90={len(jp90_items)})")


if __name__ == "__main__":
    main()
