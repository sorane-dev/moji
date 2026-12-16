/* Same renderer in the browser and in the native/wasm comparison. */
function skeleton(bank, key) {
  const own = (object, name) => Object.hasOwn(object, name)
  const ai = own(bank.catalog, key)
  const index = ai ? bank.catalog : bank.kanji
  if (!own(index, key)) return null
  const source = ai ? bank.frozen : bank.forms
  const seen = new Set()
  const output = []
  function visit(id) {
    if (seen.has(id)) return
    seen.add(id)
    if (!own(source, id)) throw new Error("原稿の参照先を取得できません。")
    const [raw, refs] = source[id]
    output.push(id + " | | " + raw)
    for (const name of refs) visit(name)
  }
  visit(index[key])
  return output.join("\n")
}

function makePen(module) {
  let api = new WebAssembly.Instance(module, {}).exports
  const encoder = new TextEncoder()
  const decoder = new TextDecoder()
  return function shape(raw, weight = "R") {
    const data = encoder.encode(weight + raw)
    if (data.length > 131072) throw new Error("原稿は128 KB未満にしてください。")
    try {
      const input = api.reserve(data.length)
      new Uint8Array(api.memory.buffer, input, data.length).set(data)
      const output = api.render()
      const result = JSON.parse(decoder.decode(new Uint8Array(api.memory.buffer, output, api.count())))
      if (result.error) throw new Error(result.error)
      return result
    } catch (err) {
      if (!(err instanceof WebAssembly.RuntimeError)) throw err
      api = new WebAssembly.Instance(module, {}).exports
      throw new Error("この原稿を描画できません。座標と部品を確認してください。")
    }
  }
}

/* No analytics or storage. The answer key is disclosed only at the end.
   Keep all original strokes except the chosen terminal's own stroke. */
