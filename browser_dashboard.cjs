const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path"),fs=require("node:fs");
const [base,out]=process.argv.slice(2);
async function run(){
 const browser=await chromium.launch({channel:"chrome",headless:true});
 const p=await browser.newPage({viewport:{width:1440,height:1024},locale:"zh-CN"});
 const errors=[];
 try{
  p.setDefaultTimeout(9000);
  p.on("console",m=>{if(m.type()==="error")errors.push(m.text())});
  p.on("pageerror",e=>errors.push(e.message));
  p.on("dialog",d=>d.accept());
  await p.route("**/*",r=>new URL(r.request().url()).origin===base?r.continue():r.abort());
  const loc=s=>p.locator(s).first(),wait=s=>loc(s).waitFor(),click=s=>loc(s).click();
  const has=(s,t)=>p.locator(s).filter({hasText:t}).first().waitFor();
  const fit=async()=>assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  const shot=async(n,fullPage=false)=>{await fit();await p.screenshot({path:path.join(out,n+".png"),fullPage})};
  const change=async(s,value)=>{
   const event=p.waitForResponse(r=>r.url()===base+"/analytics");
   if(["#start","#end"].includes(s)){await p.fill(s,value);await p.dispatchEvent(s,"change")}
   else await p.selectOption(s,{label:value});
   await event;await wait("#content section");
  };
  const checkDrill=async s=>{
   await click(s);await wait("#records article");await click("#records summary");
   await p.waitForSelector('details[data-loaded="1"]');await click("#close");
  };
  await p.goto(base+"/");await wait(".sandbox");await wait(".months");
  assert.equal(await p.locator(".site nav a").count(),7);
  await has(".kpis","60.3%");await shot("01-数据概览",true);
  await checkDrill(".legend button");await checkDrill(".months button");
  await checkDrill(".matrix button:enabled");await checkDrill("td .textbtn");
  await click(".hbar");await has("#label","功能缺陷");await has("#records","AI 辅助");await shot("02-分类下钻");await click("#close");
  await change("#product","Dify");await change("#language","英文");await change("#source","AI 辅助");
  await change("#start","2026-01-01");await change("#end","2026-06-30");
  const n=Number(await p.locator(".kpis b").nth(1).innerText());assert.ok(n>0&&n<20);
  assert.equal(await p.locator(".legend button").count(),1);
  await click("#jump");await has(".paper","Dify · 英文 · AI 辅助");await has(".paper",`本次筛选 ${n} 条`);
  await click("#reset");await has(".paper","本次筛选 270 条");
  for(const [s,ext] of [["#markdown","md"],["#html","html"]]){
   const ev=p.waitForEvent("download");await click(s);const download=await ev;
   const dest=path.join(out,"InsightFlow_产品洞察报告."+ext);await download.saveAs(dest);
   const text=fs.readFileSync(dest,"utf8");assert.ok(text.includes("23520")&&text.includes("8930")&&text.includes("数据限制与后续计划"));
  }
  assert.equal(await p.locator(".paper section").count(),8);
  await shot("03-洞察报告");
  await p.evaluate(()=>{window.print=()=>{window.printRequested=true}});
  await click("#print");assert.ok(await p.evaluate(()=>window.printRequested));
  await p.pdf({path:path.join(out,"InsightFlow_产品洞察报告.pdf"),format:"A4",printBackground:true,margin:{top:"16mm",bottom:"16mm",left:"16mm",right:"16mm"}});
  await click(".site a[href='/insights']");await has("main","跨产品共性候选");await shot("04-需求洞察",true);
  await click("button:has-text('RAGFlow / FastGPT')");await has("#label","2 条反馈");await shot("05-共性候选");await click("#close");
  await change("#product","FastGPT");await has(".block","没有达到阈值的候选");
  await p.goto(base+"/pool");await wait("#list [data-id]");await p.selectOption("#completeness","80");await has("#amount","4 项");
  await click("#list [data-id]");await has("#body","有效评分项");await click("#close");
  await p.selectOption("#completeness","100");await has("#amount","0 项");
  await p.setViewportSize({width:390,height:844});
  for(const [route,ready] of [["/"," .months"],["/insights",".case"],["/reports",".paper"],["/feedback","#addFeedback"],["/pool","#list [data-id]"],["/lab","#batch"],["/annotate",".metrics"]]){
   await p.goto(base+route);await wait(ready);await fit();
   if(route==="/")await shot("06-移动概览",true);
   if(route==="/reports")await shot("07-移动报告");
  }
  assert.deepEqual(errors,[]);
  console.log("Chrome",browser.version(),"联合筛选命中",n,"条，7 页移动端、图表下钻、指标、双格式下载、打印、跨产品和分组排名通过。页面错误 0");
 }catch(e){
  console.error(p.url(),await p.locator("#message").allTextContents(),errors);
  await p.screenshot({path:path.join(out,"failure.png")});throw e;
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
