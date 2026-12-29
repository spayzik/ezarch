/** Compare the initial dump exactly, preserve a divergent quarantined restore,
 * then confirm the late decisions against a second complete snapshot. */
import assert from "node:assert/strict";
import {resolve} from "node:path";
import {stat,writeFile} from "node:fs/promises";
import {request} from "playwright";

const {R13_PRIVATE,DB_NAME,DB_PORT,R13_RESTORED_PORT,PYTHON,EZ_ORIGIN}=process.env;
const root="/api/v1/";
const stamp=()=>new Date().toISOString();
const button=(page,name)=>page.getByRole("button",{name,exact:true});

async function lateInvoice(page){
 await page.goto("/costs?contract=R13-CRM-001&period=2024");
 await button(page,"Сверить несколько счетов").click();
 const form=page.locator("dialog[open]");
 for(const [index,invoice] of ["Q1-R13","Q2-R13","RETURN-R13"].entries()){
    if(index)await button(form,"Добавить счёт").click();
    await form.getByLabel("Код статьи факта").nth(index).fill(invoice);
    await form.getByLabel("Первичный документ").nth(index).fill("Счёт "+invoice);
 }
 await form.getByLabel("Документ сверки").fill("Сверка после копирования R14");
 await form.getByLabel("Затраты перехода, ₽ без НДС").fill("100000");
 await form.getByLabel("Месяц закрытого периода").fill("6");
 await button(form,"Предпросмотр сверки").click();
 await form.getByText(/700\s000/).first().waitFor();
 await button(form,"Зафиксировать сверку").click();
 await page.getByText(/закрыто месяцев с января: 6/).waitFor();
}

