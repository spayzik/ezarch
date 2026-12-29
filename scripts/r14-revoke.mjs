/** Browser actions mutate the registry. Read probes use the exact same Local
 * cookie in memory. All post-revoke writes are negative security assertions. */
import assert from "node:assert/strict";
import {request} from "playwright";
import {readFile, writeFile, access} from "node:fs/promises";
import {resolve} from "node:path";
import {setTimeout as sleep} from "node:timers/promises";
const controls = [
  "read","write","history","document","document-search","search","old-contract",
  "field","svg","csv","xlsx","download","saved-scenario","financial-snapshot",
  "queue","job-log","assistant-cache","running-job","delayed-download","delayed-export",
  "active-tabs","block","history-back","fresh-session","old-session","object-narrowed","scope-cache"
];
const root="/api/v1/";
const stamp=()=>new Date().toISOString();
const button=(page,name)=>page.getByRole("button",{name,exact:true});
const deniedUI=page=>page.getByRole("heading",{name:"Вход в EzArch",exact:true});
const internal=name=>resolve(process.env.R13_PRIVATE,name);

export function coverage(proof){
 return controls.filter(key=>{
   const record=proof?.checks?.[key];
   return !(record && record.before && record.withdrawn && record.after && record.verified===true);
 });
}

export async function revoke({accounts, admin, roles, analyst, open, baseURL, evidence, changes, record}) {
 const proof={began:stamp(),checks:{},organization:"Механика",tabs:[]};
 const save=()=>writeFile(resolve(evidence,"revocation.json"),JSON.stringify(proof,null,2));
 const ok=(name,before,after,withdrawn,extra={})=>{
    assert(controls.includes(name)&&!proof.checks[name],"Duplicate or unknown check "+name);
    proof.checks[name]={before,after,withdrawn,verified:true,...extra};
 };
 const observe=async(page,role)=>{
   const response=await page.request.get("/auth/session");
   const session=await response.json();
   assert(session.local&&session.role===role);
   const state=(await page.request.get(root+"state")).json();
   const org=(await state).org;
   assert.equal(org.name,proof.organization);
   if(proof.revision)assert.equal(org.rev,proof.revision);
   proof.revision=org.rev;
   const api=await request.newContext({baseURL,storageState:await page.context().storageState(),
     extraHTTPHeaders:{"X-CSRF":session.csrf,Origin:baseURL.slice(0,-1)}});
   return api;
 };
 const before=async(api,path,confirm,body)=>{
   const response=await api.fetch(root+path,body?{method:"POST",data:body}:{});
   assert.equal(response.status(),200,"Positive "+path.split("/")[0]);
   assert.equal(response.headers()["cache-control"],"no-store");
   assert(await confirm(response),"Content "+path.split("/")[0]);
   return response;
 };
 const after=async(api,path,body)=>{
   const response=await api.fetch(root+path,body?{method:"POST",data:body}:{});
   assert.equal(response.status(),401,"Reissued "+path.split("/")[0]);
   assert.equal(response.headers()["cache-control"],"no-store");
   assert(!(response.headers()["content-disposition"]));
   const text=await response.text();
   assert(text.length<600 && !/purchasePrice|Сапфир|R13-CRM|CRM|DEMO-CRM|1С ERP|DealSystem|публикация|<svg/.test(text),"Exposed data");
   return response.status();
 };
 const sessionReady=async(p)=>{
   const response=await p.request.get("/auth/session");
   return response.status();
 };
 const roleChange=async(role,action,newRole)=>{
   const reply=admin.waitForResponse(r=>r.request().method()==="PUT"&&r.url().includes("/auth/local/users/"))
       .then(r=>{assert.equal(r.status(),200);return stamp()});
   await accounts.editUser(admin,role,action,newRole);
   return await reply;
 };
 const masked=async(page)=>{
    await deniedUI(page).waitFor();
    assert.equal(await page.locator(".answer,.registry,.localProfile,.scenarioTable,.instance,.portfolioTools,.documents").count(),0);
    assert(!/DealSystem|1С ERP|purchasePrice|Сапфир|R13-CRM|DEMO-CRM/.test(await page.locator("body").innerText()));
    return Date.now();
 };
 const hiddenTabs=async (tabs,withdrawn)=>{
    const elapsed=await Promise.all(tabs.map(async p=>Math.max(0,(await masked(p))-Date.parse(withdrawn))));
    proof.tabs.push({withdrawn,elapsedMs:elapsed});
    return elapsed;
 };
 try{
  // Document content and history are technical data, accessible to the analyst.
  await admin.goto("/settings");
  await analyst.goto("/systems/CRM?tab=docs");
  await button(analyst,"Добавить документ").click();
  const sheet=analyst.locator("dialog[open]");
  for(const [name,value] of Object.entries({title:"Сапфир",source:"DEMO-DOC",body:"Сапфир. Только для согласования."}))
    await sheet.locator("[name="+name+"]").fill(value);
  await button(sheet,"Сохранить документ").click();
  await analyst.waitForURL(/\/documents\//);
  const doc=new URL(analyst.url()).pathname.slice(1);
  const a=await observe(analyst,"analyst");
  const contains=s=>async r=>(await r.text()).includes(s);
  const rights=[
    ["read","state",contains("purchasePrice")],
    ["history","changes/"+changes.at(-1),async r=>!!(await r.json()).id],
    ["document",doc,contains("Сапфир")],
    ["document-search","documents?system=CRM&q="+encodeURIComponent("Сапфир"),contains("Сапфир")],
    ["search","search?q=purchasePrice",contains("purchasePrice")],
    ["old-contract","contracts?flow=F-A4&revision="+proof.revision,contains("purchasePrice")],
    ["field","fields/F-A4.purchasePrice",contains("purchasePrice")],
    ["svg","views/diagram",contains("<svg"),{revision:proof.revision,layout:{ESB:{x:0,y:0},CPQ:{x:300,y:0}},flows:["F-A4"]}],
  ];
  for(const [,path,test,body] of rights)await before(a,path,test,body);
  const switchAt=await roleChange("analyst","role","reader");
  await masked(analyst);
  for(const [key,path,,body] of rights)ok(key,200,await after(a,path,body),switchAt);
  ok("write","document created through form",await after(a,"documents",{title:"Недоступно",body:"Проверка",source:"TEST",system_id:"CRM"}),switchAt);
  await roleChange("analyst","role","analyst");
  await after(a,"state");
  await accounts.login(analyst,"analyst");
  assert.equal(await sessionReady(analyst),200);
  ok("fresh-session","analyst",200,switchAt);
  ok("old-session",200,await after(a,"state"),switchAt);
  await a.dispose();
  await save();

  // An unchanged role loses one field, without losing the other fields.
  await accounts.addUser(admin,"auditor");
  await admin.goto("/settings");
  const boxes=admin.getByRole("heading",{name:"Разрешённые домены"}).locator("..").getByRole("checkbox");
  await boxes.first().waitFor();
  for(const box of await boxes.all())await box.check();
  const saveScope=async()=>{
    const reply=admin.waitForResponse(r=>r.request().method()==="PUT"&&r.url().endsWith("/access")).then(r=>{assert.equal(r.status(),200);return stamp()});
    await button(admin,"Сохранить права").click();return reply;
  };
  await saveScope();
  const auditor=await open();await accounts.login(auditor,"auditor");
  await auditor.goto("/integrations/INT-142?flow=F-A4");
  await auditor.getByText("purchasePrice",{exact:true}).first().waitFor();
  const au=await observe(auditor,"auditor");
  await before(au,"fields/F-A4.purchasePrice",contains("purchasePrice"));
  await admin.getByLabel(/purchasePrice/).check();
  const narrowedAt=await saveScope();
  await auditor.getByText("purchasePrice",{exact:true}).first().waitFor({state:"detached"});
  await auditor.getByText("currencyCode",{exact:true}).first().waitFor();
  assert.equal(await sessionReady(auditor),200);
  assert.equal((await au.get(root+"fields/F-A4.purchasePrice")).status(),404);
  const scoped=await au.get(root+"state");
  assert(scoped.ok() && !(await scoped.text()).includes("purchasePrice") && (await scoped.text()).includes("currencyCode"));
  ok("object-narrowed",200,404,narrowedAt,{role:"auditor",elapsedMs:Date.now()-Date.parse(narrowedAt)});
  assert.equal((await (await au.get(root+"search?q=purchasePrice")).json()).length,0);
  ok("scope-cache","purchasePrice + currencyCode","currencyCode only",narrowedAt);
  await au.dispose();
  await save();

  // The financial grant carries primary amounts, snapshots and report files.
  const finance=roles.finance;
  const f=await observe(finance,"finance");
  const financeTab=await finance.context().newPage();
  const portfolio="portfolio?period=2024&kind=actual";
  await finance.goto("/"+portfolio);
  await financeTab.goto("/assistant");
  async function ask(input){
    await financeTab.locator("[name=tool]").selectOption("license_review");
    await financeTab.locator("[name=period]").fill("2024");
    await financeTab.locator("[name=query]").fill(input);
    const queued=financeTab.waitForResponse(r=>r.url().endsWith("/assistant")&&r.request().method()==="POST");
    await button(financeTab,"Выполнить").click();
    return (await (await queued).json()).id;
  }
  const done=await ask("R13-CRM-001");
  await financeTab.locator(".answer a").first().waitFor();
  const result=await (await f.get(root+"jobs/"+done)).json();
  assert.equal(result.status,"done");
  assert(result.result.facts.length && result.result.snapshot);
  const snapshot=new URL(result.result.snapshot,baseURL).searchParams.get("snapshot");
  const firstFile=await finance.getByRole("link",{name:/Скачать ещё раз/}).count();
  assert.equal(firstFile,0);
  const download=finance.waitForEvent("download");
  await button(finance,"Скачать XLSX").click();
  const workbook=await readFile(await (await download).path());
  assert.equal(workbook.subarray(0,2).toString(),"PK");
  const href=await finance.getByRole("link",{name:/Скачать ещё раз/}).getAttribute("href");
  const financeChecks=[
    ["csv","portfolio/export?period=2024&kind=actual&format=csv",contains("CRM")],
    ["xlsx","portfolio/export?period=2024&kind=actual&format=xlsx",async r=>(await r.body()).subarray(0,2).toString()==="PK"],
    ["download",href.replace(root,""),async r=>(await r.body()).equals(workbook)],
    ["saved-scenario","portfolio?period=2026",async r=>(await r.json()).plans.some(item=>item.plan.system==="CRM")],
    ["financial-snapshot","assistant/snapshots/"+snapshot,contains("R13-CRM-001")],
    ["queue","jobs?kind=assistant",async r=>(await r.json()).some(x=>x.id===done)],
    ["job-log","jobs/"+done+"/log",async r=>(await r.json()).some(x=>x.status==="done")],
    ["assistant-cache","jobs/"+done,contains("R13-CRM-001")],
  ];
  for(const [,path,test] of financeChecks)await before(f,path,test);
  await writeFile(internal("armed"),"");
  const running=await ask("R13-CRM-001");
  assert.notEqual(running,done);
  // Re-download the same file. The ASGI test wrapper waits after the
  // protected data are prepared and before the independent release check.
  const inflight=f.get(href,{timeout:70000});
  const generated=f.get(root+"portfolio/export?period=2024&kind=actual&format=csv",{timeout:70000});
  for(const marker of ["download","export","assistant"]){
    for(let i=0;i<500;i++){
      if(await access(internal(marker)).then(()=>true,()=>false))break;
      await sleep(50);
    }
    await access(internal(marker));
  }
  const pending=await (await f.get(root+"jobs/"+running)).json();
  assert.equal(pending.status,"running");
  const revokedAt=await roleChange("finance","role","reader");
  await writeFile(internal("released"),"");
  for(const [key,pendingFile] of [["delayed-download",inflight],["delayed-export",generated]]){
    const withheld=await pendingFile;
    assert.equal(withheld.status(),401);
    assert(!withheld.headers()["content-disposition"] && (await withheld.body()).length<300);
    ok(key,200,401,revokedAt,{releasedAt:stamp()});
  }
  const shutdown=hiddenTabs([finance,financeTab],revokedAt);
  for(const [key,path] of financeChecks)ok(key,200,await after(f,path),revokedAt);
  await after(f,"jobs/"+running);
  await shutdown;
  await roleChange("finance","role","finance");
  await after(f,"state");
  const restored=await open();await accounts.login(restored,"finance");
  const current=await (await restored.request.get(root+"jobs/"+running)).json();
  assert.equal(current.status,"cancelled");
  assert(!current.result?.facts);
  ok("running-job","running","cancelled",revokedAt);
  await f.dispose();
  await save();

  // Blocking is distinct from changing a role. Both tabs and history must
  // remain closed, including when an administrator re-enables that login.
  const reader=roles.reader;
  const second=await reader.context().newPage();
  // Both tabs need an actual protected predecessor, not about:blank.
  for(const tab of [reader,second]){
    await tab.goto("/systems/CRM");
    await tab.locator("main h1").filter({hasText:/^CRM$/}).first().waitFor();
    assert.match(await tab.locator("main").innerText(),/CRM/);
  }
  await reader.goto("/assistant");
  await reader.locator("[name=tool]").waitFor();
  await second.goto("/systems");
  await second.getByRole("heading",{name:"Системы",exact:true}).first().waitFor();
  const old=await observe(reader,"reader");
  await before(old,"state",contains("CRM"));
  const at=await roleChange("reader","disable");
  await record(32,admin,"Администратор заблокировал читателя");
  const tabs=await hiddenTabs([reader,second],at);
  ok("block",200,await after(old,"state"),at);
  ok("active-tabs","assistant + systems","login",at,{elapsedMs:tabs});
  for(const tab of [reader,second]){
    await tab.goBack({waitUntil:"commit"});
    assert.notEqual(tab.url(),"about:blank");
    await masked(tab);
  }
  ok("history-back","two open tabs","login",at);
  const surfaces=["/map?flow=F-A4","/systems/ERP","/integrations/INT-142?flow=F-A4","/data/F-A4.purchasePrice","/processes/1","/portfolio","/costs","/monitoring","/assistant","/review","/imports","/changes/"+changes.at(-1),"/settings"];
  for(const [index,target] of surfaces.entries()){
     const tab=index%2?reader:second;
     await tab.goto(target);
     await masked(tab);
  }
  await old.dispose();
  proof.surfaces=surfaces;
  proof.finished=stamp();
  assert.deepEqual(coverage(proof),[]);
  await save();
  return proof;
 }catch(error){
  await writeFile(internal("released"),"");
  await save();
  throw error;
 }
}
