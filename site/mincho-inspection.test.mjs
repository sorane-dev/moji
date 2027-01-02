import assert from "node:assert/strict";
import { test } from "node:test";
import "./public/bunsen/mincho-ofl/indexing.js";
import "./public/bunsen/mincho-ofl/ledger.js";

const { reviewGroups } = globalThis.MinchoProof;
const { ledger } = globalThis.MinchoLedger;

const labels = ["MJ021450", "MJ021451", "MJ046217", "MJ004607"];
const rows = [
  ["8265 E0100", "", 3, 65538, 262154, 0, labels[0]],
  ["8265 E0101", "", 4, 65537, 262156, 0, labels[1]],
  ["26AA4", "", 6, 65536, 262155, 0, labels[2]],
  ["46EE", "", 2, 65539, 262157, 0, labels[3]],
];
const admin = [3, 0, 1, 2];
const edits = {
  MJ021450: ["0.007", "舟・耳・戈"],
  MJ021451: ["seen", "舟・耳・戈"],
  MJ046217: ["0.007", "舟・方"],
  MJ004607: ["seen", "言"],
};

test("the latest review preserves MJ order and includes unchanged peers only in the group", () => {
  const selected = reviewGroups(admin, rows, edits, [labels[2], labels[0]]);
  assert.deepEqual(selected.round, [0, 2]);
  assert.deepEqual(selected.groups, [{ part: "舟", list: [0, 1, 2] }]);
  assert.deepEqual(reviewGroups(admin, rows, edits, []).groups, []);
  assert.deepEqual(reviewGroups(admin, rows, edits, [labels[1], labels[3]]).groups, []);
  assert.throws(() => reviewGroups(admin, rows, edits, [labels[1], labels[1]]));
  assert.throws(() => reviewGroups(admin, rows, edits, ["MJ999999"]));
});

test("reviews carry across Regular builds by figure number and hash, including undecided notes", () => {
  const names = { admin: Object.fromEntries(labels.map((name, i) => [name, i])) };
  const first = { proof: "a".repeat(64), version: "0.007" };
  const second = { ...first, proof: "b".repeat(64) };
  const records = new Map([
    [0, { state: "ok", memo: "右上" }],
    [1, { state: "", memo: "耳の終筆" }],
  ]);
  const a = ledger(first, rows, names);
  const saved = a.save(records);
  const same = new Map();
  assert.equal(a.read(saved, same).pending, 0);
  assert.deepEqual(same, records);
  const reordered = [rows[1], rows[0]];
  const b = ledger(second, reordered, { admin: { MJ021450: 1, MJ021451: 0 } });
  const changed = new Map();
  assert.equal(b.read(saved, changed).pending, 2);
  assert.deepEqual(changed.get(1), {
    state: "pending", was: "ok", previous: first.proof, memo: "右上",
  });
  assert.equal(changed.get(0).memo, "耳の終筆");
  const roundtrip = new Map();
  b.read(b.save(changed), roundtrip);
  assert.deepEqual(roundtrip, changed);
  assert.equal(b.read(saved, changed).duplicates, 2);
  assert.equal(b.read(saved.replace("右上", "修正"), changed).conflicts.length, 1);
  assert.deepEqual(changed, roundtrip);
});

test("mixed reviews can isolate changes by primary component without dropping peers", () => {
  const all = [...rows, ["8265 E0102", "", 7, 65540, 262158, 0, "MJ040000"]];
  const ids = [0, 1, 2, 3, 4];
  const mixed = { ...edits, MJ046217: ["seen", "言・方"], MJ040000: ["seen", "舟"] };
  const x = reviewGroups(ids, all, mixed, labels);
  assert.deepEqual(x.groups, [
    { part: "舟", list: [0, 1, 4], changed: [0, 1] },
    { part: "言", list: [2, 3], changed: [2, 3] },
  ]);
  const { variantPeers } = globalThis.MinchoProof;
  assert.deepEqual(variantPeers(ids, all, x.round), [0, 1, 4]);
  assert.deepEqual(variantPeers(ids, all, [1, 3]), [0, 1, 4]);
  assert.deepEqual(variantPeers(ids, all, [3]), []);
  assert.deepEqual(variantPeers(ids, all, []), []);
});

test("records name the reference on screen and round-trip raw, aligned, GJ and width paths", () => {
  const first = ["4E42", "", 8190, 65538, 262154, 0, "MJ006373", -1, 8191, -1];
  const entries = [
    first,
    ["2260", "fwid", 469, -1, -1, 0, "", -1, -1, 263415],
    ["100000", "", -1, 131074, 327682, 0, "GJ000001", 458757, -1, -1],
  ];
  const names = { ipa: {469:"j698"}, admin: {MJ006373:0,GJ000001:2} };
  const info = { version:"0.007",proof:"d".repeat(64) };
  const log = ledger(info,entries,names,{ipOf:r=>r[8] >= 0 ? r[8] : r[2]});
  for (const aligned of [true,false]) {
    const a=new Map([
      [0,{state:"review",memo:"乂",...log.selection(0,aligned,false)}],
      [1,{state:"",memo:"既定全角"}],
      [2,{state:"ok",memo:"",...log.selection(2,true,true)}],
    ]);
    const data=log.save(a);
    assert.ok(data.includes(aligned?"IPAmj:8191":"IPAmj:8190"));
    assert.ok(data.includes("OFL MJ:1271"));
    assert.ok(data.includes("追加明朝:5"));
    const b=new Map();
    assert.equal(log.read(data,b).added.length,3);
    assert.deepEqual(b,a);
    assert.deepEqual(log.read(data.replace("OFL MJ:1271",""),new Map()).skipped,[]);
    assert.deepEqual(log.read(data.replace(/IPAmj:819[01]/,"IPAmj:9505"),new Map()).skipped,[2]);
  }
});

test("next unreviewed row wraps, skips decisions and does not cycle back to self", () => {
  const {nextOpen}=globalThis.MinchoProof;
  const order=[51,35,2,17], decided=i=>[35,17].includes(i);
  assert.equal(nextOpen(order,0,decided),2);
  assert.equal(nextOpen(order,2,decided),0);
  assert.equal(nextOpen(order,2,i=>i!==2),-1);
  assert.equal(nextOpen([5],0,()=>false),-1);
  assert.equal(nextOpen([],0,()=>false),-1);
});
