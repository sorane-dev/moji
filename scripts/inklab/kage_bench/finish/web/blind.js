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
