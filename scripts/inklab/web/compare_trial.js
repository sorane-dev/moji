"use strict";
// Responses stay in memory. The allocation is deterministic so four readers
// can see the same prompts in a different order of method assignment.
function allocation(seed,group,count) {
  let state=seed>>>0;
  function swap(a){
    for(let i=a.length-1;i>0;i--){
      state=(Math.imul(state,1664525)+1013904223)>>>0;
      let j=Math.floor(state/4294967296*(i+1));
      [a[i],a[j]]=[a[j],a[i]];
    }
    return a;
  }
  const available=swap(letters.map((_,i)=>i)),deck=[];
  const reading=["draw","press","kage","target"];
  const likeness=["kage","press","simple","target"];
  let k=0;
  for(const type of ["read","style"]){
    let section=[];
    for(let b=0;b<count/32;b++){
      const faces=swap([0,1,2,3]);
      const rivals=swap(likeness.slice());
      const order=swap(reading.slice());
      for(let i=0;i<4;i++)for(let j=0;j<4;j++){
        const face=faces[i],index=available[k++],methods=type==="read"?
          [order[(j+group)%4]]:["draw",rivals[j]];
        if(type==="style" && (i+j+group+b)%2)methods.reverse();
        section.push({type,face,index,methods});
      }
    }
    deck.push(...swap(section));
  }
  return deck;
}
let trial=null,question=0,busy=false;
function clearTest(){
  trial=null;question=0;busy=false;
  for(const id of ["reply","progress","responseHint","warning"]) {
    if(id==="reply")$(id).value="";else $(id).textContent="";
  }
  for(const id of ["questions","finish"])$(id).hidden=true;
  $("setup").hidden=false;
  $("look").disabled=false;
  $("masked").disabled=false;
}
function fresh(){
  $("seed").value=1+crypto.getRandomValues(new Uint32Array(1))[0]%999999999;
}
function begin(){
  const seed=Number($("seed").value),group=$("group").selectedIndex,
    size=Number($("scale").value),count=Number($("size").value);
  if(!Number.isInteger(seed)||seed<1||seed>999999999)throw Error("出題番号は1〜999999999の整数にします。");
  question=0;
  const deck=allocation(seed,group,count);
  trial={format:"ink-lab-comparison/1",digest:DATA.digest,seed,group,size,count,viewed:hasSeen,answers:[],deck};
  $("questions").hidden=false;
  $("setup").hidden=true;
  $("look").disabled=true;
  $("masked").disabled=true;
  $("study").scrollIntoView({block:"start"});
  return present();
}
async function present(){
  busy=true;
  const {deck,size}=trial,item=deck[question],read=item.type==="read",row=DATA.faces[item.face];
  $("warning").textContent="";
  $("progress").textContent=(question+1)+" / "+deck.length;
  $("task").textContent=read?"何という字ですか":"手本と書体が揃うのはどちらですか";
  $("responseHint").textContent=read?"同じ字を一字だけ入力してください。Enter でも送れます。":"上の16字と、下の左右の候補を比べてください。";
  $("reply").value="";
  $("typed").hidden=!read;
  $("choice").hidden=read;
  $("stimulus").replaceChildren();
  $("showrefs").replaceChildren();
  const requests=[];
  function add(dst,tile,label,px){
    const c=canvas(label);
    c.style.width=px+"px";
    $(dst).append(c);requests.push(paint(c,tile));
  }
  if(!read)for(const t of row.probes)add("showrefs",t,"手本",size);
  item.methods.forEach((m,i)=>add("stimulus",row.rows[m].tiles[item.index],read?"問題":(i?"右":"左"),size));
  for(const el of document.querySelectorAll("#questions button,#reply"))el.disabled=true;
  await Promise.all(requests);
  for(const el of document.querySelectorAll("#questions button,#reply"))el.disabled=false;
  if(read)$("reply").focus({preventScroll:true});
  busy=false;
}
function respond(value){
  if(busy||!trial||question>=trial.count)return;
  const item=trial.deck[question],isText=item.type==="read";
  if(isText && value!==null){
    value=value.trim();
    if(Array.from(value).length!==1||!/^[\p{Script=Han}々〇]$/u.test(value)){
      $("warning").textContent="読みではなく、漢字を一字だけ入れてください。判断が難しければ「わからない」を選べます。";
      return;
    }
  }
  busy=true;
  trial.answers.push({...item,char:letters[item.index],answer:value});
  question++;
  if(question<trial.count)return present();
  finish();
}
function finish(){
  busy=false;
  $("look").disabled=$("masked").disabled=false;
  $("questions").hidden=true;
  $("finish").hidden=false;
  $("warning").textContent="";
  $("counts").replaceChildren();
  $("progress").textContent="完了　"+trial.count+"問";
  const read=node("article"),style=node("article");
  const rows=trial.answers;
  read.append(node("h3","一字を読む　／　入力が一致"));
  for(let m of ["kage","draw","press","target"]){
    const a=rows.filter(x=>x.type==="read" && x.methods[0]===m);
    read.append(node("p",names[m]+"　"+a.filter(x=>x.answer===x.char).length+" / "+a.length+"　不明 "+a.filter(x=>x.answer===null).length));
  }
  style.append(node("h3","手本に馴染む方　／　新案と比較"));
  for(let m of ["kage","press","simple","target"]){
    const a=rows.filter(x=>x.type==="style"&&x.methods.includes(m));
    const chosen=a.map(x=>x.answer==="left"?x.methods[0]:x.answer==="right"?x.methods[1]:x.answer);
    const n=q=>chosen.filter(x=>x===q).length;
    style.append(node("p","新案 "+n("draw")+" 対 "+names[m]+" "+n(m)+"　同 "+n("same")+"　不明 "+n("unknown")));
  }
  $("counts").append(read,style);
  const view=table(["問題","書体","字","出題した案","回答"]);
  rows.forEach((item,i)=>{
    const open=button(item.char,()=>{show("desk");$("face").selectedIndex=item.face;focusLetter(item.index);});
    const labels={left:"左",right:"右",same:"同程度",unknown:"不明"};
    row(view,[i+1,faceName(item.face),open,item.methods.map(m=>names[m]).join(" ／ "),item.type==="read"?(item.answer||"不明"):labels[item.answer]]);
  });
  $("review").replaceChildren(view);
  $("study").scrollIntoView({block:"start"});
}
function install(){
  fresh();
  on("begin",begin);
  on("unknown",()=>respond(null));
  on("nextAnswer",()=>respond($("reply").value));
  on("fresh",fresh);
  on("answers",()=>{
    if(!trial||trial.answers.length!==trial.count)return;
    const {deck,...output}=trial;
    download(new Blob([JSON.stringify(output,null,2)+"\n"],{type:"application/json"}),"inspection-"+trial.seed+"-"+String.fromCharCode(65+trial.group)+".json");
  });
  on("again",()=>{clearTest();fresh()});
  $("reply").addEventListener("keydown",e=>{
    if(e.key==="Enter"&&!e.isComposing&&!e.repeat&&e.keyCode!==229){e.preventDefault();guard(()=>respond($("reply").value))}
  });
  for(const b of document.querySelectorAll("[data-vote]"))b.addEventListener("click",()=>guard(()=>respond(b.dataset.vote)));
}
