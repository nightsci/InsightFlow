"use strict";
const $=id=>document.getElementById(id);
const esc=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const options=(a,v="")=>a.map(x=>`<option ${x===v?"selected":""}>${esc(x)}</option>`).join("");
const table=(cols,rows)=>`<div class="scrollx"><table><thead><tr>${cols.map(c=>`<th>${c}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(x=>`<td>${x}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const empty=t=>`<div class="empty">${esc(t)}</div>`;
let data,weights,view=[],page=1,cell=null,selected=new Set(),busy=false,token=0;
const locked=()=>data.rev!==data.head;
const sample=id=>data.items.find(d=>d.id===id);
const difference=v=>v==null?"—":v===0?"持平":v>0?"↑"+v:"↓"+-v;
const score=d=>d.points==null?"待评估":d.points.toFixed(2);
function error(e){
 const text=e.message||"请求失败";
 if($("dialog").open){$("err").textContent=text;$("err").scrollIntoView({block:"nearest"})}
 else{$("toast").textContent=text;$("toast").hidden=false;setTimeout(()=>$("toast").hidden=true,4800)}
}
window.addEventListener("unhandledrejection",e=>{e.preventDefault();error(e.reason)});
async function api(op,b={}){
 const r=await fetch("/pool/action",{method:"POST",headers:{"Content-Type":"application/json","X-Local-Token":document.querySelector("meta[name=local-token]").content},body:JSON.stringify({rev:data?.rev,op,...b})});
 if(!r.ok)throw Error((await r.json()).error);
 return op==="csv"?r.blob():r.json();
}
function show(title,body){
 $("heading").textContent=title;$("body").innerHTML=body;$("err").textContent="";
 if(!$("dialog").open)$("dialog").showModal();
 $("dialog").scrollTop=0;
}
function download(blob,filename){
 const link=document.createElement("a");link.href=URL.createObjectURL(blob);link.download=filename;link.click();
 setTimeout(()=>URL.revokeObjectURL(link.href),3000);
}
function comparable(a,b){
 return b.completeness-a.completeness||a.available.join().localeCompare(b.available.join())||(a.within??Infinity)-(b.within??Infinity)||a.id-b.id;
}
function rank(ranking){
 const byId=new Map(ranking.map(x=>[x.id,x]));
 for(const d of data.items)Object.assign(d,byId.get(d.id));
 data.items.sort(comparable);
}
async function home(rev){
 token++;
 data=await api("home",{rev});weights={...data.weights};rank(data.ranking);
 $("badge").textContent=data.items.length?`V${data.rev} · 阈值 ${data.threshold.toFixed(2)}`:"待聚类";
 $("asof").textContent=`公开反馈 v1.0　${data.total} 条可分析　最近样本 ${data.anchor||"—"}　仅同产品匹配`;
 $("notice").innerHTML=locked()?`正在查看历史快照，编辑前请 <button class="link" id="back">返回最新版</button>`:!data.items.length?"尚无当前名单的需求池。请点击「调整聚类」预览并生成。":"";
 if($("back"))$("back").onclick=()=>home();
 $("cluster").disabled=locked()||!data.total;$("tune").disabled=!data.items.length;
 for(const [k,label,a] of [["product","产品",Object.keys(data.products)],["module","模块",data.modules],["status","状态",data.states],["impact","影响",[...data.impacts,"S0 / S1"]]]){
  const val=$(k).value;$(k).innerHTML=`<option value="">全部${label}</option>`+options(a,val);
 }
 resetSelection();render();
}
function resetSelection(){cell=null;selected.clear();page=1}
function highlight(d){
 return `<button class="mini" data-id="${d.id}"><div><b>${esc(d.name)}</b><small>${esc(d.product)} · ${d.impact} · ${d.count} 张工单</small></div><strong>${d.freq} 条</strong></button>`;
}
function matchesGap(d){
 const level=$("completeness").value;
 if(level&&d.completeness!==+level)return false;
 const gap=$("gap").value;
 const impact=d.impact==="未知",effort=d.effort==="未知";
 return !gap||({impact,ease:effort,both:impact&&effort,quote:d.valid<d.count,full:!impact&&!effort})[gap];
}
const band=d=>d.freq===1?0:d.freq===2?1:d.freq<=4?2:3;
const bands=["1","2","3–4","5+"];
function render(){
 const q=$("search").value.trim().toLowerCase().replace(/^#(?=\d)/,"");
 const rows=data.items.filter(d=>matchesGap(d)&&["product","module","status","impact"].every(k=>{
  const v=$(k).value;return !v||d[k]===v||v==="S0 / S1"&&["S0","S1"].includes(d.impact);
 })&&[d.name,d.pain,d.expect,d.id,...d.ids,...d.numbers,...d.quotes].join(" ").toLowerCase().includes(q));
 const multi=rows.filter(d=>d.freq>=2).sort((a,b)=>b.freq-a.freq);
 const high=rows.filter(d=>["S0","S1"].includes(d.impact));
 const stats=[["关联工单",rows.reduce((n,d)=>n+d.count,0)],["需求候选",rows.length],["多工单需求",rows.filter(d=>d.count>1).length],["高影响需求",high.length],["投入未知",rows.filter(d=>d.effort==="未知").length]];
 $("stats").innerHTML=stats.map(([label,n])=>`<div><small>${label}</small><b>${n}</b></div>`).join("");
 $("top").innerHTML=multi.slice(0,3).map(highlight).join("")||empty("暂无重复出现的问题");
 $("critical").innerHTML=high.slice(0,3).map(highlight).join("")||empty("未发现已记录的高影响需求");
 $("matrix").innerHTML="<span></span>"+bands.map(b=>`<span>${b}</span>`).join("")+data.impacts.map((level,j)=>
  `<span>${level}</span>`+bands.map((b,k)=>{
   const n=rows.filter(d=>d.impact===level&&band(d)===k).length;
   return `<button title="${level} · 频次 ${b}" class="${j===4?"none":j<2?"hot":k>0?"mid":"low"}" data-cell="${j}:${k}" ${n?"":"disabled"}>${n||"–"}</button>`;
  }).join("")).join("");
 view=rows.filter(d=>!cell||d.impact===cell[0]&&band(d)===cell[1]);
 $("active").innerHTML=cell?`矩阵筛选　${cell[0]} · 频次 ${bands[cell[1]]}　<button class="link" id="clear">清除</button>`:"";
 if($("clear"))$("clear").onclick=()=>{resetSelection();render()};
 const sort=$("sort").value;
 if(sort!=="rank")view.sort((a,b)=>sort==="day"?b.day.localeCompare(a.day):b[sort]-a[sort]);
 $("amount").textContent=`${view.length} 项 · ${Object.keys(weights).some(k=>weights[k]!==data.weights[k])?"试算权重":"已保存权重"}`;
 const max=Math.max(1,Math.ceil(view.length/15));
 page=Math.min(page,max);
 $("page").textContent=`${page} / ${max}`;$("prev").disabled=page<=1;$("next").disabled=page>=max;
 $("export").disabled=!view.length;
 $("list").innerHTML=view.length?table(["选择","需求 / 来源","产品","模块","工单 / 去重","影响","投入","优先分","当前状态"],view.slice((page-1)*15,page*15).map(d=>[
  `<input aria-label="选择需求 ${d.id}" type="checkbox" data-pick="${d.id}" ${selected.has(d.id)?"checked":""} ${locked()?"disabled":""}>`,
  `<div class="name"><button class="link" data-id="${d.id}">${esc(d.name)}</button><small>#${d.id} · ${esc(d.source)} · ${d.day}</small></div>`,
  esc(d.product),esc(d.module),`${d.count} / ${d.freq}`,`<span class="tag ${["S0","S1"].includes(d.impact)?"warn":""}">${d.impact}</span>`,d.effort,
  `<div class="score">${score(d)}<i><em style="width:${d.points||0}%"></em></i></div><small>已用权重 ${d.coverage}%</small><br><small>${d.complete?"齐全":"暂估"} · ${d.completeness}% · 组内 ${d.within??"—"}</small>`,
  `<span class="tag ${d.status==="计划解决"?"good":""}">${d.status}</span>`])):empty("没有符合条件的需求");
 updateMerge();
}
function updateMerge(){
 $("merge").disabled=selected.size<2||locked();$("merge").textContent=selected.size?`合并所选 (${selected.size})`:"合并所选";
}
function reason(){return '<label>决策理由（必填）<textarea id="reason" maxlength="600" rows="2" placeholder="依据、取舍或仍需核实的风险"></textarea></label>'}
function reasonText(){
 const why=$("reason").value.trim();if(!why)throw Error("请填写决策理由。");return why;
}
async function save(op,b){
 if(busy)return;
 busy=true;
 try{
  const result=await api(op,{...b,reason:reasonText()});$("dialog").close();await home(result.rev);
 }finally{busy=false}
}
const formula=`<p class="info">分数 = 100 × 有效项加权和 ÷ 有效权重和。频次取 ln(1+去重条数) / ln(11)，最多 1。S0 至 S3 分别为 1、0.8、0.5、0.2。证据按逐字可追溯比例计，未经人工核对乘 0.5。距样本最新日每 180 天新近性因子减半。小、中、大投入分别为 1、0.6、0.2。未知项不参与分母，无有效权重则待评估。未知投入的分数仅供初筛。</p>`;
const resetWarning='<p class="warning">变动组将按原文重建为待分析，需重新核实影响和投入。旧版保留，可从决策与版本查看或恢复。</p>';
function timeline(entries){
 return entries.map(h=>`<div class="event"><div class="bar"><strong>V${h.rev} · ${esc(h.action)}</strong><small>${esc(h.created.slice(0,16).replace("T"," "))} UTC</small></div>
 <p>${esc(h.reason)}</p><small>阈值 ${h.threshold}　${h.affected.length?"关联编号 "+h.affected.join("、"):"全池"}</small>
 <div class="actions"><button data-view="${h.rev}">查看 V${h.rev}</button>${h.rev!==data.head&&!locked()?`<button data-restore="${h.rev}">恢复为新版</button>`:""}</div></div>`).join("")||empty("暂无决策");
}
function edit(d,members){
 const field=(k,t,vs)=>`<label>${t}<select name="${k}">${options(vs,d[k])}</select></label>`;
 show("编辑需求 · #"+d.id,`<form id="editor">
 <label>需求名称<input name="name" required maxlength="500" value="${esc(d.name)}"></label>
 <div class="pairs">${field("module","业务模块",data.modules)}${field("status","处理状态",data.states)}
 ${field("impact","影响程度（人工判断）",data.impacts)}${field("effort","预计投入（人工估计）",data.efforts)}</div>
 ${[["pain","用户痛点"],["expect","用户期望"],["plan","建议解决方案"]].map(([k,t])=>`<label>${t}<textarea name="${k}" rows="2" maxlength="2000" required>${esc(d[k])}</textarea></label>`).join("")}
 ${members.map((r,j)=>`<details><summary>查阅 #${r.number} 正文</summary><pre>${esc(r.body)}</pre></details><label>原文证据 #${r.number}<textarea name="quote" maxlength="500">${esc(d.quotes[j])}</textarea></label>`).join("")}
 <label><input type="checkbox" name="checked" ${d.checked?"checked":""}> 我已逐条核对证据及其与需求的关联</label>
 ${reason()}<button id="submit" class="primary">保存新版本</button></form>`);
 $("editor").oninput=e=>{if(["quote","name","pain","expect","plan","module"].includes(e.target.name))$("editor").elements.checked.checked=false};
 $("editor").onsubmit=async e=>{
  e.preventDefault();const f=new FormData($("editor")),v=Object.fromEntries(f);
  delete v.quote;v.quotes=f.getAll("quote");v.checked=f.has("checked");
  await save("edit",{id:d.id,values:v});
 };
}
function scenario(d){
 const labels=d.missing.map(k=>k==="impact"?"影响等级":"研发投入").join("、");
 const line=d.missing.length?
  `待补${labels}。按可选档位分别取最低分和最高分，补齐后为 <strong>${d.lower.toFixed(2)}–${d.upper.toFixed(2)} 分</strong>。仅用于试算，不写入估计值。`:
  "所有正权重项都已参与计算。";
 return `<p id="scenario" class="info"><strong>已用权重 ${d.coverage}%</strong>　${line}</p>`;
}
async function detail(id){
 const d=sample(id);
 const x=await api("detail",{id,weights});
 const total=Object.keys(weights).reduce((t,k)=>t+(d.signals[k]==null?0:weights[k]),0);
 show("需求 #"+id+`　·　${d.product}`,`<h2>${esc(d.name)}</h2><p class="muted">${esc(d.module)}　${d.status}　${d.method}　${esc(d.source)}　${d.similarity==null?"独立问题":"组内最低余弦 "+d.similarity.toFixed(3)}</p>
 <div class="actions">${locked()?"":'<button class="primary" id="edit">编辑与决策</button>'}<button id="report">生成分析草稿</button>${d.count>1&&!locked()?'<button id="split">拆分需求</button>':""}</div>
 ${[["用户痛点",d.pain],["用户期望",d.expect],["建议方案",d.plan]].map(([t,v])=>`<p><strong>${t}　</strong>${esc(v)}</p>`).join("")}
 <h3>优先分 ${score(d)}　·　${d.complete?"信息齐全":"暂估"}　·　同维度排名 ${d.within??"—"}</h3>
 <p>维度完整度 ${d.completeness}%　有效评分项　${d.effective.map(k=>data.names[k]).join("、")||"暂无"}</p>

 ${scenario(d)}
 <small>影响 ${d.impact}（${d.impact_source}）　投入 ${d.effort}（${d.effort==="未知"?"待估":"人工估计"}）　可追溯 ${d.valid}/${d.count}　${d.checked?"已人工核对":"未人工核对"}</small>
 ${table(["评分项","因子","权重","贡献分","权重 −20% 排名","+20% 排名"],Object.keys(data.names).map(k=>[k,weights[k]]).map(([k,w])=>{
  const v=d.signals[k];return [data.names[k],v==null?"未知":v.toFixed(3),w,v==null||!total?"—":(100*w*v/total).toFixed(2),...x.sensitivity[k].map(n=>n??"—")];
 }))}
 <details><summary>计算规则与敏感性</summary>${formula}<p>每次只调一项权重，显示相同可用维度组内的排名，零权重不变。并列时编号小者在前。</p></details>
 <h3>关联证据 · ${d.count} 张工单 / 去重 ${d.freq} 条</h3>
 ${x.members.map((m,j)=>`<p><a href="${esc(m.url)}" target="_blank" rel="noreferrer">${esc(m.product)} #${m.number} ↗</a>　${esc(m.title)}</p>
 <blockquote>${esc(d.quotes[j]||"待提取")}</blockquote><details><summary>${m.day} · 查看脱敏原文</summary><pre>${esc(m.raw)}</pre></details>`).join("")}
 <h3>组外相似工单</h3><small>显示与组内任一工单的最高余弦值，最低 0.10。相关不等于同一诉求。</small>
 ${x.nearby.map(n=>`<p><button class="link" data-id="${n.id}">${n.score.toFixed(3)}　#${n.number} ${esc(n.title)}</button></p>`).join("")||"<p>暂无相似工单</p>"}
 <h3>关联决策记录</h3>${timeline(x.history)}`);
 if($("edit"))$("edit").onclick=()=>edit(d,x.members);
 if($("split"))$("split").onclick=()=>{
  show("勾选要移入新需求的工单",x.members.map(m=>`<label><input type="checkbox" name="move" value="${m.id}"> #${m.number} ${esc(m.title)}</label>`).join("")+resetWarning+reason()+'<button class="primary" id="applySplit">确认拆分</button>');
  $("applySplit").onclick=()=>save("split",{id,ids:[...document.querySelectorAll("[name=move]:checked")].map(el=>+el.value)});
 };
 $("report").onclick=async()=>{
  const r=await api("report",{id});
  show("本地分析草稿",`<pre>${esc(r.text)}</pre><button id="download">下载 Markdown</button>`);
  $("download").onclick=()=>download(new Blob([r.text],{type:"text/markdown;charset=utf-8"}),`需求-${id}-V${data.rev}.md`);
 };
}
function previewGroups(r){
 const details=r.preview.map(g=>{
  const status=g.changed?"将重建":"保留";
  const label=g.similarity==null?"独立问题":"最低余弦 "+g.similarity.toFixed(3);
  const members=g.members.map(m=>`<p>#${m.number} · ${esc(m.language)}　${esc(m.title)}</p>`).join("");
  return `<div class="event"><span class="tag ${g.changed?"warn":"good"}">${status}</span>　${esc(g.product)} · ${label}${g.mixed?" · 跨语言需核对":""}${members}</div>`;
 }).join("");
 return `<p class="info">${data.total} 条 → ${r.groups} 组，含 ${r.singles} 个独立问题、${r.mixed} 个跨语言组。将改动 ${r.changed} 个原组。</p>
 ${details?`<details id="groups" open><summary>多工单组与新拆出的独立问题</summary><div style="max-height:32vh;overflow:auto">${details}</div></details>`:""}
 ${r.differences.length?`<details id="languages"><summary>语言判断差异 · ${r.differences.length} 条</summary><p>剔除脱敏占位符后重检，预览采用重检值。仅供核对，未更新原记录。</p>${r.differences.map(m=>`<p>${esc(m.product)} #${m.number}　${esc(m.original)} → ${esc(m.language)}　${esc(m.title)}</p>`).join("")}</details>`:""}`;
}
$("cluster").onclick=()=>{
 show("聚类版本",`<p>仅同产品比较。英文词、中文双字和少量中英术语用 TF-IDF 加权，组内任意两条的余弦相似度必须达到阈值。较低阈值容易误合并，不做自动翻译。</p>
 <label>相似度阈值（0.10–1.00）<input type="number" step="0.01" min="0.1" max="1" id="threshold" value="${data.threshold}"></label>
 <button id="preview">预览分组</button><div id="estimated"></div>${resetWarning}${reason()}<button id="build" disabled class="primary">生成新版本</button>`);
 $("threshold").oninput=()=>{$("build").disabled=true;$("estimated").textContent=""};
 $("preview").onclick=async()=>{
  const t=+$("threshold").value;
  const r=await api("preview",{threshold:t});
  if(!$("threshold")||t!==+$("threshold").value)return;
  $("estimated").innerHTML=previewGroups(r);
  $("build").disabled=false;$("build").onclick=()=>save("build",{threshold:t});
 };
};
$("tune").onclick=()=>{
 const sliders=Object.keys(data.names).map(k=>[k,weights[k]]).map(([k,v])=>`<label class="adj">${data.names[k]}<input type="range" name="${k}" min="0" max="100" value="${v}"><output>${v}</output></label>`).join("");
 show("评分权重 · 即时试算",`${sliders}${formula}<div id="trial"></div><div class="actions"><button id="defaults">恢复默认值</button><button id="try">应用到当前视图</button></div>
 ${locked()?"":reason()+'<button id="persist" class="primary">保存为版本</button>'}`);
 const controls=[...document.querySelectorAll(".adj input")];
 let timer,candidate,last;
 function update(){
  const id=++token;clearTimeout(timer);$("err").textContent="";
  candidate=Object.fromEntries(controls.map(c=>{c.nextElementSibling.value=c.value;return [c.name,+c.value]}));
  $("try").disabled=true;if($("persist"))$("persist").disabled=true;
  $("trial").textContent="重新排序中…";
  timer=setTimeout(async()=>{
   if(!Object.values(candidate).some(Boolean)){if($("trial"))$("trial").textContent="至少保留一项权重";return}
   const ranking=await api("rank",{weights:candidate});
   if(token!==id||!$("trial"))return;
   last=ranking;
   $("trial").innerHTML=table(["分组试算预览","优先分","已用权重","维度 / 组内排名"],ranking.slice().sort(comparable).slice(0,5).map(r=>[esc(sample(r.id).name.slice(0,45)),score(r),r.coverage+"%",r.available.length+" 项 / "+(r.within??"—")]));
   $("try").disabled=false;if($("persist"))$("persist").disabled=false;
  },140);
 }
 controls.forEach(c=>c.oninput=update);update();
 $("defaults").onclick=()=>{controls.forEach(c=>c.value=data.default[c.name]);update()};
 $("try").onclick=()=>{rank(last);weights=candidate;page=1;render();$("dialog").close()};
 if($("persist"))$("persist").onclick=()=>save("weights",{weights:candidate});
};
$("export").onclick=async()=>download(await api("csv",{weights,ids:view.map(d=>d.id)}),`InsightFlow_需求池_V${data.rev}.csv`);
$("merge").onclick=()=>{
 const ids=[...selected];
 show("合并为同一需求",ids.map(i=>`<p>${esc(sample(i).product)} · ${esc(sample(i).name)}</p>`).join("")+resetWarning+reason()+'<button class="primary" id="applyMerge">确认合并</button>');
 $("applyMerge").onclick=()=>save("merge",{ids});
};
$("history").onclick=()=>show("决策与版本 · 同一数据范围",timeline(data.history));
$("close").onclick=()=>$("dialog").close();
document.addEventListener("click",async e=>{
 const el=e.target.closest("button");if(!el)return;
 const {id,view,restore,cell:pair}=el.dataset;
 if(id)return detail(+id);
 if(view){$("dialog").close();return home(+view)}
 if(restore){
  show("恢复 V"+restore,`<p>将当时的分组、内容、状态和权重复制为新版本。历史版本仍保留。</p>`+reason()+'<button id="applyRestore" class="primary">确认恢复</button>');
  $("applyRestore").onclick=()=>save("restore",{target:+restore});
 }
 if(pair){
  const [j,k]=pair.split(":").map(Number);
  resetSelection();cell=[data.impacts[j],k];render();$("active").scrollIntoView({block:"start"});
 }
});
$("list").onchange=e=>{
 const id=+e.target.dataset.pick;
 if(id){if(e.target.checked)selected.add(id);else selected.delete(id);updateMerge()}
};
const filters=["product","module","impact","status","search","gap","completeness"];
for(const k of filters)$(k).oninput=()=>{resetSelection();render()};
$("reset").onclick=()=>{for(const k of filters)$(k).value="";resetSelection();render()};
$("high").onclick=()=>{$("impact").value="S0 / S1";resetSelection();render()};
$("sort").onchange=()=>{page=1;render()};
$("prev").onclick=()=>{page--;render()};
$("next").onclick=()=>{page++;render()};
home();