function shuffled(values) {
  const a=[...values]
  for(let i=a.length-1;i>0;i--){
    const j=Math.floor((i+1)*crypto.getRandomValues(new Uint32Array(1))[0]/4294967296)
    ;[a[i],a[j]]=[a[j],a[i]]
  }
  return a
}
function makeQuestions(){
  const used=new Set(), questions=[]
  for(const [kind,sites] of payload.pool.entries()){
    const available=shuffled(sites)
    for(const control of ["source","bookFixed"]){
      const positions=shuffled(["left","right"])
      for(const size of [76,184]){
        let valid=false
        while(available.length&&!valid){
          const [c,i]=available.pop()
          if(used.has(c))continue
          const q=draw(skeleton(bank,c),"R")
          if(q.guides[i]?.role!==kind)continue
          const a=q.faces.book, b=q.faces[control]
          const applied=face=>face.marks?.some(m=>m.index===i&&m.decision==="Changed")
          if(!applied(a)||!applied(q.faces.bookFixed)||a.paths[i]===b.paths[i])continue
          used.add(c)
          questions.push({c,i,kind,control,size,where:positions.pop()})
          valid=true
        }
        if(!valid)throw new Error("比較できる筆端が足りません。")
      }
    }
  }
  return shuffled(questions)
}
function bindBlind(){
  let questions=[],answers=[],complete=false,gate=0
  const modal=$("poll")
  function paint(){
    const n=answers.length,q=questions[n]
    const row=draw(skeleton(bank,q.c),"R")
    status("position",String(n+1).padStart(2,"0")+"　／　"+questions.length)
    $("undo").disabled=n===0
    const trials=["left","right"].map(side=>{
      const face=side===q.where?"book":q.control
      const svg=vect("svg",{viewBox:"0 0 200 200",width:q.size,height:q.size,
        role:"img","aria-label":(side==="left"?"左":"右")+"の"+q.c})
      for(const [idx,d] of row.faces.source.paths.entries()){
        const path=idx===q.i?row.faces[face].paths[idx]:d
        if(path)svg.append(vect("path",{d:path,fill:ink}))
      }
      const paper=el("div")
      paper.append(svg)
      return paper
    })
    $("choices").replaceChildren(...trials)
    gate=performance.now()+200
  }
  function resume(){
    if(!questions.length||complete){
      questions=makeQuestions()
      answers=[]
      complete=false
      $("votes").hidden=true
    }
    status("begin","見比べを再開する")
    paint()
    modal.showModal()
    $("which").tabIndex=-1
    $("which").focus({preventScroll:true})
  }
  function answer(choice){
    if(performance.now()<gate||complete)return
    const q=questions[answers.length]
    const width=$("choices").querySelector("svg").getBoundingClientRect().width
    answers.push({...q,choice,result:choice==="unsure"?choice:choice===q.where?"book":q.control,
                  width,ratio:devicePixelRatio})
    if(answers.length<questions.length)paint()
    else {
      complete=true
      modal.close()
      reveal()
    }
  }
  function reveal(){
    const out=$("votes")
    out.hidden=false
    out.replaceChildren(el("h3","今回の見比べ"))
    for(const control of ["source","bookFixed"]){
      const group=answers.filter(r=>r.control===control)
      const count=id=>group.filter(r=>r.result===id).length
      out.append(el("p",group.length+"組のうち、"+labels.book+"を "+count("book")+" 回、"+
        labels[control]+"を "+count(control)+" 回選びました。差がわからないのは "+count("unsure")+" 回でした。"))
    }
    out.append(el("p","一人分の試し読みです。字のボタンで対象の筆端を拡大できます。上の見本では同じ字のほかの筆端も変わります。","quiet"))
    const wrap=el("div",null,"scroll"),table=el("table")
    const tr=el("tr")
    for(const t of ["字","筆端","大きさ","左","右","選んだ方式"])tr.append(el("th",t))
    const head=el("thead"),body=el("tbody")
    head.append(tr)
    for(const a of answers){
      const row=el("tr")
      const cell=el("td")
      cell.append(action(a.c+" ↑",()=>{
        third=a.control==="source"?"wide":a.control
        chosen="book";display="ink";$("boxes").checked=true
        show(a.c,{weight:"R",reset:true});focusStroke(a.i)
        $("lens").scrollIntoView()
      },"text"))
      row.append(cell)
      for(const t of [types[a.kind],Math.round(a.width)+"px",labels[a.where==="left"?"book":a.control],
          labels[a.where==="right"?"book":a.control],labels[a.result]||"差がわからない"]){
        row.append(el("td",t))
      }
      body.append(row)
    }
    table.append(head,body);wrap.append(table)
    const snapshot=JSON.stringify({format:"inklab-blind-1",engine:payload.pin,wasm:payload.integrity,
      weight:"R",answers},null,2)+"\n"
    out.append(action("この16組の結果を保存 ↓",()=>save(snapshot,"application/json;charset=utf-8","kage-judgements.json"),"text"),wrap)
    status("begin","別の字で見比べる")
    out.scrollIntoView({block:"start"})
  }
  $("begin").onclick=resume
  $("l").onclick=()=>answer("left")
  $("r").onclick=()=>answer("right")
  $("unsure").onclick=()=>answer("unsure")
  $("pause").onclick=()=>modal.close()
  $("undo").onclick=()=>{if(answers.length){answers.pop();paint()}}
}

