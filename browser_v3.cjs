const {chromium}=require("playwright"),assert=require("node:assert/strict");
async function run(base){
 const browser=await chromium.launch({channel:"chrome",headless:true});
 try{
  const p=await browser.newPage({viewport:{width:1440,height:960}}),errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  p.on("console",m=>{if(m.type()==="error")errors.push(m.text())});
  p.on("dialog",d=>d.accept());
  p.setDefaultTimeout(10000);
  await p.route("**/*",r=>new URL(r.request().url()).origin===base?r.continue():r.abort());
  await p.goto(base+"/lab");await p.waitForSelector("#batch");
  await p.click("#experiments");await p.click("#v3");
  assert.ok((await p.innerText("#dialogBody")).includes("mood_quote"));
  await p.click("#close");
  await p.selectOption("#bulkVersion","V3");
  await p.selectOption("[name=prompt]","V3");
  await p.click("#onlyV3");await p.waitForSelector("#launch");
  assert.equal(await p.locator("#dialogBody tbody tr").count(),1);
  assert.equal(await p.innerText("#dialogBody tbody td:first-child"),"V3");
  await p.click("#launch");await p.getByText("20 / 20",{exact:true}).waitFor();
  await p.click("#results");
  for(const n of [1,2,3])await p.selectOption("#pickV"+n,String(n));
  await p.click("#compare");await p.waitForSelector("#scores table");
  const result=await p.innerText("#scores");
  for(const text of ["V1 / V2","V1 / V3","V2 / V3","原文逐字匹配率","输入 Token","引文位置重叠","P95 ms"])
   assert.ok(result.includes(text),text);
  await p.setViewportSize({width:390,height:844});
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
  console.log("Chrome",browser.version(),"仅 V3 模拟 20 条、三版对照、批量选项、移动布局通过，教学库页面错误 0");
 }finally{await browser.close()}
}
run(process.argv[2]).catch(e=>{console.error(e);process.exitCode=1});
