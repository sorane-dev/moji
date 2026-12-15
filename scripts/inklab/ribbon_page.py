"""Extend the pinned browser proof editor while retaining its independent baseline."""

from argparse import ArgumentParser
from pathlib import Path

from panel_context import read_json
from ribbon_pack import OUT
from sources import HERE, ROOT, hash_of

WEB = HERE / "web"


def compile_page(root, reader="mixture", output=None, basic=False):
    data = root / OUT / (reader + ".json")
    source = root / "proof-bank/syllables.html"
    if hash_of(source) != read_json(root / "proof-bank/ui.json")["page"]:
        raise ValueError("Proof editor changed. Revalidate the base before attaching marks.")
    base = source.read_text()

    def insert(tag, replacement):
        nonlocal base
        if base.count(tag) != 1:
            raise ValueError(tag + ": " + str(base.count(tag)))
        base = base.replace(tag, replacement)

    insert(
        "return {plan:studio.study(samples),pens:studio.tips.collect(samples)};",
        "return {samples,plan:studio.study(samples),pens:studio.tips.collect(samples)};",
    )
    insert(
        "row=studio.tips.apply(row,pens,mode,power,hints);",
        "row=studio.tips.apply(row,pens,mode,power,hints);\n          row=penMotion.finish(row,hand,settings.strokes,studio.ops);",
    )
    insert(
        "config:defaults(),imported:null", "config:{...defaults(),strokes:rDesign()},imported:null"
    )
    insert(
        "studio=await createStudio(packed);",
        "[studio,penMotion]=await Promise.all([createStudio(packed),rEngine(inkRules)]);",
    )
    insert(
        'format:"ink-lab-kana/1",version:packed.version',
        'format:"ink-lab-ribbons/1",reader:inkRules.revision,version:packed.version',
    )
    insert(
        'requireData(doc?.format==="ink-lab-kana/1"&&JSON.stringify(doc.version)',
        'const fromBasic=doc?.format==="ink-lab-kana/1";\n  requireData((fromBasic||(doc?.format==="ink-lab-ribbons/1"&&doc.reader===inkRules.revision))&&JSON.stringify(doc.version)',
    )
    insert(
        "  validateConfig(config);",
        "  validateConfig(config);\n  if(fromBasic)config.strokes={...rDesign(),on:false};\n  requireData(!!config.strokes);rCheck(config.strokes,inkRules);",
    )
    insert("<title>かなの作字室　作字実験室</title>", "<title>画を読み解く　かなの作字室</title>")
    insert("<h1>かなの作字室</h1>", "<h1>かなの作字室　画の設計</h1>")
    pieces = ["ribbon_analyze.js", "ribbon_turn.js", "ribbon_draft.js"]
    if not basic:
        pieces.append("ribbon_panel.js")
        base = interface(base)
    code = "\nconst inkRules=" + data.read_text() + ";\nlet penMotion;\n"
    code += "\n".join((WEB / file).read_text().rstrip() + "\n\n" for file in pieces)
    assert "</script" not in code.lower()
    insert("</script>", code + "\n</script>")
    path = output or root / OUT / (reader + ".html")
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(base)
    print(path, path.stat().st_size, hash_of(path), flush=True)
    return path


def interface(base):
    """Keep the base proof editor intact and fail closed on a hook change."""

    def hook(token, text):
        nonlocal base
        if base.count(token) != 1:
            raise ValueError(f"Expected one anchor {token!r}")
        base = base.replace(token, text)

    hook("</head>", "<style>" + (WEB / "ribbon_panel.css").read_text() + "\n</style>\n</head>")
    hook(
        '<button data-mode="tip">', '<button data-mode="stroke">画</button><button data-mode="tip">'
    )
    hook(
        '  if(mode==="form")alternatePanel(panel,row);',
        '  if(mode==="form")alternatePanel(panel,row);\n  if(mode==="stroke")rPanel(panel,row);',
    )
    hook(
        'if(mode==="tip")showTips(panel,row);',
        """if(mode==="tip"){
    if(row.analysis?.status.changed)panel.append(tag("p","ここでは画を調整する前の筆端を表示しています。完成形は「画」で確認できます。"));
    showTips(panel,row.analysis?.before??row);
  }""",
    )
    hook(
        "function updateStage(row=shown()){",
        """function updateStage(row=shown()){
  const source=row;
  if(mode==="tip"||mode==="stroke"&&rLook==="before")row=row.analysis?.before??row;""",
    )
    hook(
        "row.original:baseEdition.get(letter)",
        'row.original:mode==="stroke"&&row.analysis?row.analysis.before:baseEdition.get(letter)',
    )
    hook(
        'if(mode==="tip")tipOverlay(row);',
        """if(mode==="tip")tipOverlay(row);
  if(mode==="stroke")rOverlay(source);""",
    )
    hook(
        '  el("tabs").querySelector("[data-mode=tip]")',
        """  el("tabs").querySelector("[data-mode=stroke]").disabled=!row.analysis;
  el("tabs").querySelector("[data-mode=tip]")""",
    )
    hook(
        'if(!applicable(letter)&&mode!=="form")mode="form";',
        """if(!applicable(letter)&&mode!=="form")mode="form";
  if(mode==="stroke"&&!row.analysis)mode=row.locked?"edit":"form";""",
    )
    hook(
        "  if(!applicable(c)||next.locked)",
        '  if(!applicable(c)||next.locked||mode==="stroke"&&!next.analysis)',
    )
    hook(
        'message(next==="tip"?',
        'message(next==="stroke"?"番号で画を選び、下図から変わったところを確かめます。":next==="tip"?',
    )
    hook("    install(firstState(),true);", "")
    hook(
        '    const initial=key.get("char");',
        """    const state=firstState();
    const family=key.get("profile");
    state.profile=["0","1","2","3"].includes(family)?+family:1;
    state.config.strokes.on=!key.has("off");
    install(state,true);
    const initial=key.get("char");""",
    )
    hook(
        '    if(key.has("tips")',
        '    if(packed.kana.includes(letter))mode="stroke";\n    if(key.has("tips")',
    )
    hook(
        "手本の「き」から「さ」を推定しました。右の候補で、線のつなぎ方を選べます。",
        "「き」を含む手本から「さ」を作りました。番号を押すと、画ごとに参照先が分かります。",
    )
    hook(
        " <h3>手本と別の字を作る</h3>",
        (WEB / "ribbon_help.html").read_text() + "\n <h3>手本と別の字を作る</h3>",
    )
    hook(
        '  el("ink").setAttribute("d",cubicD(row));',
        """  el("rCaption").hidden=!((mode==="stroke"||mode==="tip")&&source.analysis);
  show("rCaption",mode==="tip"?"筆端の調整時点":(rLook==="before"?"初稿":"仕上がり")+(rTraces&&source.analysis?.requests.length?"　番号は初稿の画を示します":""));
  el("ink").setAttribute("d",cubicD(row));""",
    )
    hook(
        '<div id="stageFlag" hidden>', '<div id="rCaption" hidden></div><div id="stageFlag" hidden>'
    )
    hook(
        'mode="form";section=groupFor(letter);',
        'mode=shown().analysis?"stroke":"form";section=groupFor(letter);',
    )
    return base


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--reader", default="mixture")
    p.add_argument("--output", type=Path)
    p.add_argument("--basic", action="store_true")
    compile_page(**vars(p.parse_args()))