"use strict"
const $ = id => document.getElementById(id)
const attributes = (node, values) => {
  for (const [name, value] of Object.entries(values)) node.setAttribute(name, String(value))
  return node
}
function el(name, value, cls) {
  const item = document.createElement(name)
  if (value != null) item.textContent = value
  if (cls) item.className = cls
  return item
}
const vect = (name,attrs={}) => attributes(document.createElementNS("http://www.w3.org/2000/svg",name),attrs)
function action(label, activate, cls) {
  const b = el("button",label,cls)
  b.type = "button"
  b.onclick = activate
  return b
}
function pressed(item, on) { item.setAttribute("aria-pressed", on ? "true" : "false") }
function sync(id, active) {
  for (const btn of $(id).querySelectorAll("button[data-value]")) pressed(btn, btn.dataset.value === String(active))
}
const payload=JSON.parse($("assets").textContent)
const ink="#13201f", red="#b12f1f", blue="#246578"
const types=["鱗","左払い","右払い","はね"]
const strokeNames={Straight:"直線",QuadCurve:"曲線",CubicCurve:"三次曲線",Bend:"折れ",VHBend:"縦横折れ",LineCurve:"直線と曲線"}
const labels={source:"現行 KAGE",book:"学習案 A",wide:"学習案 B",gothic:"ゴシック",bookFixed:"固定の筆端"}
const weights={R:"標準",L:"細字",M:"太字"}
const codes={source:"01",book:"02",wide:"03",gothic:"03",bookFixed:"03"}
const reserve={
  Contact:"ほかの画との接点が変わるため、元の筆端を残しました。",
  Gap:"近くの画とのすき間が狭くなるため、元の筆端を残しました。",
  Paper:"字全体を描くと、囲まれた白のつながりや面積の判定が変わるため、元に戻しました。",
  NoCut:"安全に輪郭を切り分ける位置が見つかりません。",
  Bounds:"元の字面からはみ出すため、元の筆端を残しました。",
  Fold:"新しい輪郭に折り返しの恐れがあるため、元に戻しました。",
  Unsupported:"この切り口に続く曲線を確定できませんでした。"
}
const brief={Changed:"採用",Contact:"接点",Gap:"すき間",Paper:"内白",NoCut:"切り口",Bounds:"字面",Fold:"折り返し",Unsupported:"対象外"}
const caseText={
  GJ006562:"縦画の終点をわずかに引き上げると、左下で余計に閉じていた白が開きます。原資料と照らし合わせる候補です。",
  GJ008902:"前の校正で、太さの調整だけで警告が消えた例です。定義を変える前に太さを切り替えて確認します。",
  GJ002903:"当初の案を太字で調べ直すと、新しい警告が出ました。採用を見送った案です。",
  GJ006644:"右下の横画の鱗が上の画に近づく例です。標準で「内白」と判定された筆端に注目してください。",
  GJ007635:"細字で横画の鱗とすき間を確認する例です。薄いインクの画素を白として扱うかで判定が変わります。",
  GJ009138:"太字を CFF に書き出すと、座標の丸めで白が閉じた例です。出力時の丸めも考慮します。"
}
const explanation=["横画の上のふくらみと、下辺が直線から曲線に変わる位置を比べます。","細まり方と先端に残る幅に注目してください。","払いのふところのくぼみと、切り口の角度を比べます。","縦画の内側から左へ向かう曲がりと、先端の厚さを比べます。"]
let bank, draw, letter, raw, data, edited=false
let weight="R", third="wide", chosen="book", display="ink", focused=-1
let busy=false
const groups=()=>["source","book",weight==="R"?third:"bookFixed"]
const label=id=>id==="source" && weight!=="R"?"太さ補正のみ":labels[id]
const marks=id=>data.faces[id].marks || []
const decision=(id,i)=>marks(id).find(m=>m.index===i)
const step=m=>!m?"―":m.decision==="Changed"?(m.retries?"再試行で採用":"採用"):"保留・"+brief[m.decision]
const changed=(id,i)=>decision(id,i)?.decision==="Changed"
const visible=()=> document.documentElement.clientWidth<=700

function status(id, text="") {
  $(id).textContent=text
}
function topOf(id){
  const box=$(id).getBoundingClientRect()
  if (box.top<0 || box.top>innerHeight*.63) $(id).scrollIntoView({block:"start"})
}

