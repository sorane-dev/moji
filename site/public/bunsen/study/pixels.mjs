// Keep the same size and placement when stepping through the reviewed drawings.
const view = { size: 24, x: 0, y: 0, binary: false };

export function pixelCell({ sizes, shifts, pad }, { size, x, y }, column) {
  const stride = Math.max(...sizes) + 2 * pad;
  const left = (shifts.indexOf(x) * 3 + column) * stride;
  const top = (sizes.indexOf(size) * shifts.length + shifts.indexOf(y)) * stride;
  return { left, top, side: size + 2 * pad };
}

function paint(figure, image, rect, binary) {
  const { left, top, side } = rect;
  const small = document.createElement("canvas");
  small.width = small.height = side;
  const ctx = small.getContext("2d");
  ctx.drawImage(image, left, top, side, side, 0, 0, side, side);
  if (binary) {
    // The sheet stores white minus ink coverage, so 127 corresponds to 128/255 ink.
    const pixels = ctx.getImageData(0, 0, side, side);
    const data = pixels.data;
    for (let i = 0; i < data.length; i += 4) {
      data[i] = data[i + 1] = data[i + 2] = data[i] < 128 ? 0 : 255;
    }
    ctx.putImageData(pixels, 0, 0);
  }
  const large = document.createElement("canvas");
  large.width = large.height = side;
  large.getContext("2d").drawImage(small, 0, 0);
  figure.replaceChildren(figure.firstElementChild, large, small);
}

export function pixelView(label, samples, versions, retry) {
  const panel = document.getElementById("pixel-view").content.firstElementChild.cloneNode(true);
  const status = panel.querySelector(".pixel-status");
  const image = new Image();
  const figures = ["GJ追加明朝", ...versions.map(v => "ゴシック " + v)].map(name => {
    const figure = document.createElement("figure");
    const title = document.createElement("figcaption");
    title.textContent = name;
    figure.append(title);
    panel.querySelector(".pixel-grid").append(figure);
    return figure;
  });
  let ready = false;
  function refresh() {
    if (!ready) return;
    figures.forEach((fig, i) => paint(fig, image, pixelCell(samples, view, i), view.binary));
  }
  const { sizes, shifts } = samples;
  for (const field of ["size", "x", "y", "binary"]) {
    const input = panel.querySelector(`[name="${field}"]`);
    if (field === "binary") input.checked = view.binary;
    else {
      for (const n of field === "size" ? sizes : shifts) {
        input.add(new Option((field === "size" ? n : n / 64) + " px", n));
      }
      input.value = view[field];
    }
    input.onchange = () => {
      view[field] = field === "binary" ? input.checked : Number(input.value);
      refresh();
    };
  }
  image.onload = () => {
    status.hidden = true;
    ready = true;
    refresh();
  };
  image.onerror = () => {
    const button = document.createElement("button");
    button.textContent = "画素の見本を読み込めませんでした。再試行";
    button.onclick = retry;
    status.replaceChildren(button);
  };
  image.src = "data/" + (samples.prefix || "") + label + ".png";
  return panel;
}
