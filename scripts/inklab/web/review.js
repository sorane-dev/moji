// A choice affects a new print, never a font the user already downloaded.
function proofView(bundle,environment) {
  const {info,svg}=bundle,unit=info.review;
  const {current,setPicks,regenerate,notice}=environment;
  const data=unit.review;
  const tab=$('#review-part'),tiles=$('#review-choices'),view=$('#review-image');
  const merits=['#b3452f','#cc7750','#d5a367'];
  const options={raw:'元の位置',axes:'画間',pressure:'画間と輪郭',narrow:'隙間を確保',restraint:'輪郭の補正を弱く'};
  const sort=Array.from(data.keys()).sort((i,j)=>risk(j)-risk(i));
  function risk(i){return data[i].cases[data[i].selected-1].risk}
  const ink=body=>'data:image/svg+xml;charset=utf-8,'+encodeURIComponent(body);
  optionList(tab,sort.map(i=>[i,info.ids[i]+'　'+percentage(risk(i))]));
  let j=sort[0],choices=data.map(u=>u.selected);
  function focus(){
    const row=data[j],pick=choices[j],entry=row.cases[pick-1];
    const outlines=svg[entry.svg];
    const marks=$('#review-marks').checked?entry.marks.map(([x,y],i)=>`<circle cx="${x*1000/128}" cy="${y*1000/128}" r="91" fill="none" stroke="${merits[i]}" stroke-width="8"/>`).join(''):'';
    view.src=ink(outlines.replace('</svg>',marks+'</svg>'));
    view.alt=info.ids[j]+' の候補 '+pick;
    $('#review-hint').textContent='案 '+pick+'　'+options[entry.method]+'　用例 '+entry.example+'　要確認度 '+percentage(entry.risk);
    $('#review-counts').textContent='島・穴　予想 '+row.expected.map(x=>Math.max(0,x).toFixed(1)).join('・')+'　印字 '+entry.count.join('・')+'　自動選択は案 '+row.recommended;
    $('#review-take').onclick=()=>saveFile(entry.svg,outlines,'image/svg+xml');
    tiles.replaceChildren(...row.cases.map(t=>{
      const b=document.createElement('button'),image=new Image();
      image.src=ink(svg[t.svg]);image.alt=info.ids[j]+' 案 '+t.no;
      b.title=options[t.method]+'　'+t.example;b.type='button';
      b.append(image,t.no+'　'+percentage(t.risk));
      b.setAttribute('aria-pressed',String(t.no===pick));
      b.onclick=()=>{choices[j]=t.no;focus()};
      return b
    }));
    const changes=choices.map((x,i)=>x!==data[i].selected?info.ids[i]+'→'+x:'').filter(Boolean);
    $('#review-changed').textContent=changes.length?'未反映　'+changes.join('　'):'書き出したフォントと同じ選択です';
    $('#review-update').disabled=!changes.length;
  }
  $('#review-marks').onchange=focus;
  $('#review-reset').onclick=()=>{choices[j]=data[j].selected;focus()};
  $('#review-update').onclick=()=>{
    if(!current(info))return notice('入力か書体が変わっています。もう一度、試し刷りを作ってください。',true);
    setPicks(choices.join(' '));
    regenerate();
  };
  tab.onchange=()=>{j=Number(tab.value);focus()};
  tab.value=j;
  focus();
}
