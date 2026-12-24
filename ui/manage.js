"use strict";
const fields={external_id:"工单编号",feedback_text:"反馈内容",source:"来源",feedback_date:"反馈日期",product:"产品",title:"标题",source_url:"原始链接"};
const filters={product:"",state:"",language:"",cohort:"",dataset:"",q:"",source:"",start:"",end:"",status:"",batch:"",split:"",size:10,page:1};
let managed, view="list", generation=0;
const dateLocal=t=>t?new Date(t.replace(" ","T")+"Z").toLocaleString("sv-SE").slice(0,16):"暂无";
const pct=(a,n)=>n?(100*a/n).toFixed(1)+"%":"—";
const codeId=x=>x.external_id||`内部 ${x.issue_id}`;
const outcomes={total:"原始行数",success:"成功导入",skipped:"重复跳过",conflicts:"冲突待核实",invalid:"无效",candidates:"内容重复候选"};
function selectBox(key,label,values,selected=filters[key]){
 return `<select id="f-${key}" name="${key}" aria-label="${label}">${values.map(([v,t])=>`<option value="${esc(v)}" ${String(selected)===String(v)?"selected":""}>${esc(t)}</option>`).join("")}</select>`;
}
const choices=(key,label,list)=>selectBox(key,label,[["",label],...list.map(x=>[x,x])]);
const metric=(label,value)=>`<div><small>${esc(label)}</small><strong>${esc(value)}</strong></div>`;
const counters=c=>`<div class="metrics compact">${Object.entries(outcomes).map(([k,v])=>metric(v,c[k])).join("")}</div>`;
async function request(url,opts){
 const res=await fetch(url,opts);
 const out=await res.json();
 if(!res.ok)throw Object.assign(Error(out.error||"操作失败，请重试。"),{sheets:out.sheets});
 return out;
}
function popup(title,body,actions="",wide=false){
 const m=$("modal");
 m.className=wide?"wide":"";
 m.innerHTML=`<div class="dialogHead"><h2 id="dialogTitle">${esc(title)}</h2><button id="dismiss" aria-label="关闭">×</button></div><div class="dialogBody">${body}</div>${actions?`<div class="dialogFoot">${actions}</div>`:""}`;
 $("dismiss").onclick=()=>m.close();
 if(!m.open)m.showModal();
 m.querySelector(".dialogBody").scrollTop=0;
}
function inspectRow(r){
 const demo=r.split==="演示",link=r.source?`<a target="_blank" rel="noreferrer" href="${esc(r.source)}">查看原始链接 ↗</a>`:"未提供链接";
 const v=r.model_info;
 const analysis=r.classification?`<p class="info">${esc(r.classification)} ${v?.run?" · 实验 #"+v.run:""} ${v?.reused_from?" · 复用 #"+v.reused_from:""}<br>${v?[v.kind,v.module,v.mood,v.severity,v.uncertain==="是"?"待复核":""].filter(Boolean).map(esc).join(" · "):"请先在实验页确认接触"}<br>${esc(v?.quote||"")}<br>${esc(v?.reason||"")}</p>`:"";
 popup("反馈详情",`<h3>${esc(r.title||codeId(r))}</h3><div class="meta">${esc(r.channel)} · ${esc(r.product||"产品未知")} · ${esc(r.opened_date||"日期未知")} · ${r.split}</div>
 ${r.repo?`<div class="publicMeta">${esc(r.repo)} #${esc(r.external_id)} · ${esc(r.language)} · ${r.issue_state==="open"?"Open":"Closed"} · ${esc(r.dataset)}<br>创建 ${esc(r.created_utc)}　更新 ${esc(r.updated_utc)}<br>采集 ${esc(r.collected_utc)}　${r.is_long?"长文本":r.is_short?"简短反馈":""} ${r.redacted?"已执行脱敏":""}</div>`:""}
 ${analysis}<p class="fullText">${esc(r.summary)}</p>${r.candidate?'<p class="warning">内容重复候选，已保留独立工单。</p>':""}
 <p class="meta">内部编号 ${r.issue_id}　${r.batch_id?`批次 #${r.batch_id} · 第 ${r.original_line} 行`:"内置样本"}　${link}</p>
 <details><summary>${r.repo?"查看脱敏原文":"查看原文"}</summary><p class="fullText">${esc(r.raw_text)}</p></details>`,
 `<button id="openLabel" class="primary">${demo?"查看演示":r.stage?"查看标注":"去标注"}</button>`);
 $("openLabel").onclick=async()=>{
  try{
   data=await request("/state");group=r.split;idx=items(group).findIndex(x=>x.issue_id===r.issue_id);
   if(idx<0)throw Error("未找到工单，请刷新。");
   $("modal").close();tab=0;render();
  }catch(e){toast(e.message)}
 };
}
function filterBar(d){
 return `<form id="filters"><input name="q" aria-label="关键词" placeholder="搜索内容、工单编号或产品" value="${esc(filters.q)}" maxlength="150">
 ${selectBox("source","全部来源",[["","全部来源"],...d.sources.map(x=>[x.channel,x.channel])])}
 ${choices("split","全部数据集",["业务","演示","试标","留出"])}
 ${choices("status","标注状态",["待标注","已标注","演示"])}
 ${selectBox("batch","全部批次",[["","全部批次"],...d.batches.map(x=>[x.id,`#${x.id} ${x.filename}`])])}
 <div class="daterange"><input type="date" name="start" aria-label="开始日期" value="${filters.start}"><span>至</span><input type="date" name="end" aria-label="结束日期" value="${filters.end}"></div>
 <div class="publicFilters">
 ${choices("product","全部产品",d.products)}
 ${selectBox("state","Issue 状态",[["","Issue 状态"],["open","Open"],["closed","Closed"]])}
 ${choices("language","全部语言",[...new Set(d.public.map(x=>x.language))])}
 ${choices("cohort","候选分组",["开发试标","独立留出"])}
 ${choices("dataset","全部版本",[...new Set(d.public.map(x=>x.dataset))])}</div>
 <button class="primary">查询</button><button type="button" id="reset">重置</button></form>`;
}
function listBody(d){
 const pageCount=Math.max(1,Math.ceil(d.total/filters.size));
 const rows=d.rows.map((r,i)=>r.protected?["已保护",esc(r.product),"—","独立留出内容仅在冻结后的盲标工作台开放",esc(r.language),"保护中","#"+r.batch_id,'<a href="/annotate">盲标</a>']:[
  `<button class="textLink clipped" data-detail="${i}" title="${esc(codeId(r))}">${esc(codeId(r))}</button>`,
  `<span class="clipped" title="${esc(r.channel)}">${esc(r.repo?r.product:r.channel)}</span>`,esc(r.opened_date||"—"),
  `<button class="cellText" data-detail="${i}" title="${esc(r.summary.slice(0,180))}">${r.candidate?'<span class="flag">内容相同</span>':""}${esc(r.repo?r.title:r.summary)}</button>`,
  `<span class="dataset ${r.split==="业务"?"biz":""}">${r.repo?esc(r.language):r.split}</span>`,
  r.classification?esc(r.classification)+(r.model_info?.uncertain==="是"?" · 待复核":""):r.split==="演示"?"不参与":`<span class="stateDot ${r.stage?"checked":""}">${r.stage?"已标注":"待标注"}</span>`,
  r.batch_id?`<button class="textLink" data-history="${r.batch_id}">#${r.batch_id}</button>`:"内置",
  `<button class="textLink" data-detail="${i}">详情</button>`]);
 return filterBar(d)+(rows.length?`<div class="gridList">${table(["工单编号","来源 / 产品","反馈日期","反馈标题或内容","分组 / 语言","标注状态","导入批次","操作"],rows)}</div>`:
 `<p class="empty">${d.overview.total?"未找到符合条件的反馈，请修改条件或重置筛选。":"暂无反馈，请先导入文件。"}</p>`)+
 `<div class="pager"><span>共 ${d.total} 条</span>${selectBox("size","每页条数",[10,20,50].map(n=>[n,`${n} 条 / 页`]))}
 <button id="prev" ${d.page===1?"disabled":""}>上一页</button>${d.page} / ${pageCount}<button id="nextPage" ${d.page>=pageCount?"disabled":""}>下一页</button></div>`;
}
function dist(title,obj,base,unit="条"){
 const entries=Object.entries(obj);
 return `<section><h3>${title}</h3>${entries.length?entries.map(([key,n])=>`<div class="dist"><span>${esc(key)}</span><i><b style="width:${base?100*n/base:0}%"></b></i><span>${n} ${unit} · ${pct(n,base)}</span></div>`).join(""):'<p class="meta">暂无数据</p>'}</section>`;
}
function quality(c,q){
 return `${counters(c)}<p class="summaryLine">有效记录比例 <b>${pct(c.total-c.invalid,c.total)}</b>　 重复导入比例 <b>${pct(c.skipped,c.total)}</b>　 成功入库比例 <b>${pct(c.success,c.total)}</b></p>
 <div class="qualityGrid">${dist("关键字段缺失率",Object.fromEntries(Object.entries(q.missing).map(([k,n])=>[fields[k],n])),c.total)}
 ${dist("成功导入的来源分布",q.sources,c.success)}${dist("异常与提示",q.reasons,c.total,"行")}</div>
 <p class="meta">有效率为非无效行数除以原始行数，包含重复和冲突。重复率、入库率、缺失率及各原因占比均以原始行数为分母。来源占比以成功行数为分母。每行可有多个提示。内容重复候选已计入成功数。</p>`;
}
function historyBody(d){
 return `<div class="history"><h3>导入历史</h3>${d.batches.length?table(["批次","文件名","导入时间","原始","成功","重复","冲突","无效","候选","状态","操作"],d.batches.map(b=>[
 `#${b.id}`,esc(b.filename),dateLocal(b.created_at),b.total,b.success,b.skipped,b.conflicts,b.invalid,b.candidates,b.status,
 `<button class="textLink" data-history="${b.id}">质量报告</button>`])):'<p class="empty">暂无导入批次。确认导入后可在这里查看报告。</p>'}
 ${dist("全部反馈的来源分布",Object.fromEntries(d.sources.map(x=>[x.channel,x.n])),d.overview.total)}
 <p class="meta">按已入库工单计数，包含内置样本。点击批次的质量报告查看字段缺失率与异常原因。</p></div>`;
}
async function openReport(id){
 const b=managed.batches.find(x=>x.id===Number(id));
 try{
  const {quality:q,issues}=await request("/report?batch="+id);
  popup(`批次 #${id} · ${b.status}`,`<p class="meta">${esc(b.filename)}　${esc(b.sheet)}　${dateLocal(b.created_at)}</p>`+quality(b,q)+
  (issues.length?`<h3>逐行记录</h3>${table(["原文件行号","结果","具体原因"],issues.map(x=>[x.line,x.outcome,esc(x.reason)]))}`:'<p class="empty">无异常记录</p>'),
  `<a class="btn" href="/exceptions.csv?batch=${id}">导出异常 CSV</a><button class="primary" id="viewBatch">查看本批反馈</button>`,true);
  $("viewBatch").onclick=()=>{$("modal").close();resetFilters();filters.batch=id;view="list";managePage()};
 }catch(e){toast(e.message)}
}
function resetFilters(){
 for(const key of Object.keys(filters))if(!["size","page"].includes(key))filters[key]="";
 filters.page=1;
}
async function managePage(){
 const sequence=++generation;
 $("toast").hidden=true;
 el.setAttribute("aria-busy","true");
 if(!$("filters"))el.innerHTML='<p class="empty">正在读取反馈…</p>';
 try{
  const d=await request("/manage?"+new URLSearchParams(filters));
  if(sequence!==generation||tab!==-1)return;
  managed=d;filters.page=d.page;
  const a=d.overview, recent=d.batches[0];
  el.innerHTML=`<div class="row intro"><div><h1>数据管理</h1></div><div class="row"><button id="templates">下载模板</button><button id="addFeedback" class="primary">＋ 导入反馈</button></div></div>
  <div class="metrics">${metric("反馈总量",a.total)}${metric("业务反馈",a.business)}${metric("已标注",a.marked)}${metric("待标注",a.pending)}${metric("导入批次",d.batches.length)}${metric("最近导入",dateLocal(recent?.created_at))}</div>
  <section class="dataPanel"><div class="tabs"><button id="showList" class="${view==="list"?"active":""}">反馈列表</button><button id="showSamples" class="${view==="samples"?"active":""}">评测候选</button><button id="showHistory" class="${view==="history"?"active":""}">导入历史与质量</button><small>按工单计数，演示样本不参与标注</small></div>
  ${view==="list"?listBody(d):view==="samples"?sampleBody(d):historyBody(d)}</section>`;
  $("templates").onclick=()=>popup("下载导入模板",'<p>首行为字段名。反馈内容必填，含前导零的工单编号请使用文本格式。</p>',templateLinks());
  $("addFeedback").onclick=startImport;
  $("showList").onclick=()=>{view="list";managePage()};
  $("showSamples").onclick=()=>{view="samples";managePage()};
  el.querySelectorAll("[data-cohort]").forEach(b=>b.onclick=()=>{resetFilters();filters.cohort=b.dataset.cohort;view="list";managePage()});
  $("showHistory").onclick=()=>{view="history";managePage()};
  el.querySelectorAll("[data-history]").forEach(b=>b.onclick=()=>openReport(b.dataset.history));
  if(view!=="list")return;
  el.querySelectorAll("[data-detail]").forEach(b=>b.onclick=()=>inspectRow(d.rows[b.dataset.detail]));
  $("filters").onsubmit=e=>{
   e.preventDefault();const obj=Object.fromEntries(new FormData(e.target));
   if(obj.start&&obj.end&&obj.start>obj.end){toast("开始日期不能晚于结束日期。");return}
   Object.assign(filters,obj,{page:1});managePage();
  };
  $("reset").onclick=()=>{resetFilters();managePage()};
  $("prev").onclick=()=>{filters.page--;managePage()};
  $("nextPage").onclick=()=>{filters.page++;managePage()};
  $("f-size").onchange=e=>{filters.size=Number(e.target.value);filters.page=1;managePage()};
 }catch(e){
  if(tab===-1&&sequence===generation){el.innerHTML=`<p class="empty">${esc(e.message)} <button id="retry">重试</button></p>`;$("retry").onclick=managePage}
 }finally{el.removeAttribute("aria-busy")}
}
function templateLinks(){
 return '<a class="btn" href="/template.csv">下载 CSV 模板</a><a class="btn" href="/template.xlsx">下载 Excel 模板</a>';
}
function startImport(){
 let file, parsed, sheet=0, mapping, retain=false, phase=0, submitting=false, finished=false;
 const modal=$("modal");
 const steps=()=>`<div class="steps">${["选择文件","匹配字段","预览与检查"].map((v,i)=>`<span class="${phase===i?"current":""}">${i+1}　${v}</span>`).join("")}</div>`;
 const sheetBox=()=>parsed?.sheets?.length?`<div class="sheetName">工作表 ${selectBox("sheet","工作表",parsed.sheets.map((s,i)=>[i,s]),sheet)}</div>`:"";
 function show(body,footer){
  popup("导入反馈",steps()+`<div id="message" role="alert" hidden></div>`+body,
   `<button id="cancelImport">取消导入</button>${footer}`,phase===2);
  $("cancelImport").onclick=()=>modal.close();
  if($("f-sheet"))$("f-sheet").onchange=e=>{sheet=Number(e.target.value);parseFile()};
 }
 modal.oncancel=e=>{if(submitting)e.preventDefault()};
 modal.onclose=()=>{
  ++stepRequest;modal.onclose=null;modal.oncancel=null;
  if(!finished)toast("已取消导入，未写入数据。");
 };
 function status(text,error=false){
  if(!$("message"))return;
  $("message").className=error?"warning":"meta";
  $("message").textContent=text;$("message").hidden=false;
  modal.querySelector(".dialogBody").scrollTop=0;
 }
 function upload(action,options){
  return request("/feedback/"+action,{method:"POST",body:file,headers:{
   "X-Local-Token":document.querySelector('meta[name=local-token]').content,
   "Content-Type":"application/octet-stream","X-Filename":encodeURIComponent(file.name),
   "X-Options":JSON.stringify({sheet,...options})}});
 }
 function choose(){
  ++stepRequest;phase=0;parsed=null;
  show(`<div class="uploadArea"><strong>选择 CSV 或 Excel 文件</strong>
   <input type="file" id="incoming" accept=".csv,.xlsx" aria-label="选择反馈文件">
   <p class="meta">最大 5 MiB，每批最多 5,000 条、64 列。支持 UTF-8、GB18030 和 .xlsx。</p></div>
   <div class="row">${templateLinks()}</div>`,"");
  $("incoming").onchange=e=>{
   file=e.target.files[0];if(!file)return;
   sheet=0;retain=false;
   if(!/\.(csv|xlsx)$/i.test(file.name)||!file.size||file.size>5242880){status("文件为空、格式不支持或超过 5 MiB。",true);return}
   parseFile();
  };
 }
 async function parseFile(){
  const req=++stepRequest;
  if($("preview"))$("preview").disabled=true;
  status("正在解析文件…");
  try{
   const result=await upload("parse",{});
   if(finished||!modal.open||req!==stepRequest)return;
   parsed=result;mapping=parsed.mapping;mapPage();
  }catch(e){
   if(finished||!modal.open||req!==stepRequest)return;
   if(e.sheets){parsed={sheets:e.sheets};phase=1;show(sheetBox(),'<button id="reselect">重选文件</button>');$("reselect").onclick=choose}
   status("解析失败。"+e.message,true);
  }
 }
 function mapPage(){
  ++stepRequest;phase=1;
  show(`<div class="row"><strong>${esc(file.name)} · ${parsed.total} 行</strong>${sheetBox()}</div>
   <div class="mapping">${Object.entries(fields).map(([k,v])=>`<label>${v}${k==="feedback_text"?" *":""}${selectBox(k,v,[["","不导入"],...parsed.headers.map((h,i)=>[i,`${i+1} · ${h||"未命名"}`])],mapping[k]??"")}</label>`).join("")}</div>
   <p class="meta">仅反馈内容必填。空来源记为未知来源，缺失的日期与产品留空。业务反馈不参与评测。</p>`,
   '<button id="reselect">重选文件</button><button class="primary" id="preview">预览并检查</button>');
  $("reselect").onclick=choose;
  $("preview").onclick=()=>{
   for(const k in fields){const value=$("f-"+k).value;mapping[k]=value===""?null:Number(value)}
   if(mapping.feedback_text===null){status("请指定反馈内容列。",true);return}
   preview();
  };
  if(!parsed.total)status("当前工作表只有表头，请选择其他工作表或文件。",true);
 }
 async function preview(){
  const req=++stepRequest;
  status("正在检查格式和重复记录…");
  try{
   const p=await upload("preview",{mapping,retain});
   if(finished||!modal.open||req!==stepRequest)return;
   phase=2;
   show(`<div class="row"><strong>${esc(file.name)}　${esc(parsed.sheets[sheet])}</strong><small>尚未写入数据库</small></div>
    ${counters(p.counts)}
    ${p.quality.uncertain?`<label class="warning"><input id="retain" type="checkbox" ${retain?"checked":""}> 有 ${p.quality.uncertain} 行缺少编号且仅来源和内容相同。默认跳过，勾选后按独立反馈保留。</label>`:""}
    <p class="meta">相同来源及编号的重复项会跳过，冲突项不会覆盖原记录。内容重复候选已包含在成功数中。</p>
    <h3>预览前 ${p.preview.length} 行</h3><div class="previewTable">${table(["行号","工单编号","来源","反馈内容","日期","产品","标题","原始链接","处理结果"],p.preview.map(r=>[r.line,esc(r.external_id||"—"),esc(r.source),`<div class="snippet">${esc(r.feedback_text)}</div>`,esc(r.feedback_date||"—"),esc(r.product),esc(r.title),esc(r.source_url),`${r.result}<small>${esc(r.notes.join("；"))}</small>`]))}</div>
    <details><summary>质量指标与逐行提示（${p.issues.length} 行）</summary>${quality(p.counts,p.quality)}
    ${p.issues.length?table(["行号","结果","原因"],p.issues.map(r=>[r.line,r.result,esc(r.notes.join("；"))])):""}</details>`,
    `<button id="remap">上一步</button><button id="confirmImport" class="primary">确认导入（${p.counts.success} 条）</button>`);
   $("remap").onclick=mapPage;
   if($("retain"))$("retain").onchange=e=>{retain=e.target.checked;$("confirmImport").disabled=true;preview()};
   $("confirmImport").onclick=async()=>{
    if(submitting)return;
    submitting=true;status("正在保存批次…");
    modal.querySelectorAll("button,input").forEach(x=>x.disabled=true);
    try{
     const {batch}=await upload("confirm",{mapping,retain,ticket:p.ticket});
     finished=true;modal.close();resetFilters();view="history";
     await managePage();await openReport(batch);
     data=await request("/state");
    }catch(e){
     if(finished){toast("批次已保存，请刷新查看。");return}
     status(e.message,true);modal.querySelectorAll("button,input").forEach(x=>x.disabled=false);
    }finally{submitting=false}
   };
  }catch(e){if(modal.open&&req===stepRequest)status(e.message,true)}
 }
 let stepRequest=0;
 choose();
}

