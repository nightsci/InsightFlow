"use strict";
const $=id=>document.getElementById(id), el=$("main");
const esc=v=>String(v==null?"":v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let data, tab=-1, group="试标", scope="试标", test="试标", idx=0, marks={}, dirty=false, busy=false, timer;
const items=s=>data.rows.filter(r=>s==="全部"?r.split!=="演示":r.split===s);
const marked=s=>items(s).filter(r=>r.stage);
const goNext=s=>Math.max(0,items(s).findIndex(r=>!r.stage));
const percent=n=>n==null?"—":(n*100).toFixed(1)+"%";
const displayId=r=>r.split==="业务"?(r.external_id||"内部 "+r.issue_id):r.issue_id;
const source=r=>r.split==="业务"?'<span class="mini">'+esc(r.channel)+' · '+esc(displayId(r))+'</span>'+(r.source?'<a class="mini" target="_blank" rel="noreferrer" href="'+esc(r.source)+'"> 查看原文 ↗</a>':''):'<a class="mini" target="_blank" rel="noreferrer" href="'+esc(r.source)+'">原帖 #'+r.issue_id+' ↗</a>';
const head=(a,b,c="")=>'<div class="row intro"><div><h1>'+a+'</h1><p class="sub">'+b+'</p></div>'+c+'</div>';
const picker=(lst,key,attr)=>'<div class="group">'+lst.map(x=>'<button data-'+attr+'="'+x+'" class="'+(x===key?'active':'')+'">'+x+(attr==="group"?' '+items(x).length:'')+'</button>').join("")+'</div>';
const cardStats=pairs=>'<div class="stats">'+pairs.map(p=>'<div><small>'+p[0]+'</small><b>'+p[1]+'</b></div>').join("")+'</div>';
const table=(names,body)=>'<div class="scroll"><table><thead><tr>'+names.map(n=>'<th>'+n+'</th>').join("")+'</tr></thead><tbody>'+body.map(row=>'<tr>'+row.map(v=>'<td>'+v+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';
function toast(t){clearTimeout(timer);$("toast").textContent=t;$("toast").hidden=false;timer=setTimeout(()=>$("toast").hidden=true,3300)}
function ok(){return !busy&&(!dirty||confirm("本页有未保存的修改，仍然离开吗？"))}
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=""}});
async function post(url,obj){
 if(busy)return false;
 busy=true;
 try{
  const res=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json","X-Local-Token":document.querySelector('meta[name=local-token]').content},body:JSON.stringify(obj)});
  const out=await res.json();if(!res.ok)throw Error(out.error||"保存失败");
  data=out.data;dirty=false;toast(out.msg);return true;
 }catch(e){toast("未保存。"+e.message);return false}finally{busy=false}
}
function linkButtons(attr,cb){el.querySelectorAll("[data-"+attr+"]").forEach(b=>b.onclick=()=>{if(ok()){cb(b.getAttribute("data-"+attr));render()}})}
function render(){
 dirty=false;
 Array.from($("nav").children).forEach((b,index)=>{const i=index-1;b.className=i===tab?"active":"";b.onclick=()=>{if(tab!==i&&ok()){tab=i;scope=group==="演示"?"试标":group;test=scope==="业务"?"试标":scope;render()}}});
 el.className=tab===-1?"wrap management":"wrap";
 if(tab===-1) managePage(); else [labelPage,sqlPage,evalPage,decisionPage][tab]();
 window.scrollTo(0,0);
}
function options(key,defs,value){
 return '<div class="opts" id="'+key+'">'+Object.keys(defs).map(k=>'<button type="button" class="'+(value===k?'selected':'')+'" aria-pressed="'+(value===k)+'" title="'+esc(defs[k])+'">'+k+'</button>').join("")+'</div><div class="hint" id="'+key+'Hint">'+esc(defs[value]||(key==='stage'?'选有证据支持的最早异常环节。':'按这一次操作的实际结果判断。'))+'</div>';
}
function labelPage(){
 if(group==="业务"&&!items(group).length){
  el.innerHTML=head("反馈标注","业务反馈独立保存，不参与模型评测。",picker(["演示","试标","留出","业务"],group,"group"))+'<section class="panel">暂无业务反馈。<button id="goData">前往数据管理</button></section>';
  $("goData").onclick=()=>{tab=-1;render()};linkButtons("group",v=>{group=v;idx=goNext(v)});return
 }
 const a=items(group),r=a[idx], demo=group==="演示",ex=data.examples[r.issue_id],num=marked(group).length,done=num===a.length;
 const copy={"业务":"标注业务反馈后，可在 SQL 分析中查看问题分布。此页不含独立留出，评测候选请到人工盲标。","演示":"三条反馈都说搜不到。看完后试着解释，它们为什么要分开处理。","试标":"先标完 7 条，写下判断依据，再看关键词规则分错了什么。","留出":"先固定分类标准和两版提示词。独立标完 20 条后再看预测。"};
 const optionsRow=a.map((x,i)=>'<button data-item="'+i+'" title="'+esc(x.summary)+'" aria-label="第 '+(i+1)+' 条，工单 '+x.issue_id+'" class="side '+(i===idx?'on':'')+'"><span class="circle '+(x.stage?'done':'')+'">'+(x.stage?'✓':i+1)+'</span><span><small>#'+esc(displayId(x))+'　'+(x.stage|| (demo?'示例':'未标注'))+'</small>'+esc(x.summary)+'</span></button>').join("");
 marks={issue_id:r.issue_id,stage:r.stage,impact:r.impact};
 el.innerHTML=head("知识库反馈标注",copy[group],picker(["演示","试标","留出","业务"],group,"group"))+
 '<div class="split"><aside><div class="asidehead"><div class="row"><strong>'+(demo?"参考案例":group+"进度")+'</strong><small>'+(demo?idx+1:num)+' / '+a.length+'</small></div><div class="track"><div class="fill" style="width:'+(demo?idx+1:num)*100/a.length+'%"></div></div></div><div class="list">'+optionsRow+'</div></aside>'+
 '<section class="panel"><div class="row"><div><span class="pill">'+group+'　'+(idx+1)+' / '+a.length+'</span><small>'+esc(r.opened_date||'日期未知')+'</small></div>'+source(r)+'</div><p class="quote">'+esc(r.summary)+'</p><hr>'+
 (demo?'<div class="box"><h3>参考判断　'+esc(ex.stage)+' · '+esc(ex.impact)+'</h3><p class="sub">'+esc(ex.reason)+'</p></div><div class="row mt"><small>示例不参与统计与评测</small><button id="next" class="primary">'+(idx===a.length-1?'开始试标':'下一条示例')+' →</button></div>':
 '<div class="label">01　主要问题出现在哪个环节？</div>'+options("stage",data.stages,r.stage)+'<div class="label">02　用户的任务受到多大影响？</div>'+options("impact",data.impacts,r.impact)+
 '<label for="reason">03　哪句话支持你的判断？</label><textarea maxlength="400" rows="2" id="reason" placeholder="写一句依据。信息不足时，记录还要追问什么。">'+esc(r.reason)+'</textarea>'+
 '<div class="row mt"><small>'+(done?(group==='业务'?'本组已完成':'本组已完成。修改将重算对照结果。'):(r.stage?'已保存，可修改':'仅保存在本机 SQLite 数据库'))+'</small><button class="primary" id="save">'+(done?'更新标注':num===a.length-1&&!r.stage?(group==='业务'?'保存并看统计 →':'保存并看对照 →'):'保存并继续 →')+'</button></div>'+
 (done&&group!=='业务'?'<div class="box row"><span>已标完 '+num+' 条</span><button id="results">看评测对照 →</button></div>':'')+
 '<details><summary>查看分类标准与边界</summary>'+Object.entries({...data.stages}).map(([k,v])=>'<p><b>'+k+'</b>　'+v+'</p>').join("")+'<hr>'+Object.entries(data.impacts).map(([k,v])=>'<p><b>'+k+'</b>　'+v+'</p>').join("")+'</details>')+'</section></div>';
 linkButtons("group",v=>{group=v;idx=goNext(v)});
 linkButtons("item",v=>idx=Number(v));
 const cur=el.querySelector(".side.on"),list=el.querySelector(".list");
 if(list.scrollWidth>list.clientWidth)list.scrollLeft=cur.offsetLeft-list.offsetLeft-75;
 if(list.scrollHeight>list.clientHeight)list.scrollTop=cur.getBoundingClientRect().top-list.getBoundingClientRect().top-135;
 if(demo){$("next").onclick=()=>{if(idx===a.length-1){group="试标";idx=goNext(group)}else idx++;render()};return}
 for(const key of ["stage","impact"]){
  const defs=key==="stage"?data.stages:data.impacts;
  const buttons=Array.from($(key).children);
  buttons.forEach(b=>b.onclick=()=>{marks[key]=b.textContent;dirty=true;buttons.forEach(s=>{s.className=s===b?"selected":"";s.setAttribute("aria-pressed",String(s===b))});$(key+"Hint").textContent=defs[marks[key]]});
 }
 $("reason").oninput=()=>dirty=true;
 if($("results"))$("results").onclick=()=>{if(ok()){test=group;tab=2;render()}};
 $("save").onclick=async()=>{
  marks.reason=$("reason").value.trim();
  if(!marks.stage||!marks.impact||!marks.reason){toast("请选好两项标签，并写一句判断依据。");return}
  if(await post("/review",marks)){
    if(marked(group).length===a.length){scope=group;if(group==="业务"){tab=1}else{test=group;tab=2}}
    else idx=goNext(group);
    render();
  }
 };
}
function publicStats(){
 const rows=data.public_stats;
 if(!rows?.length)return "";
 return '<section class="panel"><h2>公开 Issue · 产品分布</h2><p class="sub">全量公开样本，独立于下方人工标注统计。定额抽样不代表投诉量，Closed 仅表示已关闭。</p>'+
 table(Object.keys(rows[0]),rows.map(r=>Object.values(r).map(esc)))+'<details><summary>查看产品分布 SQL</summary><pre>'+esc(data.public_sql)+'</pre></details></section>';
}
function sqlPage(){
 const a=data.counts[scope],n=marked(scope).length,block=a.reduce((n,x)=>n+x.blocked,0);
 el.innerHTML=head("问题分布","统计已完成人工标注的工单。三条演示样本始终排除。",picker(["试标","留出","业务","全部"],scope,"scope"))+
 cardStats([["已标注工单",n+" / "+items(scope).length],["任务受阻",block+" 条"],["环节或影响待核实",a.reduce((n,x)=>n+x.unsure,0)+" 条"]])+
 publicStats()+'<section class="panel"><h2>哪些环节阻断了任务？</h2>'+
 (n?table(["主环节","工单数","任务受阻","待核实"],a.map(x=>[x.stage,'<div class="bar"><div class="fill" style="width:'+x.reports*100/n+'%"></div></div>'+x.reports,x.blocked,x.unsure])):'<p class="box">先去反馈标注，保存一条人工判断后这里就会有结果。</p>')+
 '<p class="sub">横条代表该环节占已标注工单的比例。一个工单号只记一次，同一用户可能提交多次。</p><details open><summary>查看实际执行的 SQL</summary><pre>'+esc(data.sql)+'</pre><small>两个问号都绑定为「'+scope+'」。当前按任务受阻数优先排序。</small></details></section>'+
 (n?'<div class="panel"><h2>回看依据</h2>'+table(["工单","主环节","影响","判断依据"],marked(scope).map(x=>[source(x),x.stage,x.impact,esc(x.reason)]))+'</div>':'');
 linkButtons("scope",v=>scope=v)
}
function evalPage(){
 const a=items(test),versions=data.results[test],n=marked(test).length,part=test==="试标"?"trial":"test";
 let html=head("评测对照","用你的主环节标注作为参考。规则和模型单独统计，预测不会改动标注。",picker(["试标","留出"],test,"test"));
 if(!Object.keys(versions).length)html+='<section class="panel"><h2>先独立完成这组标注</h2><p class="sub">目前完成 '+n+' / '+a.length+' 条，全部保存后再显示预测，减少对人工判断的影响。</p><button id="back" class="primary mt">继续标注 →</button></section>';
 else {
  html+='<section class="panel"><h2>'+test+'组 · 主环节分类</h2>'+table(["对照方法","已返回","正确条数","一致率","宏平均 F1"],Object.entries(versions).map(([k,x])=>[k==="关键词规则"?k:"DeepSeek "+esc(k),x.n+" / "+x.total,x.correct,percent(x.accuracy),percent(x.macro)]))+
  '<p class="sub">关键词规则只按词表顺序取第一个命中项，不调用模型。只有本组全部返回才计算一致率与宏平均 F1。单人参考标注可能有偏差。</p>'+
  '<details><summary>可选实验 · 如何运行 DeepSeek</summary><p>在项目文件夹打开终端。先跑一条，检查格式、费用和证据。每条公开摘要发送一次，需确认，可能计费。密钥仅在本机终端输入。两个版本使用相同模型，v2 增加定义和边界案例。</p><pre>python model.py --group '+part+' --version v1 --limit 1\npython model.py --group '+part+' --version v1 --limit '+a.length+'\npython model.py --group '+part+' --version v2 --limit '+a.length+'</pre><p>跳过已入库的同版结果。请在两版跑完后刷新本页。先用试标组调试，再固定标准、提示词和模型参数，最后评估留出组。</p></details></section>';
  const changes=Object.entries(versions).reverse();
  for(const [v,x] of changes){
   const out=a.filter(r=>x.preds[r.issue_id]).map(r=>[r,x.preds[r.issue_id]]).sort(([u,j],[w,k])=>Number(k.stage!==w.stage)-Number(j.stage!==u.stage));
   html+='<section class="panel"><h2>'+(v==="关键词规则"?"关键词规则":"DeepSeek "+esc(v))+' · '+(x.n-x.correct)+' 条主环节分歧</h2><p class="sub">先查看分歧。规则命中词和模型证据都需要人工核对。</p>'+
   table(["反馈摘要","人工判断","预测结果","依据"],out.map(([r,p])=>[source(r)+'<p>'+esc(r.summary)+'</p>',r.stage+(p.impact?'<p class="sub">'+r.impact+'</p>':''),'<span class="'+(r.stage!==p.stage?'diff':'')+'">'+esc(p.stage)+'</span>'+(p.impact?'<p class="sub">'+esc(p.impact)+'</p>':''),esc(p.evidence)+(p.follow_up?'<p class="sub">'+esc(p.follow_up)+'</p>':'')]))+
    (x.accuracy!==null?'<details><summary>按类别查看指标</summary>'+table(["类别","人工数","预测数","精确率","召回率","F1"],x.each.map(k=>[k.label,k.support,k.predicted,percent(k.precision),percent(k.recall),percent(k.f1)]))+'<p>对人工和预测中出现的类别取并集。各类精确率或召回率的分母为零时按零处理，再对各类 F1 做算术平均。跨版本比较时同时检查样本数和类别覆盖。</p></details>':'')+'</section>';
  }
 }
 el.innerHTML=html;linkButtons("test",v=>test=v);
 if($("back"))$("back").onclick=()=>{group=test;idx=goNext(group);tab=0;render()}
}
function download(text){
 const u=URL.createObjectURL(new Blob(["\uFEFF",text],{type:"text/plain;charset=utf-8"})),link=document.createElement("a");link.download="InsightFlow_产品决策.md";link.href=u;document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(u),2500)
}
function decisionPage(){
 const a=marked("全部"),c=data.choice||{},fields=[["why","选择理由","与另一条相比，影响范围、误导风险或绕过成本有什么不同？"],["plan","验证方案","需要查哪些日志？用什么输入复现？先找谁核实？"],["check_result","验收条件","分别写出正常与异常情况下，用户应看到的结果。"]];
 let html=head("本轮优先调查项","假设本周只够调查一件事。选出一条工单，用可验证的证据说明理由。");
 if(!a.length){el.innerHTML=html+'<div class="panel">先在反馈标注中保存至少一条判断，再回来选择。</div>';return}
 el.innerHTML=html+'<div class="choice"><section class="panel"><label for="target">候选工单</label><select id="target">'+a.map(x=>'<option value="'+x.issue_id+'" '+(c.issue_id===x.issue_id?'selected':'')+'>#'+esc(displayId(x))+' · '+esc(x.summary.slice(0,25))+'…</option>').join("")+'</select><div id="current" class="box"></div>'+
 fields.map(([k,title,hint])=>'<label for="'+k+'">'+title+'</label><textarea rows="3" maxlength="800" id="'+k+'" placeholder="'+hint+'">'+esc(c[k])+'</textarea>').join("")+
 '<div class="row mt"><button id="store">保存决定</button><button id="doc" class="primary">保存并导出报告 ↓</button></div></section>'+
 '<aside class="panel"><h2>用一个例子练习取舍</h2><p class="sub">示例工单 #47115 · 检索服务失败却显示没有结果</p><hr><p>用户可能把系统故障误认为资料不存在，反复改写问题也无法解决。先调阅各检索源的返回状态，确认能否复现。</p><div class="box"><h3>建议的验收条件</h3><p class="sub">成功但零命中　提示换个问法</p><p class="sub">部分来源失败　标明结果不完整</p><p class="sub">所有来源失败　显示错误并提供重试</p></div><p class="sub mt">还缺受影响的人数、复现频率和修复成本。结论只用于确定先调查什么。</p></aside></div>';
 const pick=()=>a.find(r=>r.issue_id===Number($("target").value));
 function display(){const r=pick();$("current").innerHTML=source(r)+'<p>'+esc(r.summary)+'</p><p class="sub">'+r.stage+' · '+r.impact+'　'+esc(r.reason)+'</p>'}
 display();let current=$("target").value;
 $("target").onchange=()=>{if(!ok()){$("target").value=current;return}current=$("target").value;fields.forEach(([k])=>$(k).value=c.issue_id===Number(current)?c[k]:"");dirty=true;display()};
 fields.forEach(([k])=>$(k).oninput=()=>dirty=true);
 async function save(dl){
  const r=pick(),p={issue_id:r.issue_id};
  for(const [k] of fields){p[k]=$(k).value.trim();if(!p[k]){toast("请写好理由、验证方案和验收条件。");return}}
  if(!await post("/choice",p))return;
  if(dl){
   const report=["# 知识库产品反馈 · 优先调查建议",new Date().toLocaleDateString(),"## 样本范围","在 "+items("全部").length+" 条非演示反馈中已标注 "+a.length+" 条。按内部编号计数，不能推断总体故障率或受影响人数。",...data.counts["全部"].map(x=>"- "+x.stage+"　"+x.reports+" 条，其中任务受阻 "+x.blocked+" 条"),"## 候选工单 #"+displayId(r),r.channel,r.summary,r.source,"人工标注　"+r.stage+" / "+r.impact+"　"+r.reason,...fields.map(([k,t])=>"## "+t+"\n\n"+p[k]),"---","内置样本为 Dify 公开问题的中文转述，业务反馈由本机导入。建议尚待复现和实际用户验证。"];
   download(report.join("\n\n"))
  }
  render();
 }
 $("store").onclick=()=>save(false);$("doc").onclick=()=>save(true)
}
$("imports").onclick=()=>{if(data&&ok())$("file").click()};
$("file").onchange=async()=>{
 const f=$("file").files[0];if(!f)return;
 $("file").value="";
 if(f.size>300000){toast("请选配套练习页或本工具导出的 UTF-8 CSV。");return}
 if(!confirm("此功能仅恢复已有工单的标注，不新增反馈。跳过演示和已标内容，当前未保存的输入会丢失。继续吗？"))return;
 try{
  const csv=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject();reader.readAsText(f)});
  if(await post("/import",{csv})){idx=goNext(group);render()}
 }catch(e){toast("无法读取该 CSV。")}
};
fetch("/state").then(x=>x.json()).then(x=>{data=x;idx=goNext(group);render()}).catch(e=>{el.textContent="未能加载本地工作台。请用 Start.cmd 或 python app.py 启动，并使用终端显示的网址。"+e.message});
