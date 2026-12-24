// 仅对临时副本运行。逐批演练当前快照，中途重载模拟关闭页面。
const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path");
const [base,out]=process.argv.slice(2);
async function run(){
 const browser=await chromium.launch({channel:"chrome",headless:true});
 try{
  const p=await browser.newPage({viewport:{width:1400,height:960},locale:"zh-CN"});
  const errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  p.on("console",e=>{if(e.type()==="error")errors.push(e.text())});
  p.setDefaultTimeout(20000);
  await p.route("**/*",r=>new URL(r.request().url()).origin===base?r.continue():r.abort());
  await p.goto(base+"/lab");
  await p.waitForSelector(".sandbox");
  const setup=async()=>{
   await p.click("#experiments");
   await p.waitForSelector("#pairPlan");
   assert.equal(await p.inputValue("#schedule"),"mock");
   assert.ok(await p.locator("#schedule option[value=live]").evaluate(el=>el.disabled));
  };
  await setup();
  await p.click("#pairPlan");await p.waitForSelector("#launch");
  assert.equal(await p.locator("#dialogBody tbody tr").count(),2);
  await p.screenshot({path:path.join(out,"AB预检.png")});
  await p.click("#launch");
  await p.waitForSelector('[data-run="2"]');
  assert.equal(await p.getByText("20 / 20",{exact:true}).count(),2);
  await p.click("#bulkPlan");await p.waitForSelector("#launch");
  await p.screenshot({path:path.join(out,"批量预检.png")});
  await p.click("#launch");
  for(let i=25;i<=250;i+=25){
   await p.getByText(i+" / 250",{exact:true}).waitFor();
   if(i===25){await p.reload();await setup()}
   if(i<250)await p.click('[data-resume="3"]');
  }
  await p.setViewportSize({width:390,height:844});
  await p.click("#pairPlan");await p.waitForSelector("#launch");
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await p.click("#close");await p.click("#results");assert.ok(await p.isDisabled("#compare"));
  assert.deepEqual(errors,[]);
  console.log("Chrome",browser.version(),"20 × 2 配对和 250 条分批模拟、刷新恢复及移动布局通过，页面错误 0");
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
