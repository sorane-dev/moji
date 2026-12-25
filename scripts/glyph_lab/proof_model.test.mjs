import { test } from "node:test";
import assert from "node:assert/strict";
import { parseLines, filterGlyphs } from "./proof_model.mjs";

const rows = [
  {id:"GJ000123",cp:0xf0000,pua:"U+F0000",changed:[24],lost:[24],cursive:true,low:true},
  {id:"GJ000127",cp:0xf0001,pua:"U+F0001",changed:[128],lost:[],low:false},
  {id:"GJ000128",cp:0xf0002,pua:"U+F0002",changed:[],lost:[],low:true}
];

test("filter the proof by review status, ID and private-use mapping", () => {
  assert.deepEqual(filterGlyphs(rows, "ＧＪ０００１","large"),[rows[1]]);
  assert.deepEqual(filterGlyphs(rows, "u+f0002","stable"),[rows[2]]);
  assert.deepEqual(filterGlyphs(rows, "","missed"),[rows[0]]);
  assert.deepEqual(filterGlyphs(rows, "","lost"),[rows[0]]);
  assert.deepEqual(filterGlyphs(rows, "123","stable"),[]);
});
test("typeset supplementary characters in order and report missing numbers", () => {
  const {text,missing}=parseLines(rows,"gj000123、１２８ １２７\nGJ4 123 abc");
  assert.equal(text,String.fromCodePoint(0xf0000,0xf0002,0xf0001,10,0xf0000));
  assert.deepEqual(missing,["GJ4","ABC"]);
});

test("isolate differences at the requested size across both audits", () => {
  const both = [...rows, {...rows[2], extra: [26, 128]}];
  assert.deepEqual(filterGlyphs(both, "", "size-128"),[rows[1],both[3]]);
  assert.deepEqual(filterGlyphs(both, "", "size-26"),[both[3]]);
  assert.deepEqual(filterGlyphs(both, "123", "size-26"),[]);
  assert.deepEqual(filterGlyphs(both, "", "size-48"),[]);
});
