const {chromium}=require("playwright"),assert=require("node:assert/strict"),path=require("node:path");
const [base,out]=process.argv.slice(2);
async function main(){
 const browser=await chromium.launch({channel:"chrome",headless:true});
 try{
  const p=await browser.newPage({viewport:{width:1440,height:960},locale:"zh-CN"});
  p.setDefaultTimeout(9000);
  const errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  p.on("console",e=>{if(e.type()==="error")errors.push(e.text())});
  p.on("dialog",d=>d.accept());
  let pause=true;
  await p.route("**/*",async r=>{
   const req=r.request();
   if(!req.url().startsWith(base+"/")){errors.push("外部请求");return r.abort()}
   if(req.method()==="POST"&&req.postDataJSON()?.op==="step"&&req.postDataJSON().run===2&&pause){
    pause=false;await p.click("#pause");
   }
   return r.continue();
  });
  const click=s=>p.click(s),wait=s=>p.waitForSelector(s);
  const shot=async n=>{
   assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await p.screenshot({path:path.join(out,n+".png"),fullPage:true});
  };
  await p.goto(base+"/lab");await wait(".sandbox");await wait("#batch");
  assert.equal(await p.locator("#area [data-view]").count(),20);
  assert.ok(await p.isDisabled("[data-cert]"));
  await shot("辅助标注");
  await click("#batch");await wait("#dialogBody [data-view]");
  assert.equal(await p.locator("#dialogBody [data-view]").count(),20);
  await click("#dialogBody [data-view]");await wait("#advice");
  assert.match(await p.innerText("#dialogBody"),/教学演练/);
  await p.fill("[name=summary]","教学修改");
  await click("#edit");await p.waitForSelector("dialog",{state:"hidden"});
  await click("#area [data-view]");await wait("#advice");
  assert.equal(await p.inputValue("[name=summary]"),"教学修改");
  await click("#confirm");await p.getByText("已确认",{exact:true}).waitFor();
  await click("#experiments");await wait("#preview");
  await click("#v2");await wait("dialog[open] pre");
  assert.match(await p.innerText("dialog pre"),/教学示例/);await click("#close");
  await click("#preview");await click("#start");await wait('[data-run="1"]');
  await p.selectOption("[name=prompt]","V2");await p.check("#all");
  await click("#preview");await wait("#start");
  assert.match(await p.innerText("#dialogBody"),/20 条/);
  await click("#start");await wait("[data-resume]");
  await p.reload();await click("#experiments");await click("[data-resume]");
  await p.getByText("20 / 20",{exact:true}).waitFor();
  await shot("批量模拟");
  await click('[data-run="2"]');await wait("dialog[open] pre");await click("#close");
  await click("#results");await wait("#compare");assert.ok(await p.isDisabled("#compare"));
  assert.match(await p.innerText("#scores"),/暂无数据/);
  await p.setViewportSize({width:390,height:844});await click("#assist");await wait("#batch");await shot("移动端");
  await click("#area [data-view]");await wait("#advice");await shot("移动端修改");await click("#close");
  await click("#experiments");await wait("#preview");await shot("移动端实验");
  assert.deepEqual(errors,[]);
  console.log("Chrome",browser.version(),"桌面及移动端通过，1 + 20 条模拟，暂停刷新续跑通过，页面错误 0");
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1});
