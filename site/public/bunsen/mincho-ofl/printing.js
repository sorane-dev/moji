// All samples are cut from the corresponding face of the inspected font.
globalThis.MinchoPrint = (() => {
  "use strict";
  const {sheet, gid} = MinchoProof;
  const $ = id => document.getElementById(id);
  const num = n => n.toLocaleString("ja-JP");
  function element(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined) el.textContent = text;
    return el;
  }
  function useFont(font, n) {
    const image = sheet(font,n);
    const node = element("span","art");
    node.style.setProperty("--x",image.x);
    node.style.setProperty("--y",image.y);
    node.style.setProperty("--factor",image.scale);
    node.style.backgroundImage = "url(" + image.src + ")";
    return node;
  }
  function form(font, n, name, detail, label) {
    const box = element("span","form");
    if (name) box.append(element("strong",null,name));
    const sample = element("span","sample");
    const num = element("code");
    if (font) {
      const image = sheet(font,n);
      const actual = font.gids?.[n] ?? n;
      if (image.blank) {
        sample.classList.add("empty");
        sample.append(element("span","caption","空白"));
      } else {
        sample.append(useFont(font,n));
      }
      sample.setAttribute("role","img");
      sample.setAttribute("aria-label",font.name + " GID " + actual + (image.blank ? " 空白" : ""));
      num.textContent = (label ? label + " " : "") + "GID " + actual;
      box.title = num.textContent + " ・ 送り幅 " + font.advance[n] + " / " + font.em;
    } else {
      sample.classList.add("empty");
      sample.append(element("span","caption","未収録"));
      num.textContent = "—";
    }
    box.append(sample,num);
    if (detail) box.append(element("small",null,font ? "幅 " + font.advance[n] + " / " + font.em : "該当なし"));
    return box;
  }
  function clipping(tokens, read) {
    const sizes = tokens.filter(t=>t>=0).map(t=>{
      const font = read(t);
      const n = gid(t);
      return font.clip?.[n] || (font.scale[n] ? 2/font.scale[n] : Math.max(1.3,font.advance[n]/font.em+.12));
    });
    return Math.max(1.3,...sizes);
  }
  function setGrid(name) {
    $(name).classList.toggle("ruled",$("grid").checked);
  }
  function setSize() {
    document.body.style.setProperty("--em",$("size").value+"px");
  }
  function pages(total,page,n) {
    const end = Math.max(1,Math.ceil(total/n));
    $("page").max = end;
    $("page").value = page;
    $("pages").textContent = "/ " + num(end);
    if ($("pagecopy")) $("pagecopy").textContent = num(page)+" / "+num(end);
    for (const el of document.querySelectorAll("[data-step]")) {
      el.disabled = el.dataset.step==="-1" ? page <= 1 : page >= end;
    }
  }
  function local() {
    if (location.protocol === "file:") {
      for (const a of document.querySelectorAll(".home")) a.href="index.html";
    }
  }
  function clamp(v, min, max) {
    return Math.min(max,Math.max(min,parseInt(v,10)||min));
  }
  function fail(error) {
    console.error(error);
    $("waiting").hidden = false;
    $("waiting").textContent = "索引を開けませんでした。検証サイトのZIPをすべて展開し、dataフォルダーと同じ階層のHTMLを開いてください。";
  }
  async function copy(value,button) {
    const text = button.textContent;
    try {
      await navigator.clipboard.writeText(value);
      button.textContent = "コピーしました";
      setTimeout(()=>{ button.textContent=text; },1500);
    } catch {
      window.prompt("コピーする内容",value);
    }
  }
  return {element,$,num,useFont,form,clipping,setGrid,setSize,pages,local,clamp,fail,copy};
})();