function zoomCenter(i) {
  const item=data.guides[i]
  const [x,y]=item.focus
  const p=item.points.at(-1)
  return item.role===1||item.role===2?[.26*x+.74*p[0],.26*y+.74*p[1]]:[x,y]
}
function paths(id, color, index=-1, highlight=false, sample=data) {
  const g=vect("g")
  sample.faces[id].paths.forEach((d,i)=>{
    if(!d)return
    let fill=color
    if(index!==-1)fill=index===i?color:"#d3dad0"
    else if(highlight && changed(id,i))fill=red
    g.append(vect("path",{d,fill,"data-stroke":i}))
  })
  return g
}
function image(id, view, description) {
  const svg=vect("svg",{viewBox:view.join(" "),role:"img","aria-label":description})
  if($("grid").checked) {
    let d=""
    for(let i=0;i<=200;i+=20)d+="M"+i+" 0V200M0 "+i+"H200"
    svg.append(vect("path",{d,fill:"none",stroke:"#c3d2ca","stroke-width":".42"}))
    svg.append(vect("path",{d:"M0 100H200M100 0V200",stroke:"#8fa99b","stroke-width":".55"}))
  }
  return svg
}
function proof(id){
  const svg=image(id,[-8,-8,216,216],letter+"・"+label(id))
  if(display==="delta"&&id!=="source"){
    svg.append(paths("source",blue))
    const overlay=paths(id,red)
    overlay.setAttribute("style","mix-blend-mode:multiply")
    svg.append(overlay)
  }else{
    svg.append(paths(id,display==="wire"?"#b2bfb6":ink,-1,display==="drawn"))
  }
  if(display==="wire"){
    for(const [j,g]of data.guides.entries()){
      const path=g.points.map(v=>v.join(","))
      const cmd=g.kind==="CubicCurve"?"C":g.kind==="QuadCurve"?"Q":g.kind==="LineCurve"?"L":"L"
      let d="M"+path[0]
      if(path.length===3&&cmd==="Q"||path.length===4&&cmd==="C")d+=cmd+path.slice(1).join(" ")
      else if(g.kind==="LineCurve"&&path.length===4)d+="L"+path[1]+"Q"+path.slice(2).join(" ")
      else d+="L"+path.slice(1).join(" ")
      svg.append(vect("path",{d,stroke:changed(id,j)?red:"#1f6155","stroke-width":"1.12",fill:"none"}))
      svg.append(vect("circle",{cx:g.points.at(-1)[0],cy:g.points.at(-1)[1],r:1.6,fill:ink}))
    }
  }
  if($("boxes").checked && focused>=0){
    const [x,y]=zoomCenter(focused),w=200/Number($("zoom").value)
    svg.append(vect("rect",{x:x-w/2,y:y-w/2,width:w,height:w,fill:"none",stroke:red,"stroke-width":1,"stroke-dasharray":"4 2"}))
  }
  return svg
}
function gallery(){
  const cards=[]
  for(const id of groups()){
    const btn=action("",()=>{chosen=id;paintSelection();lens()},"leaf")
    btn.dataset.id=id
    const m=marks(id)
    const n=m.filter(x=>x.decision==="Changed").length
    const head=el("span",label(id),"heading")
    head.append(el("small",codes[id]))
    const info=id==="source"?(weight==="R"?"元の筆端":"元の筆端を維持"):id==="gothic"?"字形の確認用":
          m.length?"変更 "+n+"　保留 "+(m.length-n):"対象の筆端なし"
    const picture=proof(id)
    picture.addEventListener("click",e=>{
      const stroke=e.target.closest("[data-stroke]")
      if(stroke&&data.guides[+stroke.dataset.stroke]?.role!=null)focused=+stroke.dataset.stroke
    })
    btn.append(head,picture,el("span",info,"sub"))
    cards.push(btn)
  }
  $("gallery").replaceChildren(...cards)
  status("models","筆端の手本　A　Noto Serif JP"+(groups()[2]==="wide"?"　　 B　BIZ UD 明朝":groups()[2]==="bookFixed"?"　／　固定形も同じ手本":""))
  paintSelection()
  const key=$("legend")
  key.replaceChildren()
  if(display==="delta")key.append(el("span","青は元の墨、","blue"),el("span","朱は新しい墨。","red"),"両方にある墨は黒く見えます。")
  if(display==="drawn")key.append(el("span","朱は筆端が変わった画。","red"),"変えていない部分も含めて画全体に色を付けています。")
  if(display==="wire")key.textContent="定義にある制御点を結び、画の終点を点で示します。折れの丸みや飾りは含みません。"
}
function paintSelection(){
  if(!groups().includes(chosen)) chosen="book"
  for(const node of $("gallery").children)pressed(node,node.dataset.id===chosen)
  status("caption",labels[chosen]===labels.source?"元の筆端を選択中。見本を選ぶと拡大比較と保存する輪郭が切り替わります。":
         label(chosen)+"を選択中。見本を選ぶと拡大比較と保存する輪郭が切り替わります。")
  status("download",label(chosen)+"を SVG で保存 ↓")
}

function normalise(s){
  let q=s.trim().normalize("NFC")
  if(/^gj[- ]?[0-9]{1,6}$/i.test(q))q="GJ"+q.replace(/\D/g,"").padStart(6,"0")
  if(/^U\+[a-f0-9]{4,6}$/i.test(q)&&parseInt(q.slice(2),16)<=0x10ffff) q=String.fromCodePoint(parseInt(q.slice(2),16))
  return q
}

function displayGroup(id){
  if(!data)return
  status("status","")
  status("letter",letter+(edited?"・変更案":""))
  status("info",weights[weight]+"　"+data.guides.length+"画"+(data.sources>1?"　部品"+(data.sources-1)+"件":""))
  sync("weights",weight);sync("picks",letter);sync("cases",letter);sync("routes",letter);sync("display",display)
  for(const opt of $("third").options)opt.disabled=weight!=="R"&&opt.value!=="bookFixed"
  $("third").value=groups()[2]
  $("third").disabled=weight!=="R"
  $("query").value=letter==="入力原稿"?"":letter
  gallery();lens();edits()
  if(id)topOf(id)
}

