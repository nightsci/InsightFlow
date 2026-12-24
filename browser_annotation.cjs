// 仅由 browser_annotation.py 启动，所有写入都受演练横幅与教学标题双重限制。
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const path=require("node:path"),fs=require("node:fs");
const [base,out,mode]=process.argv.slice(2);
async function check(){
 const browser=await chromium.launch({channel:"chrome",headless:true});
 const errors=[],shots=[];
 try{
  const p=await browser.newPage({viewport:{width:1440,height:990},locale:"zh-CN"});
  p.setDefaultTimeout(6000);
  p.on("pageerror",e=>errors.push(e.message));
  p.on("console",m=>{if(m.type()==="error")errors.push(m.text())});
  await p.route("**/*",r=>{
   const req=r.request();
   if(new URL(req.url()).origin===base&&(req.method()==="GET"||mode==="exercise"))return r.continue();
   errors.push("非预期请求");return r.abort();
  });
  const shot=async n=>{shots.push(n);await p.screenshot({path:path.join(out,n+".png"),fullPage:true})};
  const click=s=>p.click(s),wait=s=>p.waitForSelector(s);
  const text=async(s,t)=>p.locator(s).filter({hasText:t}).first().waitFor();
  const fit=async()=>assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  const start=performance.now();
  await p.goto(base+"/annotate");
  await wait(".sandbox");await wait("[data-id]");
  const ms=Math.round(performance.now()-start);
  await fit();
  assert.equal(await p.locator("[data-id]").count(),20);
  assert.ok(await p.isDisabled('[data-begin="独立留出"]'));
  assert.ok(await p.isDisabled('[data-export="独立留出"]'));
  if(mode==="snapshot")await shot("01-任务首页");
  await click('[data-tab="独立留出"]');await text("#table","锁定");
  await click('[data-tab="开发试标"]');
  await click("#manual");await click("#dialogBody summary");await text("#dialogBody","功能缺陷");
  if(mode==="snapshot")await shot("02-分类规范");
  await click("#close");
  await click('[data-begin="开发试标"]');await wait("#kind");await fit();
  if(mode==="snapshot"){
   await shot("03-开发试标");
   await p.setViewportSize({width:390,height:844});await fit();await shot("04-移动端");
   await click("#return");await wait(".metrics");await fit();
  }else{
   await text(".readHead","教学演练");
   const select=async(k,i)=>p.selectOption("#"+k,{index:i});
   await select("kind",1);await select("module",10);await select("mood",2);await select("severity",3);
   await p.fill("#summary","教学用批处理停滞");await p.fill("#expected","批量提交顺利完成");
   await select("workaround",1);await select("multiple",2);await select("uncertain",2);
   await p.locator("#cleanText").evaluate(el=>{
    const range=document.createRange(),sel=getSelection(),node=el.firstChild;
    range.setStart(node,node.textContent.indexOf("批量提交"));range.setEnd(node,node.length);
    sel.removeAllRanges();sel.addRange(range);
   });
   await text("#selectHint","已选");await click("#cite");await text("#quote","批量提交");
   await text("#saved","已保存");
   await p.reload();await text("#quote","批量提交");
   assert.equal(await p.inputValue("#summary"),"教学用批处理停滞");
   await p.fill("#notes","教学复核记录");await p.keyboard.press("Control+s");await text("#saved","已保存");
   await click("#history");await click("#dialogBody summary:first-of-type >> nth=0");await text("#dialogBody","教学复核记录");
   await click("#close");await shot("05-演练证据");
   await p.keyboard.press("Control+Enter");await text(".readHead","Workflow");
   await p.fill("#keyword","editor");await click("#find");await text("#matches","1/240");await click("#find");await text("#matches","2/240");
   await click("#large");await wait("#reading.big");await click("#expand");await wait("#raw[open]");
   assert.ok(await p.locator("#reading").evaluate(el=>el.scrollTop>0));
   await click("#expand");await shot("06-英文长文");
   await p.keyboard.press("Alt+ArrowLeft");await text("#saved","已提交");
   await p.keyboard.press("Alt+ArrowRight");await text(".readHead","Workflow");await click("#skip");
   await text(".readHead","教学演练");
   await p.fill("#notes","教学演练，需要核实具体操作");
   await click("#review");await text(".actions b","4 / 20");
   await click("#return");await wait(".metrics");await click('[data-tab="待复核"]');await text("tbody","待复核");await shot("07-待复核");
   await click("[data-id]");await text("#submit","复核确认");
   await click("#return");await wait(".metrics");await click('[data-tab="已完成"]');await text("tbody","已提交");
   await click('[data-export="开发试标"]');
   for(const kind of ["csv","xlsx","reference","input","pending","quality","guide"]){
    const [d]=await Promise.all([p.waitForEvent("download"),click('#dialogBody a[href*="kind='+kind+'"]')]);
    const bytes=fs.readFileSync(await d.path());assert.ok(bytes.length>0);
    if(kind==="input")assert.deepEqual(Object.keys(JSON.parse(bytes)[0]).sort(),["id","text","title"]);
   }
   await click("#close");await p.setViewportSize({width:390,height:844});await fit();
   await click('[data-tab="开发试标"]');await click('[data-begin="开发试标"]');await wait("#notes");
   await select("mood",2);await p.fill("#notes","手机演练草稿");await click("#draft");await text("#saved","已保存");await fit();
   await p.reload();await wait("#notes");assert.equal(await p.inputValue("#notes"),"手机演练草稿");
  }
  assert.deepEqual(errors,[]);
  const report={mode,chrome:browser.version(),home_ms:ms,errors,shots};
  fs.writeFileSync(path.join(out,"..",mode+".json"),JSON.stringify(report,null,2));
  console.log(report);
 }finally{await browser.close()}
}
check().catch(e=>{console.error(e);process.exitCode=1});