export async function recoverCopy({utility,launch,stop,record,accounts,open,contexts,evidence,point}){
 const started=Date.now();
 const file=resolve(R13_PRIVATE,"full.dump");
 const args=port=>["-h","127.0.0.1","-p",port,"-U","postgres"];
 const pg=(database,query)=>utility("psql",[...args(R13_RESTORED_PORT),"-At","-v","ON_ERROR_STOP=1","-d",database,"-c",query]).trim();
 const dump=path=>utility("pg_dump",[...args(DB_PORT),"-Fc","-f",path,DB_NAME]);
 const restore=(path,database)=>utility("pg_restore",[...args(R13_RESTORED_PORT),"--single-transaction","--exit-on-error","-d",database,path]);
 const compare=(database,release)=>JSON.parse(utility(PYTHON,["-c",
     'from apps.api.recovery import compare; import json,sys; print(json.dumps(compare(sys.argv[1],int(sys.argv[2]),sys.argv[3]=="yes")))',
     database,R13_RESTORED_PORT,release?"yes":"no"]));
 function quarantine(database){
    pg(database,"select quarantine_restore()");
    assert.equal(pg(database,"select count(*) from web_sessions"),"0");
    assert.equal(pg(database,"select count(*) from pending_downloads"),"0");
    assert.equal(pg(database,"select count(*) from restore_hold"),"1");
 }
 dump(file);
 const bytes=(await stat(file)).size;
 assert(bytes>0 && utility("pg_restore",["-l",file]).includes("web_sessions"));
 const firstSnapshot=Date.now();
 await record(36,null,"Полный дамп в закрытом временном каталоге",{bytes,ms:firstSnapshot-started});
 const t=Date.now();
 restore(file,DB_NAME);
 const check=JSON.parse(utility(PYTHON,["-c",`
import json,os,runpy
snapshot=runpy.run_path("scripts/r11-compare-db.py")["snapshot"]
first=snapshot(os.environ["DB_NAME"])
os.environ["DB_PORT"]=os.environ["R13_RESTORED_PORT"]
second=snapshot(os.environ["DB_NAME"])
if first!=second:raise RuntimeError("Restore mismatch")
print(json.dumps(dict(tables=len(first['tables']), sequences=len(first['sequences']),migration=first["migration"],schema=list(first["structure"]))))
`]));
 assert(check.tables>=30);
 const before=Number(pg(DB_NAME,"select count(*) from web_sessions"));
 assert(before>0);
 quarantine(DB_NAME);
 const initial=compare(DB_NAME,false);
 assert(initial.match&&!initial.released,"First isolated comparison");
 const firstRestoreMs=Date.now()-t;
 console.log("PASS isolated restoration with sessions cleared");
 await launch(DB_PORT);
 const admin=await open();
 await accounts.login(admin,"security");
 await admin.goto("/settings");
 await accounts.editUser(admin,"ops","reset");
 await accounts.editUser(admin,"sender","role","reader");
 await accounts.editUser(admin,"receiver","disable");
 const financial=await open();
 await accounts.login(financial,"finance");
 await lateInvoice(financial);
 const oldSession=await request.newContext({baseURL:EZ_ORIGIN,storageState:await financial.context().storageState()});
 assert.equal((await oldSession.get(root+"state")).status(),200);
 const operationsUntil=Date.now();
 for(const ctx of contexts.splice(0))await ctx.close();
 await stop();
 const late=compare(DB_NAME,true);
 assert(!late.match && !late.released);
 assert(late.differences.includes("principals")&&late.differences.includes("invoice_reconciliations"));
 assert.equal(pg(DB_NAME,"select count(*) from restore_hold"),"1");
 console.log("PASS divergent copy remains isolated");
 const sync=Date.now(), next=resolve(R13_PRIVATE,"fresh.dump"), verified="ezarch_test_verified";
 dump(next);
 utility("createdb",[...args(R13_RESTORED_PORT),verified]);
 restore(next,verified);
 quarantine(verified);
 const updated=compare(verified,true);
 assert(updated.match&&updated.released,"Second backup must match stopped source");
 assert.equal(pg(verified,"select count(*) from restore_hold"),"0");
 assert.equal(pg(verified,"select count(*) from web_sessions"),"0");
 const totalMs=Date.now()-sync;
 await record(37,null,"Восстановлены и сверены две версии в независимом кластере. Устаревшая копия закрыта.",{...check,ms:firstRestoreMs,invalidated:before,initial,late,updated,secondCopyMs:totalMs,lateWindowMs:operationsUntil-firstSnapshot,lostCommittedDecisions:0});
 await launch(R13_RESTORED_PORT,verified);
 assert.equal((await oldSession.get(root+"state")).status(),401);
 await oldSession.dispose();
 const analyst=await open();
 await accounts.login(analyst,"analyst");
 const manager=await open();
 await accounts.login(manager,"security");
 await manager.goto("/settings");
 const row=role=>manager.locator(".localUsers li").filter({has:manager.getByText(accounts.name(role),{exact:true})});
 await row("receiver").getByText(/Доступ закрыт/).waitFor();
 await row("sender").getByText(/Читатель/).first().waitFor();
 const ops=await open();await accounts.login(ops,"ops");
 const finance=await open();await accounts.login(finance,"finance");
 await finance.goto("/costs?contract=R13-CRM-001&period=2024");
 await finance.getByText(/700\s000/).first().waitFor();
 await button(finance,"Открыть сверку счетов").waitFor();
 await analyst.goto("/systems/CRM?tab=docs");
 await analyst.getByRole("link",{name:/Сапфир/}).waitFor();
 await button(analyst,"Добавить документ").click();
 const form=analyst.locator("dialog[open]");
 for(const [key,value] of Object.entries({title:"Контроль после восстановления",source:"DEMO-CHECK",body:"Контрольная запись на отдельном экземпляре"}))
   await form.locator("[name="+key+"]").fill(value);
 await button(form,"Сохранить документ").click();
 await analyst.getByRole("heading",{name:"Контроль после восстановления",exact:true}).waitFor();
 await analyst.reload();await analyst.getByRole("heading",{name:"Контроль после восстановления",exact:true}).waitFor();
 await analyst.goto(point);
 await analyst.getByText(/DEMO-SLA-03/).first().waitFor();
 await writeFile(resolve(evidence,"restore.json"),JSON.stringify({ended:stamp(),firstRestoreMs,totalMs,initial,late,updated,sessionsCleared:true,staleCopyHeld:true,oldSessionStatus:401,changedPassword:true,changedRole:true,disabled:true,reconciledRub:"700000",controlledWrite:true,lateWindowMs:operationsUntil-firstSnapshot,lostCommittedDecisions:0},null,2));
 await record(38,analyst,"Повторный вход, новое согласованное основание, роли, закрытый старый сеанс и контрольная запись проверены");
}
