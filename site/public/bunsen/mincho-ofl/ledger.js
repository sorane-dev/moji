// Imports are local and additive. Never promote an older review to an approval.
globalThis.MinchoLedger = (() => {
  "use strict";
  const {address,codes,tsv}=MinchoProof;
  const header=["OFL","SHA256","番号","入力","置換","IPAmj","KAGE","OFL GID","判定","メモ"];
  const previous=["旧版SHA256","旧判定"];
  const labels=Object.freeze({review:"要修正",ok:"確認済み",pending:"旧版・再確認","":""});
  const state = value => Object.keys(labels).find(key=>labels[key]===value);
  const digest = s => /^[0-9a-f]{64}$/.test(s);
  const figure = s => /^(?:MJ|GJ)\d{6}$/.test(s);
  const route = r => r[1]==="gid" ? "入力経路なし" : r[1];
  function ledger(info,rows,names,idx) {
    function identify(row) {
      return row[6] || (row[2]>=0 ? names.ipa[row[2]] : "") || address(Math.max(...row.slice(2,5)));
    }
    function slots(r,view) {
      const selected=r.slice(2,5);
      if(view==="raw") return selected; // compatibility with earlier exports
      if(view==="gj" && r[7]>=0) selected[0]=r[7];
      else if(view!=="native" && idx) selected[0]=idx.ipOf(r);
      if(r[9]>=0) selected[2]=r[9];
      return selected;
    }
    function selection(i,aligned,gj) {
      const r=rows[i];
      if(gj && r[7]>=0) return {view:"gj"};
      if(!aligned && idx && idx.ipOf(r)!==r[2]) return {view:"native"};
      return {};
    }
    function fields(i,view) {
      const r=rows[i];
      return [identify(r),codes(r[0]),route(r),...slots(r,view).map(address)];
    }
    function save(records) {
      const extra=[...records.values()].some(v=>v.previous);
      const lines=[tsv(extra?[...header,...previous]:header)];
      for (const [i,v] of records) {
        const cells=[info.version,info.proof,...fields(i,v.view),labels[v.state],v.memo];
        if(extra) cells.push(v.previous||"",labels[v.was]||"");
        lines.push(tsv(cells));
      }
      return lines.join("\n")+"\n";
    }
    let exact;
    function read(text,records) {
      const lines=text.replace(/^\uFEFF/,"").split(/\r\n?|\n/);
      const head=lines.shift();
      if(head!==tsv(header) && head!==tsv([...header,...previous])) throw Error("検証サイトで保存したTSVを指定してください。");
      const count=head.split("\t").length;
      const result={added:[],skipped:[],conflicts:[],pending:0,duplicates:0};
      for(const [ix,line] of lines.entries()) {
        if (!line) continue;
        const fieldsIn=line.split("\t");
        const [,hash,label,,,,,,mark,memo,old="",was=""]=fieldsIn;
        const row=ix+2;
        const next=state(mark);
        if(fieldsIn.length!==count || !digest(hash) || !label || next===undefined ||
             memo.length>1000 || (old && !digest(old)) || state(was)===undefined ||
             (next==="pending" && !old)) {
          result.skipped.push(row);
          continue;
        }
        let i, record;
        if(hash===info.proof) {
          // On the same edition, preserve the actual route (including a GID
          // without a character and alternate sequences sharing a figure).
          if(!exact) {
            exact=new Map();
            for(const p of rows.keys()) {
              const add=(view,key=tsv(fields(p,view)))=>{
                const prev=exact.get(key);
                exact.set(key,prev===undefined || prev===p ? p : -1);
              };
              const r=rows[p];
              add();
              if(r[7]>=0) add("gj");
              if(idx && idx.ipOf(r)!==r[2]) add("native");
              if(r[9]>=0) add("raw");
            }
          }
          i=exact.get(fieldsIn.slice(2,8).join("\t"));
          record={state:next,memo};
          if(i>=0) {
            const r=rows[i];
            Object.assign(record,selection(i,fieldsIn[5]!==address(r[2]),r[7]>=0 && fieldsIn[5]===address(r[7])));
          }
          if(old) Object.assign(record,{previous:old,was:state(was)});
        } else {
          // An old GID, Unicode scalar or row number cannot establish identity.
          if(figure(label) && Object.hasOwn(names.admin,label)) i=names.admin[label];
          record={state:"pending",memo,previous:old||hash,was:old?state(was):next};
        }
        if(!Number.isInteger(i) || i<0 || !rows[i]) {
          result.skipped.push(row);
          continue;
        }
        const v=records.get(i);
        if(v) {
          if(v.memo===record.memo && v.state===record.state && v.previous===record.previous && v.was===record.was && v.view===record.view) result.duplicates++;
          else result.conflicts.push(row);
          continue;
        }
        if(!memo && !next && !old) continue;
        records.set(i,record);
        result.added.push(i);
        if(record.state==="pending") result.pending++;
      }
      return result;
    }
    return {identify,save,read,slots,selection};
  }
  return Object.freeze({ledger,header,labels,route,figure,tsv,digest});
})();
