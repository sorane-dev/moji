import { test } from "node:test";
import assert from "node:assert/strict";
import { sizes, sourceRect, selectRows } from "./gallery_model.mjs";
const rows = [
  {id:"GJ000012",before:true,after:false,review:true,128:[.8,.6],24:[.8,.9]},
  {id:"GJ000013",before:false,after:true,128:[.5,.6],24:[.9,.7]},
  {id:"GJ000021",before:false,after:false,lost:true,group:"崩し字候補",128:[.6,.9],24:[.7,.75]}
];

test("filter regressions with and without a search", () => {
  assert.deepEqual(selectRows(rows,{filter:"worse",query:" gj0000 "}), [0]);
  assert.deepEqual(selectRows(rows,{filter:"better",query:"12"}), []);
  assert.deepEqual(selectRows(rows,{filter:"cursive"}), [2]);
  assert.deepEqual(selectRows(rows,{filter:"lost"}), [2]);
  assert.deepEqual(selectRows(rows,{filter:"review"}), [0]);
  assert.deepEqual(selectRows(rows,{filter:"fail"}), [0,2]);
});
test("ranking follows the displayed size", () => {
  assert.deepEqual(selectRows(rows, {sort:"drop"}), [0,1,2]);
  assert.deepEqual(selectRows(rows, {sort:"drop",size:24}), [1,2,0]);
  assert.deepEqual(selectRows(rows, {sort:"gain"}), [2,1,0]);
});
test("separate reference findings from predicted confidence", () => {
  const batch = rows.map((r,i)=>({...r,corrected:i===1,risk:[.4,.05,.1][i]}));
  assert.deepEqual(selectRows(batch,{filter:"corrected"}),[1]);
  assert.deepEqual(selectRows(batch,{filter:"missed"}),[2]);
  assert.deepEqual(selectRows(rows,{filter:"missed"}),[]);
  assert.deepEqual(selectRows([{...rows[0],persistent:[24]},...rows],{filter:"persistent"}),[0]);
  assert.deepEqual(selectRows(batch,{sort:"risk"}),[0,2,1]);
});
test("pixel crops stay inside the 1280 by 456 atlas", () => {
  for (const n of sizes) {
    for (const col of [-1,0,1,2,3]) {
      const [x,y,w,h]=sourceRect(col,n,256);
      assert.ok(x+w<=1280 && y+h<=456 && w===h);
    }
  }
  assert.deepEqual(sourceRect(3,256),[768,200,256,256]);
  assert.deepEqual(sourceRect(0,128),[0,72,128,128]);
  assert.deepEqual(sourceRect(-1,24,128),[1024,0,128,128]);
});
