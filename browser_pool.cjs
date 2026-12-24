// 针对 v0.5 初始快照的验收，测试数据在临时库中隔离。
const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path"),fs=require("node:fs");
const [base,out]=process.argv.slice(2);
async function run(){
 const browser=await chromium.launch({channel:"chrome",headless:true});
 const p=await browser.newPage({viewport:{width:1440,height:990},locale:"zh-CN"});
 try{
  p.setDefaultTimeout(7500);
  const errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  p.on("console",e=>{if(e.type()==="error")errors.push(e.text())});
  await p.route("**/*",r=>r.request().url().startsWith(base+"/pool")||r.request().url()===base+"/annotate.css"||r.request().url()===base+"/favicon.ico"?r.continue():r.abort());
  const click=s=>p.locator(s).first().click(),wait=s=>p.locator(s).first().waitFor();
  const has=(s,t)=>p.locator(s).filter({hasText:t}).first().waitFor();
  const input=(s,t)=>p.fill(s,t),choose=(s,t)=>p.selectOption(s,{label:t});
  const shot=async n=>{
   assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await p.screenshot({path:path.join(out,n+".png")});
  };
  const download=async s=>{
   const event=p.waitForEvent("download");await click(s);
   const file=await event;return fs.readFileSync(await file.path(),"utf8");
  };
  await p.goto(base+"/pool");await wait(".sandbox");await wait("#list [data-id]");
  const rev=parseInt((await p.innerText("#badge")).slice(1));
  const apply=async(s,n)=>{
   await input("#reason","临时库验收操作 "+n);await click(s);await has("#badge","V"+(rev+n)+" ·");await wait("#list [data-id]");
  };
  await has("#amount","266 项");await shot("01-需求总览");
  await choose("#gap","影响和投入都缺");await has("#amount","262 项");await has("#list","已用权重 60%");
  await choose("#gap","缺原文证据");await has("#amount","1 项");await click("#reset");
  await click("#cluster");await click("#preview");await has("#groups","7879");await has("#groups","7880");
  await has("#estimated","0 个跨语言组");await click("#languages summary");await has("#languages","35545");
  await shot("05-分组复核");await click("#close");await has("#badge","V"+rev+" ·");
  await click("#matrix button:not(:disabled)");await wait("#clear");await click("#clear");
  await click("#high");await has("#list","Redis");await click("#reset");
  await choose("#product","RAGFlow");await choose("#module","向量检索与召回");
  await input("#search","12783");await has("#amount","1 项");
  const csv=await download("#export");assert.match(csv,/github.com\/infiniflow\/ragflow\/issues\/12783/);assert.doesNotMatch(csv,/github.com\/langgenius/);
  assert.match(csv,/补齐情景最高分/);
  await click("#reset");await click("#next");await has("#page","2 /");await click("#prev");
  await click("#critical [data-id]");await wait("#edit");await has("#body","事件丢失");await shot("02-证据与评分");
  await has("#scenario","已用权重 90%");await has("#scenario","56.00–64.00");
  await click("#report");await wait("#download");
  const report=await download("#download");assert.equal((report.match(/^## /gm)||[]).length,9);
  assert.match(report,/issues\/39423/);await click("#close");
  await p.setViewportSize({width:390,height:844});await shot("03-移动总览");
  await click("#cluster");await click("#preview");await wait("#groups");await shot("06-移动预览");await click("#close");
  await click("#top [data-id]");await wait("#edit");await shot("04-移动详情");await click("#close");
  await p.setViewportSize({width:1440,height:990});
  await click("#tune");await wait("#trial table");
  await p.locator("[name=frequency]").press("End");await has("#body output","100");await wait("#trial table");
  await click("#try");await has("#amount","试算权重");
  await click("#tune");await wait("#trial table");await apply("#persist",1);
  await click("#critical [data-id]");await click("#edit");await wait("#editor");
  await choose("[name=effort]","中");await choose("[name=status]","计划解决");await p.check("[name=checked]");
  await apply("#submit",2);await choose("#status","计划解决");await has("#list","Redis");await click("#reset");
  await click("#critical [data-id]");await click("#split");await p.check("[name=move] >> nth=0");
  await apply("#applySplit",3);await has("#amount","267 项");
  await choose("#product","Dify");await input("#search","39423");await p.check("[data-pick='49074']");
  await input("#search","");await choose("#module","全部模块");
  await click("#reset");
  for(const id of [49074,49083]){
   let tries=0;
   while(!await p.locator("[data-pick='"+id+"']").count()&&tries++<20)await click("#next");
   await p.check("[data-pick='"+id+"']");while(await p.isEnabled("#prev"))await click("#prev");
  }
  await click("#merge");await apply("#applyMerge",4);await has("#amount","266 项");
  await click("#cluster");await input("#threshold","0.35");await click("#preview");await has("#estimated","267 组");
  await apply("#build",5);await has("#amount","267 项");
  await click("#history");await click("[data-view='"+rev+"']");await wait("#back");
  assert.ok(await p.isDisabled("#cluster"));await click("#back");await has("#badge","V"+(rev+5)+" ·");
  await click("#history");await click("[data-restore='"+rev+"']");await apply("#applyRestore",6);
  await p.reload();await has("#amount","266 项");assert.deepEqual(errors,[]);
  console.log("Chrome",browser.version(),"桌面与移动端、矩阵、筛选、证据、CSV、九段草稿、权重、状态、拆分、合并、重聚类和恢复通过，页面错误 0");
 }catch(e){
  console.error(await p.locator("#err").textContent(),await p.locator("#toast").textContent());
  await p.screenshot({path:path.join(out,"failure.png")});throw e;
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
