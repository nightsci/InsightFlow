"use strict";
document.getElementById("home").addEventListener("click",e=>e.preventDefault());
const $=id=>document.getElementById(id),root=$("root"),DEV="开发试标",HOLD="独立留出";
const done=r=>["已提交","已确认"].includes(r.status);
const esc=x=>String(x??"").replace(/[&<>"']/g,s=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[s]));
const local=t=>t?new Date(t).toLocaleString("zh-CN",{hour12:false}):"—";
const duration=n=>Math.floor(n/60)+" 分 "+n%60+" 秒";
const token=document.querySelector("meta[name=local-token]").content;
const download=(kind,team=DEV)=>"/annotation/export?"+new URLSearchParams({kind,team});
let data,task,queue=[],tab=DEV,timer,auto,busy=false,dirty=false,saving=null,changes=0,span={},readOnly=false;
let tick=0,last=0,elapsed=0,selected=null;
function msg(t){clearTimeout(timer);$("toast").textContent=t;$("toast").hidden=false;timer=setTimeout(()=>$("toast").hidden=true,4000)}
async function api(url,body){
 const res=await fetch("/annotation/"+url,body?{method:"POST",headers:{"Content-Type":"application/json","X-Local-Token":token},body:JSON.stringify({...body,spec:data.spec.version})}:{});
 const value=await res.json();
 if(!res.ok)throw Error(value.error||"读取失败，请刷新。");
 return value;
}
function modal(title,html){
 $("dialogTitle").textContent=title;$("dialogBody").innerHTML=html;
 $("dialog").showModal();$("dialog").scrollTop=0;
}
$("close").onclick=()=>$("dialog").close();
$("manual").onclick=()=>{
 const s=data.spec;
 modal("分类规范 v"+s.version,`<a class="btn" href="${download("guide")}">下载完整规范</a>
 <p class="info">以下均为教学示例。先看用户目标，再定位有证据支持的最早异常环节。</p>
 ${Object.entries(s.dims).map(([k,t])=>`<details><summary>${t}（${s.rules[k].length}）</summary>
 ${s.rules[k].map(([n,d,b,y,x])=>`<h3>${n}</h3><p>${d}${b}</p><p class="muted">正例「${y}」　反例「${x}」</p>`).join("")}</details>`).join("")}
 <details><summary>用户需求与证据（6）</summary>${s.detail.map(([k,d,b,y,x])=>"<h3>"+k+"</h3><p>"+d+b+"</p><p>正例「"+y+"」　反例「"+x+"」</p>").join("")}</details>
 <h3>证据、多问题与阶段规则</h3>${s.guide.map(x=>"<p>"+x+"</p>").join("")}`);
};
const available=group=>data.groups[group].rows.filter(r=>r.status!=="已隔离");
function actions(team){
 modal(team+"导出",`<p>结果和标准评测文件只含已提交或已确认的有效记录。模型输入仅含内部编号、标题及清洗正文。</p>
 ${Object.entries({csv:"结果 CSV",xlsx:"结果 Excel",reference:"标准评测 JSON",input:"模型输入 JSON",pending:"复核与隔离 CSV",quality:"质量报告",guide:"分类规范"}).map(([k,t])=>`<a class="btn" href="${download(k,team)}">${t}</a>`).join("")}`);
}
function stage(team){
 const g=data.groups[team],dev=team===DEV,closed=data.plan.used_at||dev&&data.plan.frozen_at;
 const state=g.locked?"已锁定":closed?"已封存":dev?"可试标":"已开放";
 const excluded=g.states["已隔离"]||0,n=g.total-excluded,ready=g.done===n&&n>0;
 return `<section class="stage ${!closed&&!g.locked?"open":""}"><h2>${team}<span class="tag ${!closed&&!g.locked?"good":""}">${state}</span></h2>
 <p class="muted">${dev?"用这组反馈校准分类边界，完成复核后冻结规范。":"仅用于正式盲标，不参与示例选择或提示词调整。"}</p>
 <div class="bar"><div><strong>${g.done}</strong> / ${n} 条完成</div><small>已隔离 ${excluded} 条</small></div>
 <div class="track"><i style="width:${n?100*g.done/n:0}%"></i></div>
 <div class="bar"><div class="actions"><button class="primary" data-begin="${team}" ${g.locked||!n?"disabled":""}>${g.locked?"冻结规范后开放":closed||ready?"查阅记录":g.done||g.states["草稿"]?"继续标注":"开始标注"}</button>
 <button data-export="${team}" ${g.locked?"disabled":""}>导出</button></div>
 ${closed?`<small>${dev?"规范已冻结":"留出已使用"}</small>`:g.locked?"":`<button id="${dev?"freeze":"used"}" ${ready?"":"disabled"}>${dev?"冻结规范":"登记结果已查看"}</button>`}</div></section>`;
}
function home(){
 task=null;queue=[];clearTimeout(auto);history.replaceState(null,"",location.pathname);
 const groups=Object.values(data.groups),all=groups.flatMap(g=>g.rows);
 const stat=[["已完成",all.filter(done).length],...["草稿","待复核","已跳过"].map(t=>[t,all.filter(r=>r.status===t).length]),["累计操作",duration(groups.reduce((a,g)=>a+g.seconds,0))]];
 root.className="dashboard";
 root.innerHTML=`<div class="bar"><h1>标注任务</h1><span class="tag good">盲标模式　规范 v${data.spec.version}</span></div>
 <p class="lead muted">${esc(data.plan.dataset)}　共 ${groups.reduce((a,g)=>a+g.total,0)} 条候选　${data.plan.used_at?"留出结果已查看，后续调优需另建评测集":data.plan.frozen_at?"规范已冻结，开发试标只读":"开发阶段，独立留出内容已隐藏"}</p>
 <div class="stages">${stage(DEV)}${stage(HOLD)}</div>
 <div class="metrics">${stat.map(([k,v])=>`<div><small>${k}</small><b>${v}</b></div>`).join("")}</div>
 ${Object.entries(data.groups).map(([t,g])=>g.warnings.map(w=>`<p class="warning">${t}　${esc(w)}</p>`).join("")).join("")}
 <div class="panel"><div class="tabs">${[DEV,HOLD,"待复核","已完成","已隔离"].map(t=>`<button data-tab="${t}" class="${tab===t?"active":""}">${t}</button>`).join("")}</div><div id="table" class="tableArea"></div></div>
 <p class="muted lead">原有 30 条内置样本独立保留。累计时长仅估算页面前台活动时间。</p>`;
 root.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>{tab=b.dataset.tab;home()});
 root.querySelectorAll("[data-begin]").forEach(b=>b.onclick=()=>{
   tab=b.dataset.begin;
   const a=available(tab);
   openTask(a.find(r=>["草稿","未开始"].includes(r.status))||a.find(r=>!done(r))||a[0],a);
 });
 root.querySelectorAll("[data-export]").forEach(b=>b.onclick=()=>actions(b.dataset.export));
 for(const name of ["freeze","used"])if($(name))$(name).onclick=async()=>{
  if(!confirm(name==="freeze"?"冻结后开发组只读，并打开独立留出。确认已完成规范校准及近重复检查？":"仅在正式评测结果确已查看后登记。此操作会封存留出，后续调优需要另建独立评测集。确认登记？"))return;
  try{await api("save",{action:name,confirm:true});tab=HOLD;await loadHome()}catch(e){msg(e.message)}
 };
 const rows=tab===DEV||tab===HOLD?data.groups[tab].rows:all.filter(r=>tab==="已完成"?done(r):r.status===tab);
 $("table").innerHTML=rows.length?`<table><thead><tr><th>内部编号</th><th>分组</th><th>产品</th><th>语言</th><th>状态</th><th>最近保存</th><th>操作</th></tr></thead><tbody>
 ${rows.map(r=>`<tr><td>#${r.id}</td><td>${r.team}</td><td>${esc(r.product)}</td><td>${esc(r.language)}</td><td><span class="tag ${done(r)?"good":r.status==="待复核"?"warn":""}">${r.status}</span></td><td>${local(r.created)}</td>
 <td>${r.status==="已隔离"?esc(r.reason):`<button class="link" data-id="${r.id}">${done(r)?"查看记录":r.status==="待复核"?"复核":"进入标注"} →</button>`}</td></tr>`).join("")}</tbody></table>`:
 `<div class="empty">${tab===HOLD&&data.groups[HOLD].locked?"留出队列已锁定。完成开发试标并冻结规范后开放。":"此队列暂无任务"}</div>`;
 root.querySelectorAll("[data-id]").forEach(b=>b.onclick=()=>{
   const r=rows.find(x=>x.id===+b.dataset.id);
   openTask(r,rows.filter(x=>x.team===r.team&&x.status!=="已隔离"));
 });
 window.scrollTo(0,0);
}
async function loadHome(resume=false){
 data=await api("home");
 $("operator").textContent="标注员 "+data.actor;
 const id=resume?Number(location.hash.slice(1)):0;
 for(const team of [DEV,HOLD]){
  const a=available(team),r=a.find(x=>x.id===id);
  if(r){tab=team;return openTask(r,a)}
 }
 home();
}
const storeKey=()=>"blind-"+location.host+"-"+data.spec.version+"-"+task.id;
function values(){return {...Object.fromEntries(new FormData($("form"))),...span}}
setInterval(()=>{
 const t=Date.now();
 if(task&&!readOnly&&!document.hidden&&last&&t-last<60000)elapsed+=Math.min(t-tick,3000);
 tick=t;
},1000);
for(const name of ["keydown","pointerdown","wheel","input","touchstart"])document.addEventListener(name,()=>last=Date.now(),{passive:true});
function changed(){
 if(readOnly)return;
 dirty=true;changes++;
 sessionStorage.setItem(storeKey(),JSON.stringify({rev:task.rev,v:values()}));
 $("saved").textContent="待保存";
 clearTimeout(auto);auto=setTimeout(()=>save("draft"),1100);
}
async function save(action,extra={}){
 if(saving){await saving;if(action==="draft"&&!dirty)return true}
 if(readOnly||!task)return true;
 clearTimeout(auto);
 const seq=changes,delta=Math.floor(elapsed/1000),id=task.id;
 const body={action,id,rev:task.rev,team:task.team,values:values(),elapsed:delta,...extra};
 $("notice").textContent="";$("saved").textContent="保存中…";
 saving=api("save",body).then(r=>{
   if(action!=="block"){
    Object.assign(task,r);
    queue.find(x=>x.id===id).status=r.status;
    $("saved").textContent=r.status+" · 已保存";$("history").textContent="修改历史 ("+r.rev+")";
   }
   elapsed=Math.max(0,elapsed-delta*1000);
   dirty=seq!==changes;
   if(!dirty)sessionStorage.removeItem(storeKey());
   else {sessionStorage.setItem(storeKey(),JSON.stringify({rev:task.rev,v:values()}));$("saved").textContent="待保存"}
   return true;
 }).catch(e=>{$("notice").textContent=e.message;$("saved").textContent="未保存";return false});
 const ok=await saving;saving=null;return ok;
}
document.querySelector(".site").addEventListener("click",async e=>{
 const a=e.target.closest("a");
 if(!a||a.id==="home"||(!dirty&&!saving))return;
 e.preventDefault();
 if(saving&&!await saving)return;
 if(dirty&&!await save("draft"))return;
 location.assign(a.href);
});
async function move(target){
 if(busy)return;
 busy=true;
 try{
  if(saving&&!await saving)return;
  if(dirty&&!await save("draft"))return;
  if(target)await openTask(target,queue);else await loadHome();
 }catch(e){msg(e.message)}finally{busy=false}
}
$("home").onclick=()=>move();
function pick(k,title,choices,v){
 return `<div><label for="${k}">${title}</label><select id="${k}" name="${k}"><option value="">请选择</option>${choices.map(x=>`<option ${v[k]===x?"selected":""}>${esc(x)}</option>`).join("")}</select></div>`;
}
function noteField(k,t,placeholder,v){
 return `<div><label for="${k}">${t}</label><textarea name="${k}" id="${k}" rows="2" maxlength="${k==="notes"?2000:500}" placeholder="${placeholder}">${esc(v[k])}</textarea></div>`;
}
function warnings(){
 const v=values(),a=[];
 if(v.severity.startsWith("S0")&&v.workaround!=="明确没有")a.push("S0 需确认没有可行替代路径");
 if(["使用咨询","新增功能需求"].includes(v.kind)&&/^S[01]/.test(v.severity))a.push("严重影响需要实际损害证据");
 if(v.uncertain==="是")a.push("请记录原因并转待复核");
 $("alerts").textContent=a.join("。");$("alerts").hidden=!a.length;
}
function selection(){
 const s=window.getSelection();if(!task||!s.rangeCount||s.isCollapsed)return;
 const range=s.getRangeAt(0);
 for(const id of ["cleanText","rawText"]){
  const node=$(id);
  if(!node.contains(range.commonAncestorContainer))continue;
  const text=range.toString(),raw=task.original;
  const pre=range.cloneRange();pre.selectNodeContents(node);pre.setEnd(range.startContainer,range.startOffset);
  const at=id==="rawText"?pre.toString().length:raw.indexOf(text);
  selected=null;
  if(!text.trim()||[...text].length>2000||at<0||raw.slice(at,at+text.length)!==text||
      id==="cleanText"&&raw.indexOf(text,at+1)!==-1){
   $("selectHint").textContent="选段有歧义、超长或不连续，请展开脱敏原文重选。";return
  }
  const start=[...raw.slice(0,at)].length;
  selected={quote:text,start,end:start+[...text].length};$("selectHint").textContent="已选 "+[...text].length+" 字符";
 }
}
function quote(){
 $("quote").textContent=span.quote||"";
 $("position").textContent=span.quote?`字符 ${span.start}–${span.end}`:"";
}
function locate(){
 const word=$("keyword").value.trim().toLowerCase(),node=$("cleanText");
 if(node.dataset.word!==word){
  node.dataset.word=word;node.dataset.at="-1";
  node.replaceChildren();let at=0;
  if(word){
   const re=new RegExp(word.replace(/[.*+?^${}()|[\]\\]/g,"\\$&"),"giu");
   for(const match of task.text.matchAll(re)){
    node.append(task.text.slice(at,match.index));
    const mark=document.createElement("mark");mark.textContent=match[0];node.append(mark);at=match.index+match[0].length;
   }
  }
  node.append(task.text.slice(at));
 }
 const hits=node.querySelectorAll("mark");
 if(!hits.length){$("matches").textContent=word?"未找到":"";return}
 const i=(Number(node.dataset.at)+1)%hits.length;node.dataset.at=String(i);
 node.querySelector(".hit")?.classList.remove("hit");
 hits[i].classList.add("hit");hits[i].scrollIntoView({block:"center"});
 $("matches").textContent=(i+1)+"/"+hits.length;
}
async function finish(action,extra={}){
 if(busy||readOnly)return;
 if(action==="draft"&&!dirty&&done(task))return msg("记录已提交，无待保存的改动。");
 if(action==="submit"&&task.status==="待复核")action="confirm";
 if(["submit","confirm"].includes(action)&&!$("alerts").hidden&&$("uncertain").value!=="是"){
  if(!confirm($("alerts").textContent+"。仍确认提交？"))return;
  extra.ack=true;
 }
 busy=true;$("fields").inert=true;
 try{
  if(!await save(action,extra))return;
  if(action==="draft"){msg("草稿已保存");return}
  const i=queue.findIndex(x=>x.id===task.id);
  const next=[...queue.slice(i+1),...queue.slice(0,i)].find(r=>!done(r)&&r.status!=="待复核"&&r.status!=="已跳过");
  if(action==="block"||!next){await loadHome();msg("已保存，请在任务页检查进度。")}
  else await openTask(next,queue);
 }finally{busy=false;if($("fields"))$("fields").inert=false}
}
async function openTask(r,list){
 try{
  const d=await api("item?id="+r.id);
  task=d;queue=list;
  const index=queue.findIndex(x=>x.id===r.id),s=data.spec;
  clearTimeout(auto);dirty=false;selected=null;elapsed=0;last=tick=Date.now();
  readOnly=Boolean(data.plan.used_at||task.team===DEV&&data.plan.frozen_at);
  const pending=JSON.parse(sessionStorage.getItem(storeKey())||"null");
  const recovered=!readOnly&&pending&&pending.rev===task.rev;
  const v=recovered?pending.v:d.history[0]?.payload||{};
  span=v.quote?{quote:v.quote,start:v.start,end:v.end}:{};
  history.replaceState(null,"","#"+r.id);
  root.className="reader";
  root.innerHTML=`<div class="bar"><div class="actions"><button id="return">← 任务首页</button><b>${d.team}　${index+1} / ${queue.length}</b><span class="tag good">盲标模式</span></div>
   <div class="actions"><small>规范 v${s.version}</small><button id="prev" ${index?"":"disabled"}>上一条</button><button id="next" ${index+1<queue.length?"":"disabled"}>下一条</button></div></div>
   <div class="split"><article class="panel read"><div class="readHead"><div class="line"><b>${esc(d.product)}　#${d.id}</b><small>${esc(d.language)}　${[...d.text].length} 字符</small></div>
   <h2>${esc(d.title)}</h2><div class="tools"><input id="keyword" aria-label="正文关键词" placeholder="查找正文关键词"><button id="find">定位下一处</button><small id="matches"></small>
   <button id="large">放大行距与文字</button><button id="expand">查看原文</button></div></div>
   <div id="reading" class="scroll"><div class="copy" id="cleanText"></div>
   <details id="raw"><summary>脱敏原文</summary><div class="copy" id="rawText"></div></details></div>
   <div class="readFoot line"><small id="selectHint">拖选正文或脱敏原文中的连续片段</small><button id="cite" ${readOnly?"disabled":""}>引用选段</button></div></article>
   <form class="panel write" id="form"><div class="formHead line"><h2>人工判断</h2><small id="saved">${readOnly?"已封存 · 只读":d.status}</small><button type="button" id="history">修改历史 (${d.rev})</button></div>
   <div id="fields" class="scroll"><section class="pairs">${Object.entries(s.dims).map(([k,t])=>pick(k,t,s.rules[k].map(x=>x[0]),v)).join("")}</section>
   <section class="brief">${noteField("summary","核心问题摘要","用户做了什么，发生了什么",v)}${noteField("expected","用户期望","目标结果，未说明可如实填写",v)}</section>
   <section><div class="line"><label>原文证据</label><small id="position"></small><button class="link" type="button" id="clear">清除</button></div><div id="quote"></div></section>
   <section class="flagRow">${Object.entries(s.flags).map(([k,t])=>pick(k,t,s.options[k],v)).join("")}</section>
   <section>${noteField("notes","备注与不确定原因","多问题请记录次问题，待复核请写明原因",v)}</section>
   <div class="warning" id="alerts" hidden></div><button id="isolate" type="button" class="link">报告跨组近重复</button>
   <p id="keys">Ctrl + S 保存　Ctrl + Enter 提交　Alt + ← / → 切换　Alt + E 引用</p></div>
   <div id="notice" role="alert"></div>
   ${readOnly?"":`<div class="writeFoot actions"><button type="button" id="draft">保存草稿</button><button type="button" id="skip" ${done(d)||d.status==="待复核"?"disabled":""}>暂时跳过</button><button type="button" id="review">待复核</button><button class="primary" type="submit" id="submit">${d.status==="待复核"?"复核确认":"提交并下一条"}</button></div>`}</form></div>`;
  $("cleanText").textContent=d.text;$("rawText").textContent=d.original;quote();
  $("return").onclick=()=>move();$("prev").onclick=()=>move(queue[index-1]);$("next").onclick=()=>move(queue[index+1]);
  $("find").onclick=locate;$("keyword").onkeydown=e=>{if(e.key==="Enter")locate()};
  $("large").onclick=()=>{$("large").textContent=$("reading").classList.toggle("big")?"恢复字号":"放大行距与文字"};
  $("expand").onclick=()=>{$("raw").open=!$("raw").open;if($("raw").open)$("raw").scrollIntoView({block:"start"});else $("reading").scrollTop=0};
  $("raw").ontoggle=()=>$("expand").textContent=$("raw").open?"收起原文":"查看原文";
  $("history").onclick=async()=>{
    const h=(await api("item?id="+d.id)).history;
    modal("修改历史",h.map(x=>`<details><summary>第 ${x.rev} 版　${x.status}　${local(x.created)}</summary>
     <p>${x.actor}　规范 ${x.spec}　累计 ${duration(x.seconds)}</p><div class="record">${Object.entries({...s.dims,summary:"摘要",expected:"期望",quote:"证据",...s.flags,notes:"备注"}).map(([k,t])=>t+"　"+esc(x.payload[k]||"—")).join("\n")}</div></details>`).join("")||"还没有保存记录。");
  };
  $("form").onsubmit=e=>{e.preventDefault();finish("submit")};
  if(readOnly){$("fields").querySelectorAll("button,select,textarea").forEach(el=>el.disabled=true);return}
  $("cite").onclick=()=>{if(!selected)return msg("请先选择能与脱敏原文匹配的连续片段。");span=selected;quote();changed();msg("已引用原文")};
  $("clear").onclick=()=>{span={};selected=null;quote();changed()};
  $("form").oninput=()=>{changed();warnings()};
  for(const k of ["draft","skip","review"])$(k).onclick=()=>finish(k);
  $("isolate").onclick=()=>{
    const reason=prompt("仅隔离已确认的跨组重复。请填写判定依据，存疑时请改用待复核。");
    if(!reason?.trim())return;
    const paired=prompt("另一组关联工单的内部编号。未知时留空，仅隔离本条。","");
    if(paired!==null&&confirm("隔离后不再进入有效评测，原始数据与修改历史仍保留。确认？"))finish("block",{reason,paired});
  };
  warnings();
  if(recovered){changed();msg("已恢复刷新前尚未保存的编辑")}
  window.scrollTo(0,0);
 }catch(e){msg(e.message)}
}
document.addEventListener("selectionchange",selection);
document.addEventListener("visibilitychange",()=>{
 if(document.hidden&&task&&dirty&&!saving&&!busy)save("draft");
});
document.addEventListener("keydown",e=>{
 if(!task||$("dialog").open||busy)return;
 const k=e.key.toLowerCase(),id=e.altKey?({arrowleft:"prev",arrowright:"next",e:"cite"})[k]:
  e.ctrlKey||e.metaKey?({s:"draft",enter:"submit"})[k]:null;
 if(id){e.preventDefault();$(id)?.click()}
});
loadHome(true).catch(e=>root.textContent=e.message);