function replaceEntry(code,change) {
  const lines=code.split("\n"),head=lines[0].split("|")
  const pieces=head[2].trim().split("$")
  if(pieces[change.entry]!==change.from)throw new Error("校正の対象が一致しません。")
  pieces[change.entry]=change.to
  lines[0]=head[0]+"| | "+pieces.join("$")
  return lines.join("\n")
}
function show(key, settings={}){
  if(busy||!draw)return
  const custom=settings.raw!=null
  let code=custom?settings.raw:skeleton(bank,key)
  const change=settings.edit?payload.edits[key]:null
  if(code==null){
    status("status","この原稿は収録していません。一字、U+番号、GJ番号を入力するか、下の「自分の KAGE 定義で試す」をお使いください。")
    return false
  }
  const next=settings.weight??weight
  try{
    if(change)code=replaceEntry(code,change)
    busy=true
    const candidate=draw(code,next)
    const old=letter
    letter=key;raw=code;data=candidate;weight=next;edited=Boolean(change)
    if(key!==old||custom||settings.reset){
      const test=marks("book")
      const paper=test.find(m=>m.decision==="Paper")
      const main=test.find(m=>m.decision==="Changed"&&m.kind===3)||
         test.find(m=>m.decision==="Changed"&&m.kind===2)||test.find(m=>m.decision==="Changed")||test[0]
      focused=(paper&&caseText[key]?paper:main)?.index??-1
    }
    displayGroup(settings.goto)
    if(!custom){
      const url=(payload.edits[letter]?"#case-":"#glyph-")+encodeURIComponent(letter)
      if(location.hash!==url)try{history.replaceState(null,"",url)}catch{}
    }else try{history.replaceState(null,"","#proof")}catch{}
    return true
  }catch(err){
    status(custom?"draftStatus":"status",err.message)
    sync("weights",weight)
    return false
  }finally{busy=false}
}

function splitView() {
  if(focused<0)return
  const id=chosen==="source"?"book":chosen
  const [x,y]=zoomCenter(focused)
  const h=200/Number($("zoom").value)
  const w=h*(visible()?1.55:3)
  const left=x-w/2, up=y-h/2, u=w*Number($("reveal").value)/100
  const svg=image(id,[left,up,w,h],"左が"+label("source")+"、右が"+label(id))
  const defs=vect("defs")
  for(const [key,i,x0,width]of [["left","source",left,u],["right",id,left+u,w-u]]){
    const clip=vect("clipPath",{id:"show-"+key})
    clip.append(vect("rect",{x:x0,y:up,width,height:h}))
    defs.append(clip)
    const group=paths(i,ink)
    group.setAttribute("clip-path","url(#show-"+key+")")
    svg.append(group)
  }
  svg.prepend(defs)
  svg.append(vect("path",{d:"M"+(left+u)+" "+up+"v"+h,stroke:red,"stroke-width":h*.006}))
  $("split").replaceChildren(svg)
  status("names",label("source")+" ／ "+label(id))
}
function detail() {
  if(focused<0)return
  const [x,y]=zoomCenter(focused)
  const h=200/Number($("zoom").value)
  const w=h*(visible()?1.1:1.75)
  const pos=[x-w/2,y-h/2,w,h]
  const items=[]
  for(const id of groups()){
    const card=el("figure",null,"leaf")
    const head=el("figcaption",label(id),"mini")
    const value=decision(id,focused)
    const msg=!value?"原稿":value.decision==="Changed"?"変更":brief[value.decision]+"で保留"
    head.append(el("small",msg))
    const svg=image(id,pos,focused+1+"画目の拡大")
    svg.append(paths(id,ink,focused))
    card.append(head,svg)
    items.push(card)
  }
  $("details").replaceChildren(...items)
  status("mag",$("zoom").value+"倍")
  splitView()
}
function list() {
  const id=groups()[2]
  status("lastCol",label(id))
  const rows=data.guides.map((g,i)=>{
    const row=el("tr")
    const first=el("td")
    if(g.role==null)first.textContent=String(i+1)
    else{
      const b=action(String(i+1)+" ↑",()=>{focusStroke(i);topOf("lens")},"text"+(i===focused?" current":""))
      b.setAttribute("aria-label",String(i+1)+"画目を拡大する")
      first.append(b)
    }
    row.append(first)
    for(const t of [g.entry+1,strokeNames[g.kind]||g.kind,g.head+" / "+g.tail,types[g.role]||"―",
      step(decision("book",i)),step(decision(id,i))])row.append(el("td",String(t)))
    return row
  })
  $("trace").replaceChildren(...rows)
}
function focusStroke(i){
  focused=i
  sync("parts",i)
  if($("boxes").checked)gallery()
  const g=data.guides[i]
  status("focus",(i+1)+"画目の"+types[g.role])
  const id=chosen==="source"?"book":chosen
  const value=decision(id,i)
  const note=value&&reserve[value.decision]
  status("reason",note?label(id)+"を保留。"+note:
    value?.retries?label(id)+"は、周囲に収まるよう範囲を狭めて描き直しました。"+explanation[g.role]:
    id==="gothic"?"ゴシックの骨格と比べます。ゴシックは既存の描画です。":explanation[g.role])
  detail()
  list()
}
function lens(){
  $("lens").hidden=false
  const tips=marks("book")
  for(const id of ["parts","details","comparison","focus","mag","zoom"])$(id).hidden=!tips.length
  $("zoom").parentElement.hidden=!tips.length
  if(!tips.length){
    focused=-1
    status("reason","対象になる筆端が見つかりません。この字は元の描画を使っています。")
    list()
    return
  }
  const oldFocus=document.activeElement?.closest("#parts button")?.dataset.value
  $("parts").replaceChildren(...tips.map(m=>{
    const i=m.index
    const b=action((i+1)+" "+types[m.kind],()=>focusStroke(i),m.decision==="Changed"?"":"kept")
    b.dataset.value=i
    b.title="学習案 A　"+step(m)
    return b
  }))
  if(!decision("book",focused))focused=tips[0].index
  focusStroke(focused)
  if(oldFocus)$("parts").querySelector('[data-value="'+oldFocus+'"]')?.focus({preventScroll:true})
}

