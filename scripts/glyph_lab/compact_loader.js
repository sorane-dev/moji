// Offline proof. Restore the standalone offsets of each OT face. The
// checksums and head.checkSumAdjustment are the original standalone ones.
const builds = __COMPACT_FILES__;
const fileBox = el("fontFile");
const statusLine = el("status");
const loadedFaces = [];
const hexDigest = async data => Array.from(new Uint8Array(
  await crypto.subtle.digest("SHA-256", data)), b => b.toString(16).padStart(2,"0")).join("");

async function openFont(file) {
  if (!file || !Object.values(builds).some(b => b.bytes === file.size))
    throw Error("この版の配布ZIPに入っている .otc を選んでください。");
  const buf = await file.arrayBuffer();
  if (!globalThis.crypto?.subtle) throw Error("このファイルを新しいブラウザでローカルから開いてください。");
  const build = builds[await hexDigest(buf)];
  if (!build) throw Error("配布ファイルと一致しません。未編集の .otc を選んでください。");
  const input = new DataView(buf);
  if (input.getUint32(0)!==0x74746366 || input.getUint32(8)!==2) throw Error("OTCの形式が違います。");
  const offset = [input.getUint32(12), input.getUint32(16), buf.byteLength];
  const faces = [];
  for (let i=0; i<2; i++) {
    const font = buf.slice(offset[i],offset[i+1]);
    const sfnt = new DataView(font);
    for (let j=0; j<sfnt.getUint16(4); j++) {
      const at = 20+j*16;
      sfnt.setUint32(at,sfnt.getUint32(at)-offset[i]);
    }
    if (await hexDigest(font)!==build.faces[i]) throw Error("フォント面の復元に失敗しました。");
    const face = new FontFace(i ? "DuoProofGJ" : "DuoProofMJ",font,{weight:"300 700"});
    faces.push(await face.load());
  }
  for (const face of loadedFaces) document.fonts.delete(face);
  loadedFaces.length=0;
  for (const face of faces) {
    document.fonts.add(face);
    loadedFaces.push(face);
  }
  if (el("editor").hidden) {
    addCards("mj",mj);
    addCards("gj",gj);
    reset();
  }
  el("editor").hidden=false;
  await document.fonts.ready;
  statusLine.dataset.mode=build.variant;
  statusLine.textContent=build.title+"　"+(file.size/1e6).toFixed(2)+" MB　／　2面の照合が完了しました。"+
    (build.variant==="Screen" ? "ヒントの反映はOS・ブラウザによって異なります。" : "本文を直接編集できます。");
}

fileBox.onchange=async () => {
  const file=fileBox.files[0];
  if (!file) return;
  fileBox.disabled=true;
  statusLine.textContent="同梱のフォントと照合しています…";
  try {
    await openFont(file);
  } catch(error) {
    statusLine.dataset.mode="error";
    statusLine.textContent=error.message+" "+(loadedFaces.length ? "前の書体を表示しています。" : "");
  } finally {
    fileBox.value="";
    fileBox.disabled=false;
  }
};
