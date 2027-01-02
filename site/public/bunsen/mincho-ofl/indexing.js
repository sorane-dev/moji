// The row format and flag names are emitted by mincho.inspection.catalog.
// Tested without browser globals. A font's slot is never a cross-font key.
globalThis.MinchoProof = (() => {
  "use strict";
  const labels = ["IPAmj", "KAGE MJ", "KAGE GJ", "KAGE EX", "OFL MJ", "OFL GJ", "OFL NS", "追加明朝"];
  const sets = { ipa: [0], kage: [1,2], ofl: [4,5,6], extra: [3] };
  const group = (slot) => slot >>> 16;
  const gid = (slot) => slot & 65535;
  const face = (slot) => labels[group(slot)];
  const address = (slot) => slot < 0 ? "" : face(slot) + ":" + gid(slot);
  const codes = (s) => s ? "U+" + s.replaceAll(" ", " U+") : "";
  const hex = (c) => c.toString(16).padStart(4, "0").toUpperCase();
  const string = (s) => s ? String.fromCodePoint(...s.split(" ").map(c => parseInt(c,16))) : "";
  function sheet(font, n) {
    if (!Number.isInteger(n) || n < 0 || n >= font.count) throw Error("GID out of bounds");
    return {
      src: "data/" + font.key + "/" + Math.floor(n/64) + ".svg",
      x: 2*(n % 8)+1, y: 2*(Math.floor(n/8) % 8)+1,
      blank: font.blank.includes(n), width: font.advance[n]/font.em,
      scale: font.scale[n] || 1
    };
  }
  function append(map, key, value) {
    const found = map.get(key);
    if (found) found.push(value);
    else map.set(key,[value]);
  }
  // Prefer a primary Unicode route, then one with more comparison columns.
  // All other inputs for that GID remain searchable.
  function rank(row) {
    const [key, tag, i, k, o] = row;
    if (row[9] >= 0) return 40; // same scalar with a full-em default, no fwid
    if (row[8] >= 0 && i >= 0) return -1;
    return (tag ? 0 : 64) + (i >= 0 ? 8 : 0) + (k >= 0 ? 4 : 0)
      + (o >= 0 ? 16 : 0) + (key.includes(" ") ? 0 : 1)
      + (parseInt(key,16) >= 0xF0000 ? 0 : 2);
  }
  function makeIndex(info, rows, names) {
    const flags = info.flags;
    const slots = new Map(), base = new Map(), exact = new Map(), post = new Map();
    const best = new Map(), scope = {};
    const all = rows.map((_,i)=>i);
    for (const [index, row] of rows.entries()) {
      const [key] = row;
      if (key) {
        append(base,key.split(" ")[0],index);
        append(exact,key,index);
      }
      for (const slot of row.slice(2,5)) {
        if (slot < 0) continue;
        append(slots,slot,index);
        const first = best.get(slot);
        if (first === undefined || rank(row) > rank(rows[first])) best.set(slot,index);
      }
    }
    names.ipa.forEach((name,g) => post.set(name.toUpperCase(),g));
    for (const [id, members] of Object.entries(sets)) {
      scope[id] = [];
      for (const member of members) {
        const font = info.fonts[info.faces[member]];
        if (!font) continue;
        for (let i=0; i<font.count; i++) {
          const pos = best.get(member * 65536 + i);
          if (pos === undefined) throw Error("Missing " + labels[member] + " GID " + i);
          scope[id].push(pos);
        }
      }
    }
    scope.all = all;
    scope.admin = Object.entries(names.admin).sort(([a],[b]) =>
      (a[0] === b[0] ? a.localeCompare(b) : b.localeCompare(a))).map(([,i]) => i);
    scope.unmatched = scope.ipa.filter(i => rows[i][5] & flags.unmatched);
    scope.wide = scope.unmatched.filter(i => rows[i][5] & flags.full_em);
    scope.othergap = scope.unmatched.filter(i => !(rows[i][5] & flags.full_em));
    scope.defaults = all.filter(i=>rows[i][5] & flags.default);
    scope.features = all.filter(i=>rows[i][1] && rows[i][1] !== "gid" && rows[i][2] >= 0 && !(rows[i][5] & flags.secondary));
    scope.added = scope.ofl.filter(i => rows[i][5] & flags.added);
    scope.replaced = scope.ofl.filter(i => rows[i][5] & flags.replaced);
    scope.direct = all.filter(i => !rows[i][1] && !(rows[i][5] & flags.secondary));
    const has = (r,flag) => Boolean(r[5] & flags[flag]);
    // Keep typed order, treat base characters as families, and treat a
    // following VS, combining mark or a quoted sequence as one input.
    function search(raw, aligned=false) {
      const query = raw.trim().slice(0,1500);
      if (!query) return all;
      const result = new Set();
      function add(values) { if (values) for (const i of values) result.add(i); }
      function slot(f,n) {
        if (n>=0 && n<65536) {
          const index = aligned && f===0 ? proof.ipa[n] : best.get(f*65536+n);
          if (index !== undefined) result.add(index);
        }
      }
      function inputs(singles) {
        for (let i=0; i<singles.length; i++) {
          const cp = singles[i], seq = [hex(cp)];
          while (i+1 < singles.length && (/\p{M}/u.test(String.fromCodePoint(singles[i+1]))
                 || singles[i+1] >= 0xE0100 && singles[i+1] <= 0xE01EF)) seq.push(hex(singles[++i]));
          add((seq.length === 1 ? base : exact).get(seq.join(" ")));
        }
      }
      const upper = query.toUpperCase();
      if (/^U\+[0-9A-F]{1,6}(?:\s+(?:U\+)?[0-9A-F]{1,6})*$/.test(upper)) {
        const points = upper.split(/\s+/).map(s => parseInt(s.replace(/^U\+/,""),16));
        if (points.every(c=>c<=0x10FFFF)) {
          if (points.length>1) add(exact.get(points.map(hex).join(" ")));
          inputs(points);
        }
      } else if (/^[0-9A-F]{4,6}(?: [0-9A-F]{4,6})+$/.test(upper)) {
        add(exact.get(upper));
      } else {
        const normal = upper.replace(/\b(KAGE|OFL)\s+(MJ|GJ|NS|EX)(?=\s*[:#])/g,"$1$2")
          .replace(/\b(IPA(?:MJ)?|KAGE(?:MJ|GJ|EX)?|OFL(?:MJ|GJ|NS)?|GID)\s*[:#]\s*/g,"$1:")
          .replace(/\bGID\s*(?=\d)/g,"GID:");
        const chars = query.split(/[\s,、]+/u);
        for (const [ix,t] of normal.split(/[\s,、]+/u).entries()) {
          const m = t.match(/^(IPA(?:MJ)?|KAGE(?:MJ|GJ|EX)?|OFL(?:MJ|GJ|NS)?|GID):(\d+)$/);
          if (m) {
            const prefix = m[1];
            labels.forEach((label,f) => {
              if (label.replace(" ","").toUpperCase().startsWith(prefix) || prefix==="GID") slot(f,Number(m[2]));
            });
          } else if (Object.hasOwn(names.admin,t)) {
            result.add(names.admin[t]);
          } else if (post.has(t)) {
            slot(0,post.get(t));
          } else if (/^U\+[0-9A-F]{1,6}$/.test(t)) {
            add(base.get(hex(parseInt(t.slice(2),16))));
          } else if (/^[0-9A-F]{4,6}$/.test(t) && base.has(t)) {
            add(base.get(t));
          } else if (t.startsWith("GSUB:")) {
            const tag = t.slice(5).toLowerCase();
            add(all.filter(i => rows[i][1].split("+").includes(tag)));
          } else if (t && !/^(?:[GM]J\d+|U\+|GID:|IPA(?:MJ)?:|OFL\w*:|KAGE\w*:)/.test(t)) {
            const cp = Array.from(chars[ix] || t, c=>c.codePointAt(0));
            if (cp.length>1) add(exact.get(cp.map(hex).join(" ")));
            inputs(cp);
          }
        }
        if (!result.size && (query === "," || query === "、")) inputs([query.codePointAt(0)]);
      }
      return Array.from(result);
    }
    function byFlag(list, value) {
      if (!value) return list;
      return list.filter(index => {
        const row = rows[index];
        const [,tag,i,k,o] = row;
        switch (value) {
          case "all3": return [i,k,o].every(s=>s>=0);
          case "ipo": return i>=0 && o<0;
          case "konly": return i<0 && k>=0 && o<0;
          case "oonly": return i<0 && k<0 && o>=0;
          case "kgo": return i<0 && k>=0 && o>=0;
          case "ipo2": return i>=0 && k<0 && o>=0;
          case "scalar": return !tag && !row[0].includes(" ");
          case "feature": return Boolean(tag && tag !== "gid");
          case "internal": return tag==="gid";
          default: return has(row,value);
        }
      });
    }
    const defaults=new Map();
    for(const i of scope.defaults) defaults.set(rows[i][0],i);
    // Choose the actual post name, even for the five historical kana whose
    // default cmap routes to another name. Preserve the native row separately.
    const ipOf = row => {
      const target = post.get(row[6]);
      if (target !== undefined && names.admin[row[6]] !== undefined) return target;
      return row[8] >= 0 ? row[8] : row[2];
    };
    const adminOfSlot = new Map();
    for (const i of scope.admin) {
      const row = rows[i];
      const ip = ipOf(row);
      for(const t of [ip,row[3],row[4]]) if(t>=0) {
        if (adminOfSlot.has(t)) throw Error("Shared registry glyph " + address(t));
        adminOfSlot.set(t,i);
      }
    }
    const proof = {};
    // A GID index must not lose a glyph when the nominal default changes.
    for(const [name,col] of [["ipa",2],["kage",3],["ofl",4],["replaced",4],["added",4]]) {
      proof[name]=scope[name].map(i=>{
        const row=rows[i], slot=row[col];
        if(adminOfSlot.has(slot)) return adminOfSlot.get(slot);
        if(col===2 && slot!==ipOf(row)) {
          // These historical kana aliases have a different post name and
          // are GIDs in their own right. Leave the other cells empty.
          return rows.push([row[0],row[1],slot,-1,-1,row[5],names.ipa[slot].toUpperCase()])-1;
        }
        return i;
      });
      const actual=proof[name].map(i=>col===2?ipOf(rows[i]):rows[i][col]);
      if(actual.some((g,p)=>g!==rows[scope[name][p]][col])) throw Error("Wrong aligned index " + name);
    }
    const mark = i => {
      if (i>=all.length) return i;
      const row = rows[i];
      return names.admin[row[6]] ?? adminOfSlot.get(row[4]) ?? adminOfSlot.get(row[3]) ?? adminOfSlot.get(row[2]) ?? i;
    };
    function byID(matches) {
      return Array.from(new Set(matches.map(mark)));
    }
    return {scope, slots, exact, base, best, has, search, byFlag, defaults, proof, ipOf, byID, adminOfSlot};
  }
  // Compare the previous proof by registered figure number. One figure may
  // have several probes, several inputs or more than one copy of a radical.
  function reviewGroups(admin, rows, edits, figures) {
    const wanted = new Set(figures);
    const round = admin.filter(i => wanted.has(rows[i][6]));
    if (round.length !== figures.length || wanted.size !== figures.length)
      throw Error("Unknown or repeated figure in the review list");
    const parts = i => (edits[rows[i][6]]?.[1] || "").split("・").filter(Boolean);
    const groups = [];
    if (round.length) {
      const common = new Set(parts(round[0]));
      for (const i of round) {
        const present = parts(i);
        for (const p of common) if (!present.includes(p)) common.delete(p);
      }
      for (const part of common) {
        const list = admin.filter(i => parts(i).includes(part));
        if (list.length > round.length) groups.push({part, list});
      }
      // When a review spans several families, the first part in the
      // checklist is the family. A secondary radical can recur by chance.
      // Keep one mixed list when there is no meaningful partition.
      if (!common.size) {
        const byPart = new Map();
        for (const i of round) append(byPart,parts(i)[0],i);
        if (!byPart.has(undefined) && byPart.size <= 6 && [...byPart.values()].every(ids => ids.length > 1)) {
          for (const [part,changed] of byPart) {
            const list = admin.filter(i => parts(i).includes(part));
            groups.push({part,list,changed});
          }
        }
      }
    }
    return {round, groups};
  }
  // Use the base character for grouping only. The comparison and its
  // verdict remain bound to each individual registered figure.
  function variantPeers(admin, rows, round) {
    const base = i => rows[i][0].split(" ")[0];
    const families = new Map(round.map(i => [base(i),[]]));
    for (const i of admin) {
      const key = base(i);
      if (key) families.get(key)?.push(i);
    }
    return [...families.values()].filter(group => group.length > 1).flat();
  }
  function nextOpen(list,pos,decided) {
    for(let k=1; k<list.length; k++) {
      const p=(pos+k)%list.length;
      if(!decided(list[p])) return p;
    }
    return -1;
  }
  function tsv(values) {
    return values.map(v => {
      const text = String(v ?? "").replace(/[\n\r\t]+/g," ");
      return /^\s*[=+@-]/.test(text) ? "'" + text : text;
    }).join("\t");
  }
  return Object.freeze({gid, group, face, address, sheet, codes, string, hex, makeIndex, reviewGroups, variantPeers, nextOpen, tsv});
})();
