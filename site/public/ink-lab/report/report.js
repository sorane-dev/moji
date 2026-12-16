const options=document.querySelectorAll("[data-example]"),views=document.querySelectorAll("#compare>div");
function choose(i){options.forEach((b,j)=>{b.setAttribute("aria-pressed",String(i===j));views[j].hidden=i!==j})}
options.forEach((b,i)=>b.onclick=()=>choose(i));
