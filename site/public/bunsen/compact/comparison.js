"use strict";
(() => {
  const { comparison: data } = window.bunsenProbes;
  const choices = ["pixels", "weights"].map(id => document.getElementById(id));
  const captions = ["旧版", "文選KAGE明朝", "濃度差の5倍"];
  const canvases = document.querySelectorAll(".comparison canvas");
  const message = document.getElementById("error");
  const measure = document.getElementById("measure");
  const score = document.getElementById("score");
  let token = 0;

  async function render() {
    const turn = ++token;
    const [px, w] = choices.map(group => parseInt(group.querySelector('[aria-pressed="true"]').textContent, 10));
    const s = px + 2 * data.padding;
    const sheet = new Image();
    message.textContent = "";
    measure.textContent = px + " px・太さ" + w;
    score.textContent = "…";
    sheet.src = "../plates/comparison-" + px + ".webp";
    try {
      await sheet.decode();
      if (token !== turn) return;
      if (sheet.width !== s * 3 || sheet.height !== s * data.weights.length) throw Error("sheet size");
      canvases.forEach((canvas, i) => {
        canvas.width = canvas.height = s;
        canvas.setAttribute("aria-label", captions[i] + "の齋、" + measure.textContent);
        canvas.getContext("2d").drawImage(sheet, s * i, s * data.weights.indexOf(w), s, s, 0, 0, s, s);
      });
      score.textContent = data.iou[px + "-" + w].toFixed(5);
    } catch {
      if (token !== turn) return;
      canvases.forEach(c => c.getContext("2d").clearRect(0, 0, c.width, c.height));
      score.textContent = "—";
      message.textContent = "比較画像を読み込めませんでした。通信状態や plates フォルダーを確認してからサイズを選び直してください。";
    }
  }
  for (const group of choices) {
    const keys = group.querySelectorAll("button");
    for (const button of keys) {
      button.addEventListener("click", () => {
        keys.forEach(other => other.setAttribute("aria-pressed", String(button === other)));
        render();
      });
    }
  }
  render();
})();