function caseView(entry,panel){
  const code=skeleton(bank,letter)
  const original=edited?draw(code,weight):data
  const proposal=edited?data:draw(replaceEntry(code,entry),weight)
  const i=entry.point*2+3
  const [x,y]=entry.from.split(":").slice(i,i+2).map(Number)
  const radius=Math.max(22,Math.abs(entry.shift[0])*3,Math.abs(entry.shift[1])*3)
  const plot=el("div",null,"changes")
  const controls=el("div",null,"row")
  const options=el("div",null,"switch")
  options.setAttribute("role","group")
  options.setAttribute("aria-label","定義を比べるときの描画")
  const weightBox=el("div",null,"switch")
  weightBox.setAttribute("role","group")
  weightBox.setAttribute("aria-label","定義を比べるときの太さ")
  for(const value of ["L","R","M"]){
    const b=action(weights[value],()=>{
      chosenSource(value)
      topOf("case")
    })
    pressed(b,value===weight)
    weightBox.append(b)
  }
  controls.append(options,weightBox)
  const frame=(name,sample,id,box,outline)=>{
    const tile=el("figure",null,"leaf")
    const svg=image(id,box,name)
    svg.append(paths(id,ink,-1,false,sample))
    if(outline)svg.append(vect("rect",{...outline,fill:"none",stroke:red,"stroke-width":"2.5"}))
    tile.append(el("figcaption",name,"mini"),svg)
    return tile
  }
  const detailBox=[x-radius,y-radius,2*radius,2*radius]
  const paint=id=>{
    const overview=frame("元の字と校正箇所",original,id,[-6,-6,212,212],{x:x-radius,y:y-radius,width:2*radius,height:2*radius})
    const a=frame("元の原稿",original,id,detailBox)
    const b=frame("変更案",proposal,id,detailBox)
    plot.replaceChildren(overview,a,b)
    for(const el of options.children)pressed(el,el.dataset.id===id)
  }
  for(const id of groups()){
    const b=action(label(id),()=>paint(id))
    b.dataset.id=id
    options.append(b)
  }
  paint(chosen)
  panel.append(controls,plot,el("p","朱枠は動かした点の周囲です。拡大図は座標を丸める前の輪郭です。", "quiet"))
}
const outcomes={
  reproducible:"対象の警告が毎回解消",
  already:"元の原稿で対象の警告が消失",
  regression:"新しい警告あり",
  variable:"条件により結果が変化"
}
function suggestWeight(key){
  const entry=payload.edits[key]
  return {light:"L",regular:"R",medium:"M"}[entry?.profile]||{GJ007635:"L",GJ009138:"M"}[key]||"R"
}
function showCase(key){
  const def=Boolean(payload.edits[key])
  $("boxes").checked=!def
  if(show(key,{weight:suggestWeight(key),reset:true})){
    $("candidates").open=false
    if(def)$("copy").scrollIntoView()
    else $("proof").scrollIntoView()
  }
}
function routeList(){
  const panel=$("routes")
  for(const [name,caption] of Object.entries(outcomes)){
    const keys=Object.keys(payload.edits).filter(k=>payload.edits[k].action===name)
    if(!keys.length)continue
    const list=el("div",null,"picks")
    for(const key of keys){
      const btn=action(key,()=>showCase(key))
      btn.dataset.value=key
      list.append(btn)
    }
    panel.append(el("h3",caption+"　"+keys.length+"字"),list)
  }
}
function edits(){
  const note=caseText[letter]
  const entry=payload.edits[letter]
  const panel=$("case")
  panel.hidden=!note&&!entry
  panel.replaceChildren()
  if(panel.hidden)return
  panel.append(el("h3",letter+"　"+(entry?"定義の候補":"描画の確認")))
  if(note)panel.append(el("p",note))
  if(entry){
    caseView(entry,panel)
    const outcome={
      reproducible:entry.strict?"元の審査条件も通過。要目視確認":"複数の描画条件で改善。既存の採用条件は未通過",
      already:"元の定義で対象の警告が消失",
      regression:"新しい警告あり",
      variable:"描画条件により結果が変化"
    }
    panel.append(el("p","学習案での再検査　"+outcome[entry.action]+"。未承認の変更案です。"),
      el("p","原稿の"+(entry.entry+1)+"番目の項目"),
      el("code","元　"+entry.from),el("code","案　"+entry.to))
    const tools=el("div",null,"tools")
    for(const on of [false,true]){
      const b=action(on?"変更案で試し刷り ↑":"元の原稿で試し刷り ↑",()=>show(letter,{edit:on,goto:"proof"}))
      pressed(b,on===edited);tools.append(b)
    }
    panel.append(tools)
  }
}
function offer(blob,name){
  const a=el("a")
  a.download=name;a.href=URL.createObjectURL(blob);document.body.append(a);a.click()
  const url=a.href;a.remove();setTimeout(()=>URL.revokeObjectURL(url),10000)
}
function save(bytes,type,name){offer(new Blob([bytes],{type}),name)}
function basename(){return "kage-"+(letter==="入力原稿"?"custom":letter)+(edited?"-trial":"")+"-"+weight+"-"+chosen}
function exportInk(){
  const svg=vect("svg",{viewBox:"0 0 200 200",width:1000,height:1000})
  const title=vect("title")
  title.textContent=label(chosen)+"　"+weights[weight]+"　"+letter
  svg.append(title,paths(chosen,"#000"))
  save(new XMLSerializer().serializeToString(svg),"image/svg+xml;charset=utf-8",basename()+".svg")
}
function exportTrace(){
  const results={format:"inklab-finish-1",engine:payload.pin,wasm:payload.integrity,weight,letter,face:chosen,
    trial:edited,raw,guides:data.guides,decisions:Object.fromEntries(groups().map(id=>[id,marks(id)]))}
  save(JSON.stringify(results,null,2)+"\n","application/json;charset=utf-8",basename()+".json")
}

