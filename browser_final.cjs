const {chromium}=require("playwright"),path=require("node:path"),assert=require("node:assert/strict");
const [local,demo,out]=process.argv.slice(2);
async function run(){
 const b=await chromium.launch({channel:"chrome",headless:true});
 try{
 const p=await b.newPage({viewport:{width:1440,height:1024},locale:"zh-CN"});
 const errors=[];p.setDefaultTimeout(12000);
 p.on("pageerror",e=>errors.push(e.message));p.on("console",e=>{if(e.type()==="error")errors.push(e.text())});
 p.on("dialog",d=>d.accept());
 await p.route("**/*",r=>{
   const req=r.request(),url=new URL(req.url());
   if(url.origin===demo&&req.method()==="GET")return r.continue();
   if(url.origin===local&&!(req.method()==="POST"&&req.url().includes("/lab/")&&req.postDataJSON().op!=="compare"))return r.continue();
   errors.push("非预期请求");return r.abort();
 });
 const shot=async(name)=>{assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name);await p.screenshot({path:path.join(out,name+".png"),fullPage:true})};
 const wait=s=>p.waitForSelector(s), click=s=>p.click(s);
 const has=async(s,t)=>p.locator(s).filter({hasText:t}).first().waitFor();
 await p.goto(local+"/");await has(".kpis","259");await has(".kpis","75.5%");
 await shot("概览");await click(".hbar");await wait("#records article");await click("#records summary");await wait('details[data-loaded="1"]');await click("#close");
 await p.selectOption("#source",{label:"分类失败 · 待复核"});await has("#scope","11 条命中");
 await p.selectOption("#product",{label:"FastGPT"});await has("#scope","4 条命中");await click("#jump");
 await has(".paper","本次筛选 4 条");await click("#reset");await has(".paper","本次筛选 270 条");
 for(const id of ["markdown","html"]){const dl=p.waitForEvent("download");await click("#"+id);await (await dl).saveAs(path.join(out,"全量报告."+(id==="markdown"?"md":"html")))}
 await p.goto(local+"/insights");await has(".block","24 条");await shot("洞察");
 await p.goto(local+"/pool");await wait("#list [data-id]");await p.selectOption("#completeness","80");await has("#amount","206 项");await click("#list [data-id]");await has("#body","有效评分项");await click("#close");
 await p.goto(local+"/feedback");await wait("[data-detail]");await click("[data-detail]");await has("#modal","反馈详情");
 await p.goto(local+"/lab");await wait("#batch");await click("#results");
 for(let i=1;i<4;i++)await p.selectOption("#pickV"+i,String(i));
 await click("#compare");await has("#scores","共同成功 19");await shot("模型对照");
 await p.goto(demo+"/");await wait(".row");await shot("演示概览");
 await click(".row");await has("#count","4 / 12");await click(".link");await wait("dialog blockquote");await click("#close");
 await p.fill("#query","xyznotfound");await has("#view","未找到");await click("#clear");
 for(let n=2;n<6;n++){await click("nav button:nth-child("+(n+1)+")");await wait("article")}
 await click("a[href='report.html']");await has("h1","改进建议");
 await p.pdf({path:"demo/report.pdf",format:"A4",printBackground:true,preferCSSPageSize:true});
 await p.goto(demo+"/");await click("nav button:last-child");
 for(const s of ["report.pdf","report.md"]){const dl=p.waitForEvent("download");await click("a[href='"+s+"']");assert.equal((await dl).suggestedFilename(),s)}
 await p.setViewportSize({width:390,height:844});
 for(const [route,ready] of [["/",".months"],["/insights",".case"],["/reports",".paper"],["/feedback","#addFeedback"],["/pool","#list [data-id]"],["/lab","#batch"],["/annotate",".metrics"]]){
  await p.goto(local+route);await wait(ready);assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),route);
 }
 await p.goto(demo+"/");await wait(".row");await shot("演示移动");
 for(let i=1;i<=6;i++){await click("nav button:nth-child("+i+")");assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))}
 assert.deepEqual(errors,[]);console.log("Chrome",b.version(),"本地七页、演示六页、筛选下钻、历史实验、报告和移动布局通过，页面错误 0");
 }finally{await b.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
