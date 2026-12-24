"use strict";
(() => {
  const data = window.bunsenHints;
  const byId = id => document.getElementById(id);
  const target = byId("pair");
  const clues = [
    "左は中央の縦画が枠の下で止まり、右は「寸」の横画まで続きます。",
    "左下を見てください。左では縦画が最下段の横画に接し、右では少し離れています。",
    "下半分の中央を見てください。短い横画が左では両側の縦画に接し、右では離れています。",
    "上から1本目と2本目の横画を見てください。左では中央の縦画でつながり、右では離れています。",
  ];
  const current = id => [...byId(id).querySelectorAll("button")].findIndex(b => b.getAttribute("aria-pressed") === "true");
  let generation = 0;
  let binary = false;

  async function show() {
    const turn = ++generation;
    const i = current("pairs");
    const which = current("pixels");
    const px = data.sizes[which];
    const w = Number(byId("weight").value);
    const mode = current("modes");
    const name = byId("modes").querySelector('[aria-pressed="true"]').textContent;
    const index = data.weights.indexOf(w) * 3 + mode;
    const sample = data.examples[i];
    const [peak, count] = sample.stats[which * data.weights.length * 3 + index];
    const label = px + " px・太さ" + w + "・" + name + (binary ? "・白黒" : "・グレー");
    byId("reference").src = "../plates/variant-" + i + ".png";
    byId("reference").alt = sample.names.join(" と ") + " の比較。" + clues[i];
    for (const [side, key] of ["left", "right"].entries()) {
      const code = document.createElement("small");
      code.textContent = sample.codes[side];
      byId(key).replaceChildren(sample.names[side], code);
    }
    byId("where").textContent = clues[i];
    byId("settings").textContent = label;
    byId("result").textContent = "";
    target.setAttribute("aria-busy", "true");
    target.setAttribute("aria-label", sample.names.join("と") + "と濃度差、" + label);
    const sheet = new Image();
    sheet.src = "../plates/hint-" + i + "-" + px + ".png";
    try {
      await sheet.decode();
      if (turn !== generation) return;
      const side = px + 2;
      if (sheet.width !== side * 3 || sheet.height !== side * data.weights.length * 3 * 2) throw Error("size");
      target.width = side * 3;
      target.height = side;
      const ctx = target.getContext("2d");
      const row = index * 2 + Number(binary);
      ctx.drawImage(sheet, 0, side * row, side * 3, side, 0, 0, side * 3, side);
      const same = (binary ? count : peak) === 0;
      const verdict = document.createElement("strong");
      verdict.textContent = same ? "全画素が一致" : "違いが残ります";
      const report = binary
        ? "白黒で異なる画素は" + count + "個。元の最大濃度差は" + peak + "です。"
        : "最大濃度差は" + peak + "（0〜255）。" + (count ? "白黒で差が残るのは" + count + "画素です。" : "白黒では差がありません。");
      byId("result").replaceChildren(verdict, report);
    } catch {
      if (turn !== generation) return;
      target.getContext("2d").clearRect(0, 0, target.width, target.height);
      byId("result").textContent = "見本の画像を読み込めませんでした。";
    } finally {
      if (turn === generation) target.setAttribute("aria-busy", "false");
    }
  }

  for (const group of ["pairs", "pixels", "modes"]) {
    const buttons = byId(group).querySelectorAll("button");
    for (const b of buttons) {
      b.addEventListener("click", () => {
        buttons.forEach(other => other.setAttribute("aria-pressed", String(other === b)));
        show();
      });
    }
  }
  byId("weight").addEventListener("change", show);
  byId("binary").addEventListener("click", () => {
    binary = !binary;
    byId("binary").setAttribute("aria-pressed", String(binary));
    show();
  });
  show();
})();