function chosenSource(next){
  return show(letter,{weight:next,raw:letter==="入力原稿"?raw:null,edit:edited})
}
function bind(){
  const lookup=()=>{
    const name=normalise($("query").value)
    if(show(name,{reset:true})) $("query").blur()
  }
  $("find").onclick=lookup
  $("query").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.isComposing)lookup()})
  for(const c of "永三人木水丁力字春漢機鬱"){
    if(!Object.hasOwn(bank.kanji,c))continue
    const btn=action(c,()=>show(c,{reset:true}))
    btn.dataset.value=c;$("picks").append(btn)
  }
  routeList()
  for(const key of Object.keys(caseText)){
    const btn=action(key,()=>showCase(key))
    btn.dataset.value=key;$("cases").append(btn)
  }
  $("third").onchange=()=>{third=$("third").value;chosen=third;displayGroup()}
  for(const b of $("weights").children)b.onclick=()=>chosenSource(b.dataset.value)
  for(const b of $("display").children)b.onclick=()=>{
    display=b.dataset.value;sync("display",display);gallery()
  }
  $("boxes").onchange=gallery
  $("grid").onchange=()=>{gallery();detail();edits()}
  $("zoom").oninput=()=>{detail();if($("boxes").checked)gallery()}
  $("reveal").oninput=splitView
  $("download").onclick=exportInk
  $("record").onclick=exportTrace
  $("license").onclick=()=>save(payload.notices,"text/plain;charset=utf-8","kage-finish-notices.txt")
  const fill=text=>{$("draft").value=text;status("draftStatus","");$("draft").focus({preventScroll:true})}
  $("use").onclick=()=>fill(raw)
  $("example").onclick=()=>fill("1:0:0:24:32:176:32\n1:0:4:100:32:100:173")
  $("custom").onclick=()=>{
    status("draftStatus","")
    show("入力原稿",{raw:$("draft").value,goto:"proof"})
  }
  $("textSave").onclick=()=>{
    if(!$("draft").value.trim())return status("draftStatus","保存する原稿を入力してください。")
    save($("draft").value,"text/plain;charset=utf-8","kage-source.txt")
  }
  $("textFile").onchange=async()=>{
    const file=$("textFile").files[0]
    $("textFile").value=""
    if(!file)return
    if(file.size>=131072)return status("draftStatus","128 KB 未満のファイルを指定してください。")
    try{fill(new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer()))}
    catch{status("draftStatus","UTF-8 のテキストを開けませんでした。")}
  }
  window.addEventListener("resize",()=>{if(data)detail()})
  window.addEventListener("hashchange",()=>{
    const key=target()
    if(key)showCase(key)
  })
}
function target(){
  let t=location.hash.slice(1)
  try{t=decodeURIComponent(t)}catch{return null}
  if(t.startsWith("glyph-"))t=t.slice(6)
  else if(t.startsWith("case-"))t=t.slice(5)
  t=normalise(t)
  return Object.hasOwn(bank.catalog,t)||Object.hasOwn(bank.kanji,t)?t:null
}
function report(){
  const info=payload.stats
  status("credits","骨格　GlyphWiki Project © 2009・moji 試作外字 "+bank.version+"。筆端の手本　Noto Serif JP、BIZ UD 明朝。画の分類に KanjiVG を使用。基準版 "+payload.pin.slice(0,8)+"。")
  if(!info)return
  const out=$("results")
  out.append(el("h3","手本の輪郭とのずれ"),el("p",info.intro))
  const frame=el("div",null,"scroll")
  const table=el("table"),head=el("thead"),body=el("tbody")
  const row=el("tr")
  for(const s of ["筆端","対応数","現行","固定","学習案 A","改善","同じ","悪化"])row.append(el("th",s))
  head.append(row);table.append(head,body)
  for(const r of info.rows){
    const line=el("tr")
    for(const cell of r)line.append(el("td",cell))
    body.append(line)
  }
  frame.append(table);out.append(frame,el("p",info.note,"quiet"))
}
async function unpack(key){
  const compressed=Uint8Array.from(atob(payload[key]),c=>c.charCodeAt(0))
  const stream=new Blob([compressed]).stream().pipeThrough(new DecompressionStream("gzip"))
  return new Uint8Array(await new Response(stream).arrayBuffer())
}
async function start(){
  const [binary,source,licence]=await Promise.all(["module","source","licence"].map(unpack))
  draw=makePen(await WebAssembly.compile(binary))
  bank=JSON.parse(new TextDecoder().decode(source))
  payload.notices=new TextDecoder().decode(licence)
  bind();report();bindBlind()
  $("studio").hidden=false
  const first=target()||"永"
  const anchor=location.hash.slice(1)
  if(!show(first,{weight:suggestWeight(first)}))throw new Error($("status").textContent)
  $("loading").hidden=true
  if(anchor.startsWith("case-")&&payload.edits[first])$("copy").scrollIntoView()
  if(["copy","lens","test","judge"].includes(anchor)) {
    history.replaceState(null,"","#"+anchor);$(anchor).scrollIntoView()
  }
}
start().catch(err=>{
  $("loading").hidden=false
  status("loading","描画を開始できません。WebAssembly と gzip 展開に対応したブラウザで開いてください。 "+err.message)
})