function sampleBody(d){
 const all=d.public.filter(r=>r.cohort);
 if(!all.length)return '<p class="empty">暂无独立候选样本。现有试标与留出组不受影响。</p>';
 const count=(rows,group)=>rows.filter(x=>!group||x.cohort===group).reduce((a,x)=>a+x.n,0);
 const products=[...new Set(all.map(r=>r.product))];
 return `<div class="history"><div class="row"><h2>${esc(all[0].dataset)} · 候选清单</h2>
 <div class="row"><button data-cohort="开发试标">查看开发试标</button><button data-cohort="独立留出" class="primary">查看留出占位</button></div></div>
 <p class="meta">按产品、创建季度与主要语言分层抽取。请通过「人工盲标」完成候选任务。独立留出仅显示占位，原有评测组保持独立。</p>
 ${table(["产品","候选数量","开发试标","独立留出","中文","英文"],[...products,"合计"].map(p=>{
 const rows=all.filter(x=>p==="合计"||x.product===p);
 return [esc(p),count(rows),count(rows,"开发试标"),count(rows,"独立留出"),count(rows.filter(x=>x.language==="中文")),count(rows.filter(x=>x.language==="英文"))]
 }))}
 <h3>标注顺序</h3><p class="meta">先用开发试标组澄清边界，再冻结标注规则。独立留出组不用于改提示词。判断依据仅使用反馈文本，不以关闭状态、评论或 GitHub 标签代替人工判断。</p></div>`;
}
