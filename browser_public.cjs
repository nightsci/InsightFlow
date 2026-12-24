// 只读验收。所有断言从本机数据集计算，不保存标注，不访问正文中的链接。
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs"), path=require("node:path");
const base=process.argv[2] || "http://127.0.0.1:8765";
const dir=path.resolve("local/public-v1"), out=path.resolve("local/v04/数据管理回归");
const json=file=>JSON.parse(fs.readFileSync(path.join(dir,file),"utf8"));
const rows=json("脱敏反馈.json"), groups=json("候选划分.json").groups;
const dataset=rows[0].dataset;
const byURL=new Map(rows.map(r=>[r.source_url,r]));
const problems=[];
async function run(){
 assert.equal(new URL(base).hostname,"127.0.0.1");
 fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({channel:"chrome",headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1050},locale:"zh-CN"});
  page.setDefaultTimeout(6000);
  page.on("pageerror",e=>problems.push(e.message));
  const shot=async name=>{
   await page.evaluate(()=>window.scrollTo(0,0));
   await page.screenshot({path:path.join(out,name+".png"),fullPage:true});
  };
  const load=[];
  page.on("request",req=>{
   if(new URL(req.url()).origin!==new URL(base).origin||req.method()!=="GET")problems.push("非预期请求");
  });
  for(let i=0;i<5;i++){
   const t=performance.now();
   await page.goto(new URL("/feedback",base).href);
   await page.waitForSelector(".gridList tbody tr");
   load.push(Math.round(performance.now()-t));
  }
  const count=async n=>assert.equal(await page.innerText(".pager span"),"共 "+n+" 条");
  const act=async f=>{
   await Promise.all([page.waitForResponse(r=>r.url().includes("/manage?")&&r.status()===200),f()]);
   await page.waitForSelector("#main:not([aria-busy])");
  };
  const click=selector=>act(()=>page.click(selector));
  const filter=async values=>{
   for(const [k,v] of Object.entries(values)){
    if(["q","start","end"].includes(k))await page.fill("#filters input[name="+k+"]",v);
    else await page.selectOption("#f-"+k,v);
   }
   await click("#filters .primary");
  };
  const total=Number(await page.innerText(".metrics strong:first-of-type >> nth=0"));
  assert.ok(total>=rows.length+30);
  await count(total);
  await shot("01-数据管理");
  const first=()=>page.locator(".gridList tbody tr").first().locator("td").first().innerText();
  const a=await first();
  await click("#nextPage");assert.notEqual(await first(),a);
  await click("#prev");assert.equal(await first(),a);
  await act(()=>page.selectOption("#f-size","20"));
  assert.equal(await page.locator(".gridList tbody tr").count(),20);
  await act(()=>page.selectOption("#f-size","10"));
  let i=2;
  for(const product of ["Dify","RAGFlow","FastGPT"]){
   await filter({dataset,product});
   await count(rows.filter(r=>r.product===product).length);
   assert.ok((await page.locator(".gridList tbody td:nth-child(2)").allInnerTexts()).every(s=>s===product));
   await shot("0"+i+++"-"+product);
  }
  const detail=rows.find(r=>groups[r.repo+"#"+r.external_id]!=="独立留出"&&r.product==="FastGPT"&&r.language==="中文"&&r.feedback_text.length>130&&r.feedback_text.length<420&&r.raw_text!==r.feedback_text);
  await filter({q:detail.external_id});
  const button=page.locator(".gridList tr").filter({has:page.getByRole("button",{name:detail.external_id,exact:true})}).getByText("详情");
  await button.click();
  const href=await page.getAttribute("dialog a","href");
  assert.equal(href,detail.source_url);
  assert.equal(byURL.get(href).external_id,detail.external_id);
  assert.equal(await page.getAttribute("dialog a","target"),"_blank");
  assert.equal(await page.textContent("dialog .fullText >> nth=0"),detail.feedback_text);
  await page.click("dialog details summary");
  assert.equal(await page.textContent("dialog details .fullText"),detail.raw_text);
  await shot("05-真实反馈详情");
  await page.click("#openLabel");await page.waitForSelector("#reason");
  assert.equal(await page.inputValue("#reason"),"");
  await click("#nav button:first-child");
  await click("#reset");
  for(const state of ["open","closed"]){
   await filter({state,language:"英文",start:"2026-02-01",end:"2026-06-30",dataset});
   await count(rows.filter(r=>r.language==="英文"&&r.state===state&&r.created_at.slice(0,10)>="2026-02-01"&&r.created_at.slice(0,10)<="2026-06-30").length);
  }
  await click("#showHistory");
  await page.locator(".history tr").filter({hasText:"Dify-v1.0.csv"}).getByText("质量报告").first().click();
  await page.waitForSelector(".qualityGrid");
  await shot("06-批次质量报告");
  await page.click("#dismiss");
  await click("#showSamples");
  await page.waitForSelector("[data-cohort]");
  await shot("08-评测候选");
  for(const cohort of ["开发试标","独立留出"]){
   await click('[data-cohort="'+cohort+'"]');
   await count(Object.values(groups).filter(x=>x===cohort).length);
   await click("#showSamples");
  }
  await page.click("#nav button:nth-child(3)");
  await page.getByText("查看产品分布 SQL",{exact:true}).click();
  for(const product of ["Dify","RAGFlow","FastGPT"]){
   const t=page.locator(".panel tbody tr").filter({hasText:product}).first();
   assert.equal(await t.locator("td").nth(1).innerText(),String(rows.filter(r=>r.product===product).length));
  }
  await shot("07-SQL分析");
  await page.setViewportSize({width:390,height:844});
  await page.reload();await page.waitForSelector(".gridList");
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(problems,[]);
  const result={Chrome:browser.version(),time:new Date().toISOString(),total,public:rows.length,
   checks:"首页、分页、每页条数、版本、三产品、搜索、原始链接、清洗前后、标注入口、日期、英文与 Open/Closed 组合、批次质量、两候选组、SQL、移动端宽度",
   load_ms:load,median_ms:load.slice().sort((a,b)=>a-b)[2],errors:problems};
  fs.writeFileSync(path.join(out,"浏览器验收.json"),JSON.stringify(result,null,2));
  console.log(result);
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
