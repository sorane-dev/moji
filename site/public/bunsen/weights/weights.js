"use strict";
(() => {
  const data = window.bunsenPlates;
  const byId = id => document.getElementById(id);
  const select = (group, value) => {
    for (const b of group.querySelectorAll("button")) {
      b.setAttribute("aria-pressed", String(b.textContent === String(value)));
    }
  };
  const range = byId("w");
  const buttons = byId("letter");
  const overlay = byId("difference");
  const plates = [...document.querySelectorAll("#glyphs figure")];
  let letter = 0;
  let generation = 0;
  const cache = new Map();

  // Each lossless sheet holds at most 48 positions for three fonts.
  // Visitors who only read the initial example download just one sheet.
  async function sample(index, w) {
    const sheet = Math.floor((w - 300) / data.perSheet);
    const local = (w - 300) % data.perSheet;
    const url = "../plates/u" + data.letters.codePointAt(index).toString(16) + "-" + sheet + ".webp";
    let resource = cache.get(url);
    if (!resource) {
      const img = new Image();
      img.src = url;
      resource = img.decode().then(() => img);
      resource.catch(() => cache.delete(url));
    }
    cache.delete(url);
    cache.set(url, resource);
    if (cache.size > 3) cache.delete(cache.keys().next().value);
    return {
      image: await resource,
      x: (local % data.columns) * 3 * data.em,
      y: Math.floor(local / data.columns) * data.em,
    };
  }

  // Use compositing only. This also works when the page is opened from disk.
  const layer = document.createElement("canvas");
  layer.width = layer.height = data.em;
  const tint = layer.getContext("2d");
  function draw(ctx, frame, family, color) {
    const { image, x, y } = frame;
    const s = data.em;
    tint.globalCompositeOperation = "copy";
    tint.drawImage(image, x + s * family, y, s, s, 0, 0, s, s);
    if (color) {
      tint.globalCompositeOperation = "screen";
      tint.fillStyle = color;
      tint.fillRect(0, 0, s, s);
    }
    ctx.drawImage(layer, 0, 0);
  }
  async function display() {
    const token = ++generation;
    const w = range.valueAsNumber;
    const over = overlay.getAttribute("aria-pressed") === "true";
    const char = data.letters[letter];
    select(buttons, char);
    select(byId("stops"), w);
    byId("value").textContent = w;
    byId("problem").textContent = "";
    byId("key").hidden = !over;
    byId("glyphs").setAttribute("aria-busy", "true");
    try {
      const [now, reference] = await Promise.all([sample(letter, w), over ? sample(letter, 400) : null]);
      if (generation !== token) return;
      const record = data.samples[letter][w - 300];
      plates.forEach((figure, i) => {
        const canvas = figure.querySelector("canvas");
        const ctx = canvas.getContext("2d");
        const family = data.families[i];
        ctx.globalCompositeOperation = "copy";
        draw(ctx, now, i, over ? "#c2391b" : null);
        if (reference) {
          ctx.globalCompositeOperation = "multiply";
          draw(ctx, reference, i, "#1668a3");
        }
        canvas.setAttribute("aria-label", family.name + "の「" + char + "」 太さ" + w + (over ? "と400の重ね合わせ" : ""));
        const readout = figure.querySelector("small");
        const correction = family.glyphs[letter].mid ? "500の差分あり" : "両端の差分のみ";
        const measure = char === "口" ?
          "横 " + record[i * 3 + 1].toFixed(1) + "　縦 " + record[i * 3 + 2].toFixed(1) :
          "黒み " + (record[i] / 100).toFixed(2) + "%";
        readout.replaceChildren(measure, document.createElement("br"), correction);
      });
      byId("legend").textContent = char === "口"
        ? "上の横画と左の縦画の幅です。1 emを1,000とし、1 em角の中心を通る縦線・横線上で画素の濃度を足しました。"
        : "黒みは1 em角に占めるインクの面積率。灰色の画素は濃度に応じて数えました。";
    } catch {
      if (generation !== token) return;
      for (const p of plates) {
        const c = p.querySelector("canvas");
        c.getContext("2d").clearRect(0, 0, c.width, c.height);
        c.setAttribute("aria-label", "見本を表示できません");
        p.querySelector("small").textContent = "";
      }
      byId("problem").textContent = "見本画像を読み込めませんでした。通信状態や plates フォルダーを確認し、太さを選び直してください。";
    } finally {
      if (generation === token) byId("glyphs").setAttribute("aria-busy", "false");
    }
  }
  function steps(slider, group, update) {
    slider.addEventListener("input", update);
    for (const button of group.querySelectorAll("button")) {
      button.addEventListener("click", () => {
        slider.value = button.textContent;
        update();
      });
    }
  }
  for (const [i, b] of [...buttons.querySelectorAll("button")].entries()) {
    b.addEventListener("click", () => { letter = i; display(); });
  }
  overlay.addEventListener("click", () => {
    overlay.setAttribute("aria-pressed", String(overlay.getAttribute("aria-pressed") !== "true"));
    display();
  });
  steps(range, byId("stops"), display);

  const probe = byId("probe-w");
  let positionGeneration = 0;
  async function mapWeight() {
    const turn = ++positionGeneration;
    const w = probe.valueAsNumber;
    const normalized = (w - 400) / 300;
    const knee = 5461 / 16384;
    const values = [normalized, ...data.families.map(f => {
      const y = f.peak / 16384;
      return normalized <= knee ? normalized * y / knee : y + (normalized - knee) * (1 - y) / (1 - knee);
    })];
    byId("probe-value").textContent = w;
    select(byId("probe-stops"), w);
    document.querySelectorAll("#axis-scale > div").forEach((row, i) => {
      row.querySelector("meter").value = values[i];
      row.querySelector("output").textContent = (values[i] * 100).toFixed(2) + "%";
    });
    const { base, delta, upem } = data.point;
    const factor = values[1];
    const [x, y] = base.map((v, i) => v + delta[i] * factor);
    for (const [i, axis] of ["x", "y"].entries()) {
      byId("math-" + axis).textContent = axis + " = " + base[i] + " − " +
        Math.abs(delta[i]) + " × " + factor.toFixed(4) + " ≈ " + [x, y][i].toFixed(2);
    }
    byId("coords").textContent = "（" + Math.round(x) + ", " + Math.round(y) + "）";
    const pin = byId("marker");
    const canvas = byId("tracking");
    const ctx = canvas.getContext("2d");
    canvas.setAttribute("aria-busy", "true");
    try {
      const frame = await sample(0, w);
      if (turn !== positionGeneration) return;
      draw(ctx, frame, 0);
      pin.hidden = false;
      pin.style.left = x / upem * 100 + "%";
      pin.style.top = (Math.round(data.em * 0.88) / data.em - y / upem) * 100 + "%";
      canvas.setAttribute("aria-label", "文選明朝「口」の太さ" + w + "、内側の右下の点");
    } catch {
      if (turn !== positionGeneration) return;
      pin.hidden = true;
      ctx.clearRect(0, 0, data.em, data.em);
      byId("coords").append("　見本を読み込めませんでした。");
    } finally {
      if (turn === positionGeneration) canvas.setAttribute("aria-busy", "false");
    }
  }
  steps(probe, byId("probe-stops"), mapWeight);
  mapWeight();
  display();
})();
