"use strict";
document.getElementById("home").addEventListener("click",e=>e.preventDefault());
const $=id=>document.getElementById(id),esc=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const na="暂无数据",pct=v=>(100*v).toFixed(1)+"%";
const table=(head,rows,cls="")=>`<div class="tableArea ${cls}"><table><thead><tr>${head.map(h=>`<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(x=>`<td>${x}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
let data,tab="assist",running=false;
async function api(body){
 const res=await fetch(body?"/lab/action":"/lab/home",body?{method:"POST",headers:{"Content-Type":"application/json","X-Local-Token":document.querySelector('meta[name=local-token]').content},body:JSON.stringify(body)}:{});
 const x=await res.json();if(!res.ok)throw Error(x.error||"请求失败");return x;
}
function show(t,s){
 $("title").textContent=t;$("dialogBody").innerHTML=s+'<p id="err"></p>';
 if(!$("dialog").open)$("dialog").showModal();
 $("dialog").scrollTop=0;
}
window.addEventListener("unhandledrejection",e=>{
 e.preventDefault();
 if($("dialog").open){$("err").textContent=e.reason.message;$("err").scrollIntoView();return}
 $("toast").textContent=e.reason.message;$("toast").hidden=false;setTimeout(()=>$("toast").hidden=true,5000);
});
$("close").onclick=()=>$("dialog").close();
async function refresh(to=tab){
 if(running)return;
 data=await api();tab=to;
 $("mode").textContent=data.live?"已允许真实请求，默认模拟":"仅模拟 · 未启用付费调用";
 $("spec").textContent="规范 v"+data.spec;
 const rows=data.tasks;
 const counts=[["开发样本",rows.length],["Codex 建议",rows.filter(r=>r.advice!=="暂无").length],["辅助已确认",rows.filter(r=>r.advice==="已确认").length],["人工已提交",rows.filter(r=>["已提交","已确认"].includes(r.status)).length],["独立已声明",rows.filter(r=>r.certified).length]];
 $("stats").innerHTML='<div class="metrics">'+counts.map(([t,n])=>`<div><small>${t}</small><b>${n}</b></div>`).join("")+"</div>";
 document.querySelectorAll(".tabs button").forEach(b=>b.className=b.id===tab?"active":"");
 ({assist,experiments,results})[tab]();
}
function assist(){
 $("area").innerHTML=`<div class="box"><div class="bar"><h2>Codex 辅助标注</h2><button id="batch">批量查看建议</button></div>
 <p>辅助确认单独保存，不会更改人工草稿。需要独立评测时，请先完成<a href="/annotate">人工盲标</a>并逐条声明。</p>
 <p class="warning">查看建议会记录接触时间。已看过的样本不能再补做独立声明。批量查看将涉及全部已有建议。</p></div>
 ${table(["编号","产品","人工状态","辅助状态","独立资格","操作"],data.tasks.map(r=>[r.id,esc(r.product),r.status,r.advice,r.certified?"已声明":r.exposed?"已接触":`<button data-cert="${r.id}" ${["已提交","已确认"].includes(r.status)?"":"disabled"}>独立声明</button>`,`<button class="link" data-view="${r.id}" ${r.advice==="暂无"?"disabled":""}>查看建议 →</button>`]),"roster")}`;
 $("batch").onclick=async()=>{
  if(!confirm("将展示全部 Codex 建议并记录接触时间。尚未独立声明的样本将失去本轮独立资格，继续吗？"))return;
  const rows=await api({op:"batch"});await refresh();
  const counts={};
  for(const k of ["kind","module","mood","severity","uncertain"]){
   counts[k]={};
   for(const r of rows){const value=r.content[k];counts[k][value]=(counts[k][value]||0)+1}
  }
  show("Codex 辅助标注 · 当前修订",`<p class="info">${Object.entries(counts).map(([k,d])=>esc(data.fields[k])+"　"+Object.entries(d).map(([t,n])=>esc(t)+" "+n).join(" · ")).join("<br>")}<br>请复核集中分布，故障不等于抱怨。</p>`+table(["编号","核心问题","类型","模块","情绪","影响","复核"],rows.map(({issue,content:v})=>[`<button data-view="${issue}">#${issue}</button>`,...[v.summary,v.kind,v.module,v.mood,v.severity,v.uncertain].map(esc)]),"wide"));
  bindViews($("dialogBody"));
 };
 bindViews($("area"));
 document.querySelectorAll("[data-cert]").forEach(b=>b.onclick=async()=>{
  const r=data.tasks.find(x=>x.id===+b.dataset.cert);
  if(confirm("本人确认此修订独立完成，未参考任何建议、预测或已有答案。")){
   await api({op:"certify",id:r.id,rev:r.rev,independent:true});await refresh();
  }
 });
}
function bindViews(node){
 node.querySelectorAll("[data-view]").forEach(b=>b.onclick=async()=>{
  const id=+b.dataset.view;
  if(!data.tasks.find(r=>r.id===id).exposed&&!confirm("查看将记录本条接触时间。未声明的样本将失去独立资格，继续吗？"))return;
  const x=await api({op:"view",id});await refresh();
  const fields=Object.entries(data.fields).filter(([k])=>!["start","end"].includes(k));
  const v=x.record.content;
  show("Codex 辅助标注 #"+id+"　修订 "+x.record.rev,`<h3>${esc(x.title)}</h3>
  <details><summary>展开清洗正文</summary><pre>${esc(x.text)}</pre></details>
  <form id="advice"><div class="pairs">${fields.map(([k,t])=>`<label>${esc(t)}${data.options[k]?`<select name="${k}">${data.options[k].map(y=>`<option ${v[k]===y?"selected":""}>${esc(y)}</option>`).join("")}</select>`:`<textarea name="${k}" rows="3">${esc(v[k])}</textarea>`}</label>`).join("")}</div></form>
  <details><summary>初始建议与证据位置</summary><pre>${esc(JSON.stringify(x.first.content,null,2))}</pre></details>
  <p class="muted">复核后请记录理由，需人工核实选否后可确认。本操作不写入独立人工答案。</p>
  ${data.frozen?"已冻结":'<div class="actions"><button id="edit">保存修改</button><button class="primary" id="confirm">人工确认辅助稿</button></div>'}`);
  if(!data.frozen)for(const op of ["edit","confirm"])$(op).onclick=async()=>{
    await api({op,id,rev:x.record.rev,values:Object.fromEntries(new FormData($("advice")))});
    $("dialog").close();await refresh();
  };
 });
}
const money=x=>x==null?na:"¥"+x.toFixed(6);
function diagnostics(){
 const live=data.runs.filter(r=>r.mode==="live");
 if(!live.length)return "";
 return '<h3>响应质量与单条开销</h3>'+table(["版本","响应数","JSON 对象","四维合法","原文逐字匹配率","终态数","平均 ms","P95 ms","平均 Token","平均成本"],live.map(r=>{
 const q=r.stats,ratio=k=>q[k]==null?na:pct(q[k]),num=k=>q[k]==null?na:q[k].toFixed(1);
 return [r.prompt+" #"+r.id,q.responses||0,ratio("json"),ratio("labels"),ratio("evidence"),
 q.settled||0,num("mean_ms"),num("p95_ms"),num("mean_tokens"),money(q.mean_cost)];
 }))+'<p class="muted">前三项比例以收到的响应为分母，包含重试。逐字匹配要求引文同时出现于发送正文和脱敏原文。单条统计按终态工单汇总各次尝试，含失败，不含退避等待。用量缺失不报成本，按高峰价折算。</p>';
}
async function plan(scope,v3=false){
 const b={scope,mode:$("schedule").value,prompt:scope==="bulk"?$("bulkVersion").value:v3?"V3":"V2"},real=b.mode==="live";
 if(!data.prompts.V3)throw Error("当前服务还在使用旧版，请关闭原启动窗口并重新启动。");
 const x=await api({op:"plan",...b});
 if(v3&&(x.jobs.length!==1||x.jobs[0].prompt!=="V3"))throw Error("计划不符，已拦截。");
 const rows=x.jobs.map(r=>[r.prompt,x.n,r.input_tokens,r.output_tokens,money(r.expected_cost),r.max_calls,money(r.estimate),money(r.config.budget)]);
 show(v3?"仅运行开发组 V3":scope==="dev"?"开发组 A/B 实验":"非评测反馈批量分类",`<p>已逐条检查字段与敏感信息规则，仅发送编号、标题和清洗正文。规则筛查可能漏检。</p>
 <p>deepseek-flash · 非思考 · 温度 0 · 输出上限 768 · 超时 45 秒 · 最多重试 1 次</p>`+
 table(["版本","工单","输入约","输出约","常规费用","最多请求","保守预留","预算上限"],rows)+
 `<p>常规按高峰未命中缓存、每条输出 256 Token、无重试估算。保守预留按请求字节数加余量、输出上限和所有重试计算。</p>
 <p class="${real?"warning":"info"}">${real?"将发送公开工单并产生费用，请确认数据范围及预算。":"仅本地模拟，不联网、不保存预测。"}
 ${v3?"仅创建 V3，不重跑 V1 和 V2。":scope==="dev"?"两组依次执行。暂停后可分别续跑。":"每批最多 25 次请求，完成后点击继续。预测单独保存。"}</p>
 <button id="launch" class="primary">${real?"确认付费运行":"开始本地演练"}</button>`);
 $("launch").onclick=async e=>{
  e.target.disabled=true;
  const out=await api({...b,op:"launch",approval:x.approval});
  $("dialog").close();await execute(...out.runs);
 };
}
function paired(rows){
 const {pairs=[],baseline}=rows[0],total=Object.values(baseline).reduce((x,y)=>x+y,0);
 const moods=[["初始 Codex",baseline],...rows.map(r=>[r.prompt,r.mood])];
 const mood=table(["来源","正向","中性","负向","无法判断"],moods.map(([k,d])=>[k,...["正向","中性","负向","无法判断"].map(m=>d[m]||0)]));
 const note=total&&baseline["中性"]===total?'<p class="warning">辅助稿情绪全部为中性。恒选中性也会得到完全一致，不能说明模型能区分情绪。请核对是否有明确不满、赞许或只有日志，技术故障本身不足以判断负向。</p>':"";
 const review=rows.flatMap(r=>(r.ai?.cases||[]).filter(c=>c.diffs.some(d=>d.field===data.fields.mood)).map(c=>{
  const d=c.diffs.find(d=>d.field===data.fields.mood);
  return [r.prompt,c.id,esc(d.expected),esc(d.predicted),esc(c.quote),esc(c.reason)];
 }));
 return '<h3>情绪分布与分歧复核</h3>'+mood+note+(review.length?table(["版本","编号","辅助","模型","模型引文","判断依据"],review,"wide"):"")+
 (!pairs.length?"":'<h3>两两一致率</h3>'+table(["版本",...Object.keys(pairs[0].dims).map(k=>esc(data.fields[k])),"四维全同","引文位置重叠"],pairs.map(p=>[p.versions.join(" / "),...Object.values(p.dims).map(d=>pct(d.agreement)),pct(p.all),p.overlap==null?na:pct(p.overlap)]))+
 pairs.map(p=>'<details><summary>'+p.versions.join(" / ")+' · 标签与引文差异</summary>'+table(["编号","标签变化",...p.versions.map(v=>v+" 引文与依据")],p.cases.map(c=>[c.id,c.diffs.map(d=>esc(d.field+" "+d.expected+" → "+d.predicted)).join("<br>")||"仅引文不同",esc(c.reference+" · "+c.first_reason),esc(c.quote+" · "+c.reason)]),"wide")+"</details>").join(""));

}
function experiments(){
 $("area").innerHTML=`<div class="box">
 <div class="bar"><h2>配对实验与批量分类</h2></div>
 <p>已有 V1、V2 结果时，只运行 V3。批量任务另取未进入评测的公开反馈。两类任务均排除留出和隔离工单。</p>
 <div class="actions"><label>计划模式<select id="schedule"><option value="mock">本地模拟</option><option value="live" ${data.live?"":"disabled"}>真实请求</option></select></label>
 <button id="pairPlan">核对 A/B 计划</button><button id="onlyV3" class="primary">仅运行 V3 · 核对计划</button>
 <label>批量版本<select id="bulkVersion"><option>V2</option><option>V3</option><option>V1</option></select></label><button id="bulkPlan">核对批量计划</button></div>
 <div class="bar"><h2>自定义开发实验</h2><div class="actions"><button id="v1">查看 V1 基础版</button><button id="v2">查看 V2 边界与示例</button><button id="v3">查看 V3 引文规则</button></div></div>
 <form id="config"><div class="config">
 <label>运行方式<select name="mode"><option value="mock">本地模拟</option><option value="live" ${data.live?"":"disabled"}>真实请求</option></select></label>
 <label>提示词<select name="prompt"><option>V1</option><option>V2</option><option>V3</option></select></label>
 <label>模型<select name="model">${Object.keys(data.prices).map(m=>`<option>${esc(m)}</option>`).join("")}</select></label>
 <label>温度<input type="number" name="temperature" value="0" min="0" max="1" step="0.1" required></label>
 <label>输出上限 / Token<input type="number" name="max_tokens" value="768" min="256" max="2048" required></label>
 <label>最多重试次数<input type="number" name="retries" value="1" min="0" max="2" required></label>
 <label>预算 / 元<input type="number" name="budget" value="0" min="0" max="50" step="0.01" required></label></div>
 <div class="bar"><label><input id="all" type="checkbox"> 全选开发组</label><small id="count"></small></div>
 <div class="config">${data.tasks.map((t,j)=>`<label><input type="checkbox" name="ids" value="${t.id}" ${j?"":"checked"}> ${t.id} · ${esc(t.product)}</label>`).join("")}</div>
 <div class="bar"><small>模拟仅检查协议。真实请求仅发送编号、标题和清洗正文。</small><button class="primary" id="preview">核对数量与预算</button></div></form>
 <div id="progress" hidden class="info"><div class="bar"><strong id="current"></strong><button id="pause">本次请求后暂停</button></div><progress id="meter"></progress></div>
 ${diagnostics()}<h2>实验记录</h2><p class="muted">点击编号查看参数、提示词快照和失败原因。用量缺失时不推算实际消耗。</p></div>
 ${!data.runs.length?'<div class="empty">暂无实验</div>':table(["实验","版本","方式","通过 / 计划","尝试","Token","均耗时 / ms","估算费用","每条成功成本","操作"],data.runs.map(r=>[
 `<button class="link" data-run="${r.id}">#${r.id} · ${esc(r.created.slice(0,16).replace("T"," "))} UTC</button>`,r.prompt+(r.params.scope==="bulk"?" · 批量":" · 开发"),r.mode==="live"?"真实":"模拟",`${r.ok} / ${r.n}`,r.attempts,r.tokens??na,r.avg_ms??na,money(r.cost),money(r.unit),r.pending.length?`<button data-resume="${r.id}">继续 ${r.pending.length} 条</button>`:r.errors.length?"有失败":"完成"]))}`;
 $("pairPlan").onclick=()=>plan("dev");
 $("onlyV3").onclick=()=>plan("dev",true);
 $("bulkPlan").onclick=()=>plan("bulk");
 for(const v of ["V1","V2","V3"])$(v.toLowerCase()).onclick=()=>show("提示词 "+v,`<pre>${esc(data.prompts[v])}</pre>`);
 const form=$("config"),boxes=[...form.querySelectorAll("[name=ids]")];
 function count(){
  const n=boxes.filter(x=>x.checked).length;
  $("all").checked=n===boxes.length&&n>0;
  $("count").textContent=`已选 ${n} / ${boxes.length} 条`;$("preview").disabled=!n;
 }
 $("all").onchange=()=>boxes.forEach(x=>x.checked=$("all").checked);
 form.onchange=count;count();
 form.onsubmit=async e=>{
  e.preventDefault();
  const values=new FormData(form),b=Object.fromEntries(values);
  b.ids=values.getAll("ids").map(Number);
  for(const k of ["budget","max_tokens","temperature","retries"])b[k]=+b[k];
  const x=await api({...b,op:"preview"});
  const real=b.mode==="live";
  show("核对本次实验",`<p>${b.prompt} · ${esc(b.model)} · ${b.ids.length} 条 · 含重试至多 ${x.max_calls} 次</p>
  <p>按高峰单价估算 ${money(x.estimate)}，所设预算 ${money(b.budget)}。按请求字节数加余量和输出上限估算，实际以账单为准。</p>
  <p class="${real?"warning":"info"}">${real?"将向 DeepSeek 发送开发数据并产生费用。":"本地模拟，无网络请求，不产生模型费用或评测分数。"}</p>
  <button class="primary" id="start">${real?"确认付费运行":"开始模拟"}</button>`);
  $("start").onclick=async e=>{
   e.target.disabled=true;
   const {run}=await api({...b,op:"start",approval:x.fingerprint});
   $("dialog").close();await execute(run);
  };
 };
 document.querySelectorAll("[data-resume]").forEach(b=>b.onclick=()=>{
  const r=data.runs.find(x=>x.id===+b.dataset.resume);
  if(r.mode==="mock"||confirm(`续跑真实实验 #${r.id}，剩余 ${r.pending.length} 条，原总预算 ${money(r.params.budget)}，可能产生费用。确认继续？`))return execute(r.id);
 });
 document.querySelectorAll("[data-run]").forEach(b=>b.onclick=async()=>{
  const r=data.runs.find(x=>x.id===+b.dataset.run);
  const s=await api({op:"snapshot",run:r.id});
  const outputs=r.mode==="live"&&r.params.scope==="bulk"&&r.ok?await api({op:"bulk_outputs",run:r.id}):[];
  show(`实验 #${r.id} · ${r.prompt}`,`<p>返回模型 ${esc(r.models.join(", ")||na)}　运行前估算 ${money(r.estimate)}</p>
  ${outputs.length?'<details><summary>查看批量预测 · 未经人工确认</summary>'+predictions(outputs)+'</details>':""}
  <small>${esc(r.fingerprint)}</small><pre>${esc(JSON.stringify(r.params,null,2))}</pre>
  ${r.errors.map(x=>`<p class="warning">#${x.id} ${esc(x.error)}</p>`).join("")}<h3>提示词快照</h3><pre>${esc(s)}</pre>`);
 });
}
async function execute(...runs){
 if(running)return;
 running=true;let stop=false;
 $("progress").hidden=false;$("progress").scrollIntoView({block:"center"});
 $("pause").onclick=()=>{stop=true;$("pause").disabled=true};
 $("current").textContent="准备运行…";
 document.querySelectorAll("#area input,#area select,#area button:not(#pause),.tabs button").forEach(b=>b.disabled=true);
 try{
  for(const run of runs){
   let left;
   while(!stop){
   const r=await api({op:"step",run});
   $("meter").max=r.n;$("meter").value=r.n-r.pending.length;
   $("current").textContent=`实验 #${run} · 通过 ${r.ok} / ${r.n} · 剩余 ${r.pending.length}`;
   left??=r.params.batch_size||20;
   if(!r.pending.length)break;
   if(--left<=0&&r.params.scope==="bulk")break;
   }
  }
 }finally{
  running=false;document.querySelectorAll(".tabs button").forEach(b=>b.disabled=false);await refresh();
 }
}
function predictions(items){
 return table(["编号","类型","模块","情绪","影响","摘要","期望","引文","情绪引文","复核","判断依据"],
 items.map(y=>[y.id,...[y.kind,y.module,y.mood,y.severity,y.summary,y.expected,y.quote,y.mood_quote||"—",y.uncertain,y.reason].map(esc)]),"wide");
}
function results(){
 const runs=data.runs.filter(r=>r.mode==="live"&&r.params.scope!=="bulk"&&r.ok);
 $("area").innerHTML=`<div class="box"><h2>开发组对比</h2>
 <p>仅比较相同样本和设置下均成功的记录。独立人工参考用于计算四维指标，初始 Codex 建议仅用于一致性分析。</p>
 <p class="muted">Precision、Recall 和 F1 按出现过的类别做宏平均。下表仅看共同成功且有对应参考的工单。原文逐字匹配要求模型引文同时出现于清洗正文和脱敏原文，不评价证据是否充分。参考证据完全一致要求整段相同，位置重叠只要求在同一原文中共享至少一个字符位置，含完全相同。重复片段无法定位时从重叠分母排除。运行实验页另按全部响应统计，含重试。</p>
 <div class="actions">${["V1","V2","V3"].map(v=>`<label>${v}<select id="pick${v}"><option value="">不选择</option>${runs.filter(r=>r.prompt===v).map(r=>`<option value="${r.id}">#${r.id} · ${esc(r.params.model)} · ${r.n} 条</option>`).join("")}</select></label>`).join("")}
 <button id="compare" class="primary" ${runs.length?"":"disabled"}>查看指标与案例</button></div>
 <div id="scores" class="empty">Accuracy、Precision、Recall、Macro-F1、混淆矩阵及引文统计均暂无数据。模拟响应不计分。</div></div>`;
 $("compare").onclick=async()=>{
  const ids=["pickV1","pickV2","pickV3"].map(k=>+$(k).value).filter(Boolean);
  if(!ids.length)throw Error("至少选择一次实验。");
  if(!confirm("将展示预测及参考差异，并记录已接触样本。请先完成独立声明。继续吗？"))return;
  const rows=await api({op:"compare",runs:ids});
  $("scores").className="";
  $("scores").innerHTML=`<p class="info">共同成功 ${rows[0].matched} / ${rows[0].total} 条。缺少参考的样本不计分。</p>`+
   '<h3>整次实验用量与单条耗时 · 包含重试</h3>'+table(["版本","输入 Token","输出 Token","估算费用","平均 ms","P95 ms","共同成功原文逐字匹配率"],rows.map(r=>[r.prompt,r.usage?.inputs??na,r.usage?.outputs??na,money(r.usage?.cost),r.usage?.mean??na,r.usage?.p95??na,r.verbatim==null?na:pct(r.verbatim)]))+
   paired(rows)+rows.map(r=>'<details><summary>'+r.prompt+' #'+r.run+' · 查看共同成功的预测</summary>'+predictions(r.outputs)+'</details>').join("")+
   ["manual","ai"].map(type=>{
    const formal=type==="manual",metrics=formal?["accuracy","precision","recall","macro_f1"]:["agreement"];
    return `<h3>${formal?"独立人工评测":"Codex 辅助一致性"}</h3>`+(!rows[0][type]?`<p>${na}</p>`:
     table(["版本","参考数","维度",...(formal?["Accuracy","Precision","Recall","Macro-F1"]:["一致率"])],rows.flatMap(r=>Object.entries(r[type].dims).map(([k,d])=>[`${r.prompt} #${r.run}`,r[type].n,esc(data.fields[k]),...metrics.map(m=>pct(d[m]))])))+
     table(["版本","原文逐字匹配率","参考证据完全一致率","参考证据位置重叠率","可定位数"],rows.map(r=>{
      const q=r[type];return [r.prompt,q.verbatim==null?na:pct(q.verbatim),pct(q.evidence),q.overlap==null?na:pct(q.overlap),q.comparable??na];
     }))+
     rows.map(r=>detail(r,type)).join(""));
   }).join("");
 };
}
function detail(r,type){
 const v=r[type];
 return `<details><summary>${r.prompt} #${r.run} · ${type==="manual"?"混淆矩阵与错误分析":"标签交叉表与差异"}（${v.cases.length} 条）</summary>
 ${table(["维度","参考","预测","条数"],Object.entries(v.dims).flatMap(([k,d])=>d.matrix.map(row=>[esc(data.fields[k]),...row.map(esc)])))}
 ${v.cases.map(c=>`<div class="info"><strong>#${c.id}　${esc(c.reason)}</strong>
 ${c.diffs.map(d=>`<p>${esc(d.field)}　参考 ${esc(d.expected)}，预测 ${esc(d.predicted)}。核查边界：${esc(d.check)}</p>`).join("")}
 <p>参考引文　${esc(c.reference)}</p><p>预测引文　${esc(c.quote)}</p></div>`).join("")}</details>`;
}
for(const id of ["assist","experiments","results","home"])$(id).onclick=()=>refresh(id==="home"?"assist":id);
refresh();
