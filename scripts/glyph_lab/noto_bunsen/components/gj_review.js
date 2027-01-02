"use strict";
(() => {
  const { rows, grid, choices, fields, sha, edition, hash, groups, base } =
    globalThis.GJ;
  const $ = (id) => document.getElementById(id);
  const ids = Object.keys(rows);
  const group = $("assignment");
  const assigned = () => groups[group.value] || ids;
  const outside = (k) => group.value && !assigned().includes(k);
  group.add(new Option("担当を選択　全件", ""));
  for (const [part, keys] of Object.entries(groups)) {
    group.add(
      new Option(
        part +
          "　" +
          keys[0].slice(2) +
          "〜" +
          keys.at(-1).slice(2) +
          "　" +
          keys.length +
          " 案",
        part,
      ),
    );
  }
  const initial = new URL(location.href).searchParams.get("part");
  if (Object.hasOwn(groups, initial)) group.value = initial;
  const count = (n) => n.toLocaleString("ja-JP");
  const tag = (id) => rows[id]?.vote?.[0] || "";
  const store = "bunsen-gj-1-" + hash + "-" + sha + "-" + base;
  let votes = {},
    persisted = true;
  const PAGE = 36,
    label = {
      candidate: "検査通過",
      flag: "検査保留",
      cursive: "変体仮名・崩し字等",
      split: "分割を保留",
      distance: "近い部品なし",
      fit: "配置を保留",
      parts: "部品の選択を保留",
      structure: "構造を再検討",
    };
  const reason = {
    spacing: "部品の間隔",
    side: "片側の距離",
    whole: "字全体の距離",
    split: "再分割",
    duplicate: "案の重複",
    confusion: "別の字に近い",
    margin: "類似字との差が小さい",
    cap: "頭の点と縦画",
    bird: "隹の向き",
    month: "月の内側",
    yellow: "黄と黃",
    topology: "連結・穴",
    extra: "画の増加",
    loss: "画の欠落",
  };
  const filters = [
    ["all", "全件", () => true],
    ["changed", "修正した案", (r) => r.change],
    ["parts", "部品の修正", (r) => r.patched],
    ["refit", "部品の再配置", (r) => r.refit],
    ["post", "点と縦画", (r) => r.upright],
    ["passed", "検査通過", (r) => r.state === "candidate"],
    ["adopted", "試作に採用", (r) => r.vote?.[0] === "採用"],
    [
      "open",
      "未判定の候補",
      (r, k) => r.state === "candidate" && !decision(k)[0],
    ],
    ["alert", "検査保留", (r) => r.state === "flag"],
    [
      "near",
      "類似字に注意",
      (r) =>
        r.warnings?.some((x) =>
          ["confusion", "margin", "duplicate"].includes(x),
        ),
    ],
    ["original", "原字のみ", (r) => !r.signature],
    ["cursive", "変体仮名・崩し字等", (r) => r.state === "cursive"],
    ["correction", "要修正", (r, k) => decision(k)[0] === "要修正"],
    ["edits", "今回の変更", (r, k) => changed(k)],
  ];
  let current = fromURL() || "GJ009348",
    list = ids,
    page = 0,
    mode = "compare";
  function fromURL() {
    const k = location.hash.slice(1).toUpperCase();
    return Object.hasOwn(rows, k) ? k : "";
  }
  function node(name, s) {
    const elt = document.createElement(name);
    elt.textContent = s;
    return elt;
  }
  function tell(s) {
    $("message").textContent = s;
  }
  function decision(k) {
    return votes[k] || rows[k].vote || ["", ""];
  }
  function changed(k) {
    return (
      !!votes[k] &&
      (decision(k)[0] !== tag(k) ||
        decision(k)[1] !== (rows[k].vote?.[1] || ""))
    );
  }
  function valid(k, v) {
    return (
      Object.hasOwn(rows, k) &&
      !!rows[k].signature &&
      Array.isArray(v) &&
      v.length === 2 &&
      choices.includes(v[0]) &&
      (v[0] !== "採用" ||
        (rows[k].state === "candidate" &&
          !rows[k].warnings.length &&
          rows[k].nearest === k)) &&
      typeof v[1] === "string" &&
      !/[\t\n\r]/.test(v[1]) &&
      v[1].length <= 1000
    );
  }
  try {
    const from = JSON.parse(localStorage.getItem(store) || "{}");
    if (
      !from ||
      Array.isArray(from) ||
      typeof from !== "object" ||
      !Object.entries(from).every(([k, v]) => valid(k, v))
    )
      throw Error();
    votes = from;
  } catch {
    persisted = false;
  }
  function save() {
    try {
      localStorage.setItem(store, JSON.stringify(votes));
      persisted = true;
    } catch {
      persisted = false;
    }
  }
  function tile(i) {
    const box = node("div", "");
    box.className = "tile";
    const file = Math.floor(i / (grid * grid));
    box.style.setProperty("--art", 'url("tiles/' + file + '.png")');
    box.style.setProperty("--scale", grid * 100 + "%");
    const pos = (x) => (x * 100) / (grid - 1) + "%";
    box.style.setProperty(
      "--pos",
      pos(i % grid) + " " + pos(Math.floor(i / grid) % grid),
    );
    return box;
  }
  function counts() {
    const selected = $("filter").value;
    const scope = assigned();
    $("export").textContent = group.value
      ? group.value + " を保存"
      : "判定TSVを保存";
    $("clear").textContent = group.value ? "担当範囲に戻す" : "全件に戻す";
    $("filter").replaceChildren(
      ...filters.map(
        ([name, s, keep]) =>
          new Option(
            s + "　" + count(scope.filter((k) => keep(rows[k], k)).length),
            name,
          ),
      ),
    );
    $("filter").value = selected || "all";
    $("summary").textContent =
      "採用 " +
      count(scope.filter((k) => decision(k)[0] === "採用").length) +
      "　変更 " +
      count(scope.filter(changed).length);
  }

  function lookup(k, q) {
    const r = rows[k];
    if (!q) return true;
    if (/^\d{1,6}$/.test(q)) return k === "GJ" + q.padStart(6, "0");
    return [k, r.seq, r.change, ...(r.source || []), decision(k)[1]].some((s) =>
      s?.toUpperCase().includes(q),
    );
  }
  function filter() {
    const keep = filters.find(([id]) => id === $("filter").value)[2];
    const q = $("find").value.trim().toUpperCase();
    list = assigned().filter((k) => keep(rows[k], k) && lookup(k, q));
    select(list.includes(current) ? current : list[0]);
  }
  function open(k) {
    if (!k) return;
    if (!list.includes(k)) {
      $("filter").value = "all";
      $("find").value = "";
      list = outside(k) ? [k] : assigned();
    }
    select(k);
  }
  function select(k) {
    current = k;
    page = Math.max(0, Math.floor(list.indexOf(k) / PAGE));
    const url = new URL(location.href);
    if (group.value) url.searchParams.set("part", group.value);
    else url.searchParams.delete("part");
    url.hash = k || "";
    if (url.href !== location.href) {
      try {
        history.replaceState(null, "", url);
      } catch {
        if (k && k !== fromURL()) location.hash = k;
      }
    }
    $("prev").disabled = !k || list[0] === k;
    $("next").disabled = !k || list.at(-1) === k;
    $("review").hidden = !k;
    $("current").textContent = k
      ? count(list.indexOf(k) + 1) + " / " + count(list.length)
      : "";
    $("name").textContent = k || "該当なし";
    $("sequence").textContent = k ? rows[k].seq : "";
    rail();
    if (!k) return;
    display();
    editor();
    info();
  }
  function step(delta) {
    const k = list[list.indexOf(current) + delta];
    if (k) select(k);
  }
  function rail() {
    $("total").textContent = count(list.length) + " 件";
    $("page").textContent =
      (list.length ? page + 1 : 0) + " / " + Math.ceil(list.length / PAGE);
    $("prevpage").disabled = !page;
    $("nextpage").disabled = (page + 1) * PAGE >= list.length;
    $("rail").replaceChildren(
      ...list.slice(page * PAGE, (page + 1) * PAGE).map((k) => {
        const b = node("button", k);
        b.prepend(tile(rows[k].reference));
        b.append(
          node(
            "span",
            (changed(k) ? "*" : "") +
              (decision(k)[0] ||
                (rows[k].state === "flag"
                  ? "警告"
                  : rows[k].signature
                    ? "未判定"
                    : "原字")),
          ),
        );
        b.setAttribute("aria-current", String(k === current));
        b.onclick = () => select(k);
        return b;
      }),
    );
    const a = $("rail").querySelector('[aria-current="true"]');
    if (!a) {
      $("rail").scrollTop = 0;
      return;
    }
    const listBox = $("rail").getBoundingClientRect(),
      act = a.getBoundingClientRect();
    if (act.top < listBox.top || act.bottom > listBox.bottom)
      $("rail").scrollTop +=
        act.top - listBox.top - listBox.height / 2 + act.height / 2;
  }
  function display() {
    const r = rows[current],
      p = $("proof");
    const has = r.proposal !== undefined;
    const effective = !has && mode !== "overlay" ? "final" : mode;
    for (const b of $("mode").children) {
      b.setAttribute("aria-pressed", String(b.value === effective));
      b.disabled = !has && ["compare", "closest"].includes(b.value);
    }
    const cells = [];
    function add(caption, image, link = null) {
      const fig = node("figure", ""),
        title = node("figcaption", caption);
      if (link) {
        const a = node("a", link);
        a.href = "#" + link;
        a.onclick = (ev) => {
          ev.preventDefault();
          open(link);
        };
        title.append(a);
      }
      const picture = tile(image);
      picture.setAttribute("role", "img");
      picture.setAttribute("aria-label", (link || current) + " " + caption);
      fig.append(title, picture);
      cells.push(fig);
      return picture;
    }
    $("overlay").hidden = effective !== "overlay";
    p.classList.toggle("single", effective === "overlay");
    if (effective === "overlay") {
      const right = has ? "校正案" : "実収録";
      const t = add("原字 × " + right, r.reference);
      t.append(tile(has ? r.proposal : r.actual));
      $("right").textContent = right;
    } else {
      add("原字　追加明朝", r.reference);
      if (effective === "compare") add("初案", r.initial);
      if (effective !== "final") add("校正案", r.proposal);
      if (effective === "closest") {
        const k = r.nearest === current ? r.other : r.nearest;
        add("類似字　", rows[k].reference, k);
      } else
        add(
          "実収録　" + (tag(current) === "採用" ? "組み替え" : "原字系"),
          r.actual,
        );
    }
    p.style.setProperty("--cols", cells.length);
    p.replaceChildren(...cells);
  }
  function info() {
    const r = rows[current],
      s = $("status"),
      w = r.warnings || [];
    const flags = [
      ...new Set(
        w.map((x) =>
          x.replace(
            /^([a-z]+)(\d*)$/,
            (_, k, n) => (reason[k] || k) + (n ? " " + n + "px" : ""),
          ),
        ),
      ),
    ];
    s.classList.toggle("warn", !!w.length);
    const detail =
      r.sample === "recorded"
        ? "変体仮名の記載あり"
        : r.sample === "visual"
          ? "目視で選別した字形"
          : r.change || "";
    s.replaceChildren(
      node("strong", label[r.state] || r.state),
      detail ||
        (r.signature
          ? (r.axis === "⿰" ? "左右　" : "上下　") +
            r.source
              .slice(0, 2)
              .map((q) => q.split(" ")[0])
              .join(" ＋ ")
          : "組み替え案なし"),
    );
    if (flags.length) s.append(node("p", flags.join("、")));
    const data = [
      ["追加明朝", r.gid],
      ["試作2面版", "GJ " + r.member],
      ["OFF5", r.off5],
    ];
    if (r.signature) {
      data.push(
        ["校正見本", r.proof_gid],
        ["部品", r.source.join(" ／ ")],
        ["最も近い原字", r.nearest + "　" + r.distance],
        ["次点", r.other + "　" + r.alternative],
        ["部品の距離", r.scores.join(" ／ ")],
        ["空き", r.gap + " px（512 ppem での部品間の最小距離）"],
        ["墨量比", (r.ink_per_mille / 10).toFixed(1) + "%"],
        ["署名", r.signature],
      );
    }
    $("detail").replaceChildren(
      ...data.flatMap(([k, v]) => [node("dt", k), node("dd", v)]),
    );
  }
  function editor(typing = false) {
    const r = rows[current],
      v = decision(current),
      can = !!r.signature && !outside(current);
    $("default").textContent = outside(current)
      ? "担当外の参考字です。担当範囲に戻すと校正を続けられます。"
      : can
        ? "初期判定　" +
          (tag(current) || "未判定") +
          (r.state === "flag"
            ? "　検査に警告が残るため、採用は選べません。"
            : "")
        : "現時点では組み替え案がないので、採否の対象外です。";
    $("stored").textContent = !persisted
      ? "保存領域を使えません。TSVを保存してください。"
      : changed(current)
        ? "変更をブラウザ内に保存済み"
        : "";
    $("memo").disabled = !can;
    if (!typing) $("memo").value = v[1];
    $("undo").disabled = !can || !changed(current);
    $("vote").replaceChildren(
      ...choices.map((decision, i) => {
        const b = node("button", i + 1 + "　" + decision);
        b.setAttribute("aria-pressed", String(v[0] === decision));
        b.disabled = !can || !valid(current, [decision, ""]);
        b.onclick = () => set(decision);
        return b;
      }),
    );
  }
  function update(typing = false) {
    save();
    counts();
    editor(typing);
    rail();
  }
  function set(choice, typing = false) {
    if (!current || outside(current)) return;
    const v = [choice, $("memo").value.replace(/[\t\n\r]/g, " ")];
    if (!valid(current, v)) return;
    votes[current] = v;
    if (!changed(current)) delete votes[current];
    update(typing);
  }

  function encode(s) {
    return s.includes('"') ? '"' + s.replaceAll('"', '""') + '"' : s;
  }
  function decode(s) {
    if (!s.startsWith('"')) return s;
    if (!/^"(?:[^"]|"")*"$/.test(s)) throw Error("引用符が正しくありません");
    return s.slice(1, -1).replaceAll('""', '"');
  }
  function dump() {
    const result = [fields.join("\t")];
    for (const k of assigned()) {
      const v = decision(k);
      if (!v[0]) continue;
      const r = rows[k];
      result.push([k, r.seq, r.signature, ...v].map(encode).join("\t"));
    }
    const a = node("a", ""),
      url = URL.createObjectURL(
        new Blob([result.join("\n") + "\n"], {
          type: "text/tab-separated-values;charset=utf-8",
        }),
      );
    a.href = url;
    a.download = group.value
      ? group.value + "-" + base.slice(0, 12) + ".tsv"
      : "gj-review-" + sha.slice(0, 12) + ".tsv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    tell(count(result.length - 1) + " 件の判定をTSVに書き出しました。");
  }
  function load(data) {
    const lines = data
      .replace(/^\uFEFF/, "")
      .replaceAll("\r\n", "\n")
      .split("\n");
    if (lines.shift() !== fields.join("\t"))
      throw Error("見出しが一致しません");
    if (lines.at(-1) === "") lines.pop();
    const add = {},
      seen = new Set();
    for (const [i, line] of lines.entries()) {
      const a = line.split("\t").map(decode);
      const [k, seq, sig, ...v] = a,
        r = rows[k];
      if (seen.has(k) || !valid(k, v) || seq !== r.seq || sig !== r.signature)
        throw Error(i + 2 + " 行目で重複、判定または署名の不一致");
      if (outside(k)) throw Error(k + " は担当範囲外です。");
      if (changed(k) && (v[0] !== decision(k)[0] || v[1] !== decision(k)[1]))
        throw Error(
          k + " の手元の変更と競合しています。先にTSVを保存してください。",
        );
      seen.add(k);
      add[k] = v;
    }
    Object.assign(votes, add);
    for (const k of seen) if (!changed(k)) delete votes[k];
    save();
    counts();
    filter();
    tell(count(seen.size) + " 件を読み込みました。");
  }
  $("import").onchange = async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    try {
      load(await file.text());
    } catch (err) {
      tell("読み込めませんでした。" + err.message);
    }
  };
  $("export").onclick = dump;
  $("undo").onclick = () => {
    delete votes[current];
    update();
  };
  $("memo").oninput = () => set(decision(current)[0] || "保留", true);
  $("grid").onchange = (e) =>
    $("proof").classList.toggle("grid", e.target.checked);
  $("opacity").oninput = (e) =>
    $("proof").style.setProperty("--opacity", e.target.value / 100);
  for (const b of $("mode").children)
    b.onclick = () => {
      mode = b.value;
      display();
    };
  $("prevpage").onclick = () => {
    page--;
    rail();
  };
  $("nextpage").onclick = () => {
    page++;
    rail();
  };
  $("next").onclick = () => step(1);
  $("prev").onclick = () => step(-1);
  $("clear").onclick = () => {
    $("filter").value = "all";
    $("find").value = "";
    filter();
  };
  group.onchange = () => {
    counts();
    $("clear").click();
    tell(
      group.value
        ? "絞り込みにかかわらず、" +
            group.value +
            " の判定済みの行をすべて保存します。"
        : "全担当の判定済みの行を保存します。",
    );
  };
  $("filter").onchange = filter;
  $("find").oninput = filter;
  window.addEventListener("hashchange", () => open(fromURL()));
  window.addEventListener("keydown", (e) => {
    if (
      e.metaKey ||
      e.altKey ||
      e.ctrlKey ||
      e.isComposing ||
      ["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)
    )
      return;
    if (e.key === "ArrowLeft") step(-1);
    if (e.key === "ArrowRight") step(1);
    if (/^[1-4]$/.test(e.key)) set(choices[Number(e.key) - 1]);
  });
  $("build").textContent = "OFF5　" + edition + "　SHA-256　" + sha;
  counts();
  if (group.value && !fromURL()) current = assigned()[0];
  if (group.value && outside(current)) {
    list = [current];
    select(current);
  } else filter();
})();
