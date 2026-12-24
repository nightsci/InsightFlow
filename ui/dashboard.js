"use strict";
const $=id=>document.getElementById(id),esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const screen=document.body.dataset.screen,titles={overview:"数据概览",insights:"需求洞察",reports:"分析报告"};
const fields={product:"产品",start:"开始日期",end:"结束日期",language:"语言",source:"分类状态"};
const labels={kind:"反馈类型",module:"业务模块",mood:"用户情绪",severity:"问题影响程度"};
const pct=(a,b)=>b?(100*a/b).toFixed(1)+"%":"—",empty=(s="当前范围内证据不足")=>`<div class="empty">${esc(s)}</div>`;
const table=(head,rows)=>`<div class="scrollx"><table><thead><tr>${head.map(t=>`<th>${t}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(x=>`<td>${x}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const block=(t,s,b)=>`<section class="block"><div class="heading"><h2>${t}</h2><small>${s}</small></div>${b}</section>`;
let x,seq=0,queries=[];
function attr(key,value,title,product){
 const index=queries.push({query:{key,value,product},title})-1;
 return `data-drill="${index}"`;
}
function link(key,value,title,product){
 return `<button class="textbtn" ${attr(key,value,title,product)}>${esc(title)}</button>`;
}
async function api(op,params={}){
 const response=await fetch("/analytics",{method:"POST",headers:{"X-Local-Token":document.querySelector("meta[name=local-token]").content,"Content-Type":"application/json"},body:JSON.stringify({op,filters:x?.filters,...params})});
 const body=await response.json();if(!response.ok)throw Error(body.error||"加载失败");return body;
}
function downloads(blob,name){
 const a=document.createElement("a");a.download=name;a.href=URL.createObjectURL(blob);a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}
async function drill(index){
 const {query,title}=queries[index];
 let out=await api("drill",{query});
 if(out.consent){
  if(!confirm(`将显示 ${out.count} 条此前未查看的开发组推断并登记接触，之后无法对这些工单补做独立声明。继续查看？`))return;
  out=await api("drill",{query,accept:out.consent});
  if(!out.records)throw Error("名单已变化，请刷新重试。");
 }
 $("label").textContent=title+" · "+out.records.length+" 条反馈";
 $("records").innerHTML=out.records.map(r=>`<article>
 <div class="lineup"><a href="${esc(r.url)}" target="_blank" rel="noreferrer">${esc(r.product)} #${r.number} ↗</a><small>${r.day} · ${esc(r.language)} · ${esc(r.source)}</small></div>
 <h3>${esc(r.title)}</h3><p class="quiet">${Object.values(r.category).map(esc).join(" · ")}</p>
 <blockquote>${esc(r.quote||"暂无可追溯的引文，请核对原文。")}</blockquote>
 <details data-raw="${r.id}"><summary>查阅脱敏原文</summary><pre>读取中…</pre></details></article>`).join("")||empty();
 $("records").querySelectorAll("details").forEach(el=>el.ontoggle=async()=>{
  if(!el.open||el.dataset.loaded)return;
  const response=await api("raw",{id:+el.dataset.raw});
  el.querySelector("pre").textContent=response.raw;el.dataset.loaded="1";
 });
 $("drill").showModal();$("drill").scrollTop=0;
}
function stats(){
 const n=x.n;
 return `<div class="kpis">${[
  ["公开反馈总量",x.public,"数据集全量 · 不随筛选"],
  ["参与分析",n,`可用 ${x.eligible} 条 · 已排除隔离项`],
  ["需求池数量",x.rev?x.needCount:"—",x.rev?`V${x.rev} · 筛选命中`:"需先建池"],
  ["已分类反馈",x.classified,`未分类 ${n-x.classified} 条`],
  ["证据可追溯率",x.rev?pct(x.trace,n):"—",`需求引文 ${x.trace} / ${n} 条`],
  ["评分数据完整度",pct(x.fields,x.possible),`已知维度 ${x.fields} / ${x.possible}`]
 ].map(([t,v,s])=>`<div><small>${t}</small><b>${v}</b><span>${s}</span></div>`).join("")}</div>`;
}
function donut(){
 const rows=x.charts.product,colors=["#167971","#4c779b","#97bcb2","#aa9166"];
 let offset=0;
 const arcs=rows.map((r,i)=>{
  const p=100*r.n/x.n,arc=`<circle cx="90" cy="90" r="72" pathLength="100" stroke="${colors[i%4]}" stroke-dasharray="${Math.max(.001,p-.55)} ${100-Math.max(.001,p-.55)}" stroke-dashoffset="${-offset}" transform="rotate(-90 90 90)" tabindex="0" role="button" aria-label="${esc(r.label)} ${r.n}" ${attr("product",r.label,r.label)}><title>${esc(r.label)} ${r.n}</title></circle>`;
  offset+=p;return arc;
 }).join("");
 return block("产品样本分布","点击扇区查看工单",rows.length?`<div class="donut"><svg viewBox="0 0 180 180"><g fill="none" stroke-width="17">${arcs}</g>
 <text x="90" y="91" text-anchor="middle" font-size="28" fill="#153642" font-weight="600">${x.n}</text><text x="90" y="113" text-anchor="middle" font-size="13" fill="#617789">样本数</text></svg>
 <div class="legend">${rows.map((r,i)=>`<button class="chartbtn" ${attr("product",r.label,r.label)}><i style="background:${colors[i%4]}"></i>${esc(r.label)}<b>${r.n}</b><span>${pct(r.n,x.n)}</span></button>`).join("")}</div></div>`:empty());
}
function month(){
 const rows=x.charts.month,max=Math.max(...rows.map(r=>r.n));
 return block("月度样本分布",rows.length?`${rows[0].label} 至 ${rows.at(-1).label} · 按发帖日`:"按发帖日",rows.length?`<div class="months">${rows.map(r=>`<button class="chartbtn" title="${r.label} · ${r.n} 条" ${attr("month",r.label,r.label)}><span class="plot"><b>${r.n}</b><i style="height:${75*r.n/max}%"></i></span>${r.label.slice(5)}月</button>`).join("")}</div>`:empty());
}
function bars(k,b=x.charts[k],product){
 const rows=b.filter(r=>r.label!=="未分类"),max=Math.max(...rows.map(r=>r.n)),gap=b.find(r=>r.label==="未分类");
 return (rows.length?rows.map(r=>`<button class="chartbtn hbar" ${attr(k,r.label,r.label,product)} title="${esc(Object.entries(r.sources).map(([s,n])=>s+' '+n).join(' · '))}"><span>${esc(r.label)}</span><span class="bartrack"><i style="width:${100*r.n/max}%"></i></span><b>${r.n}</b></button>`).join(""):empty("暂无已分类反馈"))+
 (gap?`<div class="gaprow">${link(k,"未分类",`未分类 ${gap.n} 条`,product)}<small>未计入上方条形</small></div>`:"");
}
function matrix(){
 const bands=["1","2","3–4","5+"];
 return block("需求优先级矩阵","影响 × 样本内去重频次",`<div class="matrix"><span></span>${bands.map(k=>`<span>${k}</span>`).join("")}
 ${x.levels.map(level=>`<span>${level}</span>`+bands.map(k=>{
  const n=x.matrix.find(c=>c.level===level&&c.band===k)?.n;
  return `<button class="${level==="未知"?"unknown":""}" ${n?attr("matrix",[level,k],level+" · 频次 "+k):"disabled"}>${n||"–"}</button>`;
 }).join("")).join("")}</div><p class="quiet">影响取需求记录，未知单列。点击格内数量查阅工单。</p>`);
}
function priorities(){
 return block("重点需求","按相同有效维度分组 · 信息齐全优先",x.priorities.length?table(["名称 / 判断来源","影响","维度","组内序号"],x.priorities.map(d=>[
 link("demand",d.id,d.name)+`<small>${esc(d.product)} · ${esc(d.source)}</small>`,d.impact,`${d.available.length}/5`,`${d.complete?"齐全":"暂估"} ${d.within??"—"}`])):empty());
}
function overview(){
 return stats()+`<div class="charts">${month()}${donut()}</div>
 <div class="groupnote"><div class="lineup"><h2>反馈分类</h2><div class="actions">${x.charts.source.map(r=>link("source",r.label,r.label+" "+r.n)).join("")}</div></div>
 <p class="quiet">以人工有效提交优先。模型预测与辅助稿均非独立人工参考。条形按组内最大值缩放。</p></div>
 <div class="classify">${Object.entries(labels).map(([k,t])=>block(t,`已分类 ${x.classified} 条`,bars(k))).join("")}</div>
 <div class="grid2">${matrix()}${priorities()}</div>`;
}
function insights(){
 function issues(list){
  return list.map(d=>`<div class="case">${link("demand",d.id,d.name)}<small>${esc(d.product)} · ${d.freq} 条去重 · ${d.count} 张工单 · ${d.impact}${d.impact==="未知"?"":"（"+esc(d.impact_source)+"）"}</small></div>`).join("")||empty();
 }
 function matches(list){
  return list.map(r=>`<div class="case">${link("pair",r.ids,`${r.products.join(" / ")}　余弦 ${r.score.toFixed(3)}`)}
  ${r.titles.map(t=>`<p>${esc(t)}</p>`).join("")}</div>`).join("")||empty("没有达到阈值的候选，证据不足。");
 }
 const quality=[["review","待复核及分类失败",x.review],["missing","缺少需求引文",x.n-x.trace],["impact","需求影响未知",x.unknown],["effort","研发投入未知",x.unestimated]];
 return `<div class="grid2">${block("高频问题","去重后至少 2 条 · 最多 10 项",issues(x.frequent))}${block("高影响问题","需求记录为 S0、S1 · 最多 10 项",issues(x.high))}</div>
 <h2>相似反馈</h2><p class="quiet">对当前 ${x.n} 条反馈按标题与正文计算 TF-IDF 余弦相似度，阈值 ${x.threshold.toFixed(2)}，各取前 10 对。词面相似不能证明根因相同，候选不会自动合并。</p>
 <div class="grid2">${block("同产品相似工单","点击核对原文",matches(x.similar))}${block("跨产品共性候选","需分产品复现",matches(x.cross))}</div>
 ${block("数据质量与待复核事项","按工单或需求分别统计",`<div class="actions">${quality.map(([k,t,n])=>n?link("quality",k,t+" "+n+(k==="review"||k==="missing"?" 条":" 项")):`<span>${t} 0</span>`).join("")}</div><p class="quiet">当前有 ${x.n-x.classified} 条未分类，${x.full} 项需求评分维度齐全。影响或投入缺失时，优先核实再讨论排期。</p>`)}
 <h2 class="groupnote">单产品问题结构</h2>${x.structure.map(d=>`<div class="grid2">${block(esc(d.product)+" · 反馈类型",`${d.classified} / ${d.n} 已分类`,bars("kind",d.kind,d.product))}${block(esc(d.product)+" · 模块",`样本 ${d.n} 条`,bars("module",d.module,d.product))}</div>`).join("")||empty()}`;
}
function reports(){
 $("actions").innerHTML='<button id="markdown">导出 Markdown</button><button id="html">导出 HTML</button><button id="print" class="primary">打印 / PDF</button>';
 if(x.assisted){
  const btn=document.createElement("button");
  btn.textContent=x.useNotes?"仅看本地模板":"加入已生成的模型建议";
  btn.onclick=async()=>{
   const prior=x;
   const next=await api("reports",{assist:!prior.useNotes});
   if(x!==prior)return;
   x={...next,useNotes:!prior.useNotes};
   $("content").innerHTML=reports();
  };
  $("actions").prepend(btn);
 }
 const f=x.filters,base=`InsightFlow_${f.product||"全部产品"}_${f.start||"起始"}_${f.end||"最近"}_V${x.rev||0}`;
 $("markdown").onclick=()=>downloads(new Blob([x.report.md],{type:"text/markdown;charset=utf-8"}),base+".md");
 $("html").onclick=()=>downloads(new Blob([x.report.html],{type:"text/html;charset=utf-8"}),base+".html");
 $("print").onclick=()=>window.print();
 return `<p class="quiet">${x.assisted?"可选用同范围的缓存模型建议。":"当前范围无通过校验的模型建议，使用本地统计模板。"}</p><article class="paper">${x.report.body}</article>`;
}
async function refresh(){
 const request=++seq;
 const filters=Object.fromEntries(Object.keys(fields).map(k=>[k,$(k).value]));
 $("message").textContent="";$("actions").innerHTML="";$("content").textContent="正在汇总…";
 try{
  const out=await api(screen,{filters});
  if(request!==seq)return;
  x=out;queries=[];
  for(const [k,opts] of Object.entries(x.options)){
   $(k).innerHTML=`<option value="">全部${fields[k]}</option>`+opts.map(v=>`<option>${esc(v)}</option>`).join("");
   $(k).value=x.filters[k];
  }
  $("scope").textContent=`公开工单 · ${x.n} 条命中 · ${x.rev?"需求池 V"+x.rev:"需求池暂无可用快照"} · 最近样本 ${x.anchor||"—"}`;
  if(!x.n)$("message").textContent="该范围没有可分析的反馈，请调整筛选。";
  if(screen!=="reports")$("actions").innerHTML='<a class="btn" id="jump" href="/reports">查看分析报告 →</a>';
  $("content").innerHTML=({overview,insights,reports})[screen]();
  for(const a of document.querySelectorAll(".site nav a,#jump")){
   const url=new URL(a.href);
   if(["/","/reports","/insights"].includes(url.pathname)){
    url.hash=new URLSearchParams(Object.entries(filters).filter(([,v])=>v)).toString();
    a.setAttribute('href',url.pathname+url.hash);
   }
  }
  history.replaceState(null,"",location.pathname+(document.querySelector(".site nav a[aria-current]").hash||""));
 }catch(e){
  if(request!==seq)return;
  $("message").textContent=e.message;$("content").textContent="";$("scope").textContent="请检查筛选条件";
 }
}
function init(){
 $("title").textContent=titles[screen];document.title=`${titles[screen]} · InsightFlow`;
 const hash=new URLSearchParams(location.hash.slice(1));
 for(const k of Object.keys(fields)){
  const value=hash.get(k)||"";
  if($(k).tagName==="SELECT")$(k).add(new Option(value,value));
  $(k).value=value;
 }
 $("filters").onchange=refresh;
 $("filters").onsubmit=e=>{e.preventDefault();refresh()};
 $("reset").onclick=()=>{for(const k of Object.keys(fields))$(k).value="";refresh()};
 $("close").onclick=()=>$("drill").close();
 $("content").onclick=e=>{const btn=e.target.closest("[data-drill]");if(btn)drill(+btn.dataset.drill)};
 $("content").onkeydown=e=>{if(e.target.matches("circle")&&["Enter"," "].includes(e.key)){e.preventDefault();drill(+e.target.dataset.drill)}};
 window.onunhandledrejection=e=>{$("message").textContent=e.reason.message};
 refresh();
}
init();
