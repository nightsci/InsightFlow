// 独立临时库上的真实 Chrome 验收，不访问任何外部站点。
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path");
const [url,base,out]=process.argv.slice(2);
async function check(){
 const browser=await chromium.launch({channel:"chrome",headless:true});
 const page=await browser.newPage({viewport:{width:1366,height:768},locale:"zh-CN"});
 console.log("Chrome",browser.version());
 const errors=[];
 page.on("pageerror",e=>{errors.push(e.message);console.error(e)});
 page.setDefaultTimeout(6000);
 const at=s=>page.locator(s), click=s=>at(s).click(), wait=s=>at(s).waitFor();
 const see=async(s,t)=>{await at(s).filter({hasText:t}).first().waitFor()};
 const shot=async name=>{await page.screenshot({path:path.join(out,name+".png")})};
 async function download(label,ext){
  const [file]=await Promise.all([page.waitForEvent("download"),page.getByText(label,{exact:true}).click()]);
  assert(file.suggestedFilename().endsWith(ext));
  const target=path.join(path.dirname(base),file.suggestedFilename());
  await file.saveAs(target);
  const b=fs.readFileSync(target);
  assert(b.length>30);
  console.log("下载",file.suggestedFilename(),b.length);
  return b;
 }
 async function upload(ext){
  await click("#addFeedback");
  await at("#incoming").setInputFiles(base+"."+ext);
  await wait("#preview");
 }
 async function query(expected){
  await click('#filters .primary');await see(".pager","共 "+expected+" 条");
 }
 const close=async()=>{await click("#dismiss");await at("dialog").waitFor({state:"hidden"})};
 try{
  await page.goto(new URL("/feedback",url).href);
  await see(".pager","共 30 条");
  await shot("01-内置样本-1366");
  await click("#templates");
  assert((await download("下载 CSV 模板",".csv")).toString().includes("反馈内容"));
  assert.equal((await download("下载 Excel 模板",".xlsx")).subarray(0,2).toString(),"PK");
  await close();
  await click("#addFeedback");
  await at("#incoming").setInputFiles({name:"异常.xlsx",mimeType:"application/octet-stream",buffer:Buffer.from("bad")});
  await see("#message","解析失败");
  await at("#incoming").setInputFiles({name:"映射.csv",mimeType:"text/csv",buffer:Buffer.from("自定义字段,编号\n模拟内容,008\n")});
  await click("#preview");await see("#message","指定反馈内容列");
  await at("#f-feedback_text").selectOption("0");await click("#preview");
  await see(".previewTable","模拟内容");await click("#cancelImport");
  await upload("xlsx");await at("#f-sheet").selectOption("1");await see("dialog strong","1 行");
  await click("#preview");await see(".previewTable","X-001");await click("#cancelImport");
  await see("#toast","已取消");
  await page.reload();await see(".pager","共 30 条");
  await upload("csv");await click("#preview");await wait("#confirmImport");
  assert.equal(await at(".previewTable tbody tr").count(),20);
  await see("#confirmImport","20 条");await shot("02-导入预览-1366");
  await click("#confirmImport");await see("#dialogTitle","部分导入");
  await shot("03-批次质量-1366");
  const exceptions=(await download("导出异常 CSV",".csv")).toString();
  assert(exceptions.includes("同来源同编号")&&exceptions.includes("无效日期"));
  await click("#viewBatch");await see(".pager","共 20 条");await click("#nextPage");
  await see(".pager","2 / 2");await at("#f-size").selectOption("20");await see(".pager","1 / 1");
  await click("#reset");await see(".pager","共 50 条");
  await at("#filters input[name=q]").fill("没有结果");await query(2);
  await at("#f-source").selectOption("模拟社区");await at("#f-split").selectOption("业务");
  await at("#f-status").selectOption("待标注");await at('[name="start"]').fill("2026-12-03");await query(1);
  await click(".gridList td:last-child button");await see("dialog","0005");
  await click("#openLabel");await wait("#reason");await click("#stage button:first-child");await click("#impact button:first-child");
  await at("#reason").fill("模拟浏览器验收，不计入评测");await click("#save");await see(".asidehead","1 / 20");
  await click("#nav button:nth-child(3)");await see(".stats","1 / 20");
  await click("#nav button:nth-child(4)");await see("main","0 / 7");
  await click("#nav button:nth-child(5)");
  for(const k of ["why","plan","check_result"])await at("#"+k).fill("模拟验收 "+k);
  assert((await download("保存并导出报告 ↓",".md")).toString().includes("模拟验收 check_result"));
  assert((await download("导出标注 CSV",".csv")).toString().includes("模拟浏览器验收"));
  page.once("dialog",d=>d.accept());
  await at("#file").setInputFiles(path.join(path.dirname(base),"InsightFlow.csv"));
  await see("#toast","已导入 0 条新标注");
  await click("#nav button:first-child");await click("#reset");await see(".pager","共 50 条");
  await page.setViewportSize({width:1920,height:1080});
  await shot("04-业务反馈-1920");
  await upload("xlsx");await shot("07-字段映射-1920");await click("#cancelImport");
  await upload("xlsx");await click("#preview");await see("#confirmImport","0 条");
  await click("#confirmImport");await see("#dialogTitle","未新增");await close();
  await upload("xlsx");await at("#f-sheet").selectOption("1");await see("dialog strong","1 行");
  await click("#preview");await see("#confirmImport","1 条");await click("#confirmImport");
  await see("#dialogTitle","全部导入");await close();await shot("05-历史记录-1920");
  await click("#showList");await see(".pager","共 51 条");
  await at("#f-size").selectOption("50");await see(".pager","1 / 2");
  await at("#filters input[name=q]").fill("不存在的验收搜索词");await query(0);await see(".empty","未找到");
  await click("#reset");await see(".pager","共 51 条");
  await page.setViewportSize({width:390,height:844});
  await shot("06-移动端");
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
  console.log("通过：双格式上传、选择工作表、取消、预览、确认、跨批去重、实际下载、组合查询、分页、业务标注、SQL、评测隔离、移动端宽度");
 }catch(e){
  await shot("调试");console.log((await page.locator("body").innerText()).slice(0,950));throw e;
 }finally{await browser.close()}
}
check().catch(e=>{console.error(e);process.exitCode=1});
