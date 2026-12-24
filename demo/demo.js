"use strict";
const $=id=>document.getElementById(id), tabs=[...document.querySelectorAll("nav button")], all=snapshot.items;
const esc=x=>String(x).replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const unique=(rows,k)=>[...new Set(rows.map(r=>r[k]))];
let page=0;
function go(i){page=i;render();window.scrollTo(0,0)}
function table(head,rows){
 return '<div class="scroll"><table><thead><tr>'+head.map(x=>'<th>'+x+'</th>').join("")+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(x=>'<td>'+x+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';
}
function bars(rows,key,name){
 const groups=unique(rows,key).map(k=>[k,rows.filter(r=>r[key]===k).length]).sort((a,b)=>b[1]-a[1]);
 return '<article><h2>'+name+'</h2>'+groups.map(([k,n])=>`<button class="row" data-field="${key}" data-value="${esc(k)}"><span>${esc(k)}</span><i><em style="width:${100*n/groups[0][1]}%"></em></i><b>${n}</b></button>`).join("")+'</article>';
}
function issue(r){return `<button class="link" data-open="${all.indexOf(r)}">${esc(r.title)}</button>`}
function details(r){
 $("detail").innerHTML=`<small>${r.product} #${r.number} · ${r.day}</small><h2>${esc(r.title)}</h2>
 <p>${esc([r.kind,r.module,r.mood,r.severity].join(" · "))}</p><blockquote>${esc(r.quote)}</blockquote>
 <p>摘录来自公开工单，分类为 DeepSeek V2 预计算结果。需求影响来自${esc(r.origin)}，需复核。</p>
 <h2>关联需求 · ${r.score} 分（暂估）</h2><p>全量准入样本内有 ${r.freq} 条去重反馈，维度完整度 ${r.coverage}%。未知项按两端档位补齐，情景分数 ${r.low}–${r.high}。未估计真实研发成本。</p>
 <a href="${esc(r.url)}" target="_blank" rel="noreferrer">回查 GitHub 原始工单 ↗</a>`;
 document.querySelector("dialog").showModal();
}
function render(){
 tabs.forEach((b,i)=>b.className=i===page?"active":"");
 $("filters").hidden=page>=4;
 const query=$("query").value.trim().toLowerCase();
 const rows=all.filter(r=>["product","module"].every(k=>!$(k).value||r[k]===$(k).value)&&[r.title,r.quote,r.number,r.kind,r.module].join(" ").toLowerCase().includes(query));
 $("count").textContent=`展示样本 ${rows.length} / ${all.length}`;
 $("title").innerHTML=`<h1>${tabs[page].textContent}</h1><p>${page<4?"筛选仅作用于精选公开工单。点击问题可查看证据与评分依据。":"历史快照 · 无需密钥 · 不发起模型请求"}</p>`;
 const list='<article><h2>工单与分类</h2>'+table(["问题","产品 / 编号","业务模块","反馈类型","影响推断","日期"],rows.map(r=>[issue(r),r.product+" #"+r.number,esc(r.module),esc(r.kind),esc(r.severity),r.day]))+'</article>';
 let html="";
 if(page===0){
  html='<div class="numbers">'+[["公开工单",snapshot.public],["准入分析",snapshot.eligible],["已分类",snapshot.classified],["需求池",snapshot.needs]].map(([k,v])=>`<div class="kpi"><small>${k} · 全量</small><b>${v}</b></div>`).join("")+'</div>'+
  '<div class="grid">'+bars(rows,"product","产品分布 · 精选样本")+bars(rows,"module","问题模块 · 精选样本")+'</div>'+list;
 }else if(page===1)html=list;
 else if(page===2){
  html='<article><h2>建议先核实的高影响问题</h2><p>按工单影响 S0、S1 筛选，暂不推断影响用户规模。</p>'+ (rows.filter(r=>/^S[01]/.test(r.severity)).map(r=>issue(r)+'<blockquote>'+esc(r.quote)+'</blockquote>').join("")||"当前样本没有高影响工单。")+'</article>'+
  '<article><h2>关联信号</h2>'+ (rows.filter(r=>r.freq>1).map(r=>issue(r)+" · 关联 "+r.freq+" 条去重反馈<br>").join("")||"暂无重复出现的候选。")+'<p>同一组件可能存在不同根因，聚类只作为复核线索。</p></article>';
 }else if(page===3){
  html='<article><h2>工单对应的需求优先级</h2><p>频次 25%、影响 30%、证据 20%、新近性 15%、投入便利度 10%。未知项移除后归一化。相同需求可关联多张工单，仅比较已知维度相同的候选。</p>'+table(["工单","需求影响","去重频次","维度完整度","暂估分","补齐情景"],rows.slice().sort((a,b)=>b.coverage-a.coverage||b.score-a.score).map(r=>[issue(r),r.impact,r.freq,r.coverage+"%",r.score,r.low+" – "+r.high]))+'</article>';
 }else if(page===4){
  html='<article><h2>开发组 · DeepSeek Flash</h2><p>三版历史实验使用同批开发工单。费用按当时高峰价格与缓存用量估算，耗时包含重试。</p>'+table(["版本","校验通过","输入 Token","输出 Token","平均 ms","P95 ms","估费"],snapshot.experiments.map(e=>[e.version,e.ok+" / "+e.planned,e.inputs,e.outputs,e.mean,e.p95,"¥"+e.cost.toFixed(4)]))+
  '</article><article><h2>为什么选择 V2</h2><p>三版共同通过的工单中，V2 和 V3 的影响判断全部相同。V3 的引文重叠更多，但有一条反复引用标题，未通过正文校验。V2 适合作为本轮批量初筛版本。</p><p>尚无独立人工参考。协议通过率无法衡量分类准确率。</p></article>';
 }else html='<article><h2>产品洞察与改进建议</h2><p>从协作事件丢失、父子切块检索差异和文件解析兼容性三个场景，查看证据、优先级依据和验收条件。</p><a class="btn" href="report.html">阅读完整报告</a><a class="btn" download href="report.pdf">下载 PDF</a><a class="btn" download href="report.md">下载 Markdown</a></article>';
 $("view").innerHTML=page<4&&!rows.length?'<article>未找到匹配工单。请调整条件或重置。</article>':html;
}
for(const [key,title] of [["product","全部产品"],["module","全部模块"]]){
 $(key).add(new Option(title,""));unique(all,key).forEach(k=>$(key).add(new Option(k,k)));$(key).onchange=render;
}
$("query").oninput=render;
$("clear").onclick=()=>{for(const id of ["query","product","module"])$(id).value="";render()};
$("close").onclick=()=>document.querySelector("dialog").close();
$("view").onclick=e=>{const b=e.target.closest("button");if(!b)return;
 if(b.dataset.field){$(b.dataset.field).value=b.dataset.value;go(1)}
 else if(b.dataset.open!=null)details(all[+b.dataset.open]);
};
tabs.forEach((t,i)=>t.onclick=()=>go(i));
render();
