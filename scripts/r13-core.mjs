/** A single interactive run in a fresh Local organization. Only infrastructure
 * health checks and backup comparison use connections outside the visible UI.
 * No cookies, passwords, DOM dumps or network traces are written as evidence.
 */
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { createServer } from "node:http";
import { readFile,writeFile,stat } from "node:fs/promises";
import { resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import {chromium} from "playwright";
import {localSession} from "./r13-browser-session.mjs";
const {EZ_ORIGIN, DB_PORT,R13_RESTORED_PORT,DB_NAME, R13_TEST_PORT,PYTHON,R13_PRIVATE}=process.env;
const mode=process.env.R13_MODE||"CORE";
const baseURL=EZ_ORIGIN+"/";
assert.equal(DB_NAME,"ezarch_test_path");
assert.equal(EZ_ORIGIN,"http://127.0.0.1:"+R13_TEST_PORT);
assert.notEqual(DB_PORT,R13_RESTORED_PORT);
assert(R13_PRIVATE && process.argv[2]);
const evidence=resolve(process.argv[2]);
const accounts=localSession(baseURL);
const steps=[],changes=[],contexts=[],errors=[];
function revision(){
 try{return execFileSync("git",["rev-parse","HEAD"],{encoding:"utf8",stdio:["ignore","pipe","ignore"]}).trim();}catch{return null;}
}
const sha=revision();
const expected=38;
let phase="startup", browser;
const children=[];
async function launch(port) {
  const env={...process.env,DB_PORT:port};
  for(const args of [["-m","uvicorn","apps.api.main:app","--no-access-log","--port",R13_TEST_PORT],["-m","apps.api.worker"]]){
    const child=spawn(PYTHON,args,{env,cwd:R13_PRIVATE,stdio:["ignore","ignore","inherit"]});
    children.push(child);
  }
  for(let n=0;n<150;n++){
    if(children.some(c=>c.exitCode!==null))throw Error("Server failed to start");
    try{
      const response=await fetch(baseURL+"api/v1/ready",{signal:AbortSignal.timeout(2000)});
      if(response.ok && (await response.json()).ok===1) return;
    } catch {}
    await sleep(350);
  }
  throw Error("Readiness timeout");
}
async function stop() {
 const codes=await Promise.all(children.splice(0).map(async p=>{
  if(p.exitCode!==null) return p.exitCode;
  const exit=once(p,"exit");
  p.kill("SIGTERM");
  const [code,signal]=await exit;
  // Uvicorn propagates its handled TERM after lifespan shutdown.
  return code===null&&signal==="SIGTERM"&&p.spawnargs.includes("uvicorn")?0:code;
 }));
 assert(codes.every(code=>code===0),"Graceful shutdown");
}
async function open(){
 const ctx=await browser.newContext({baseURL,viewport:{width:1440,height:900},timezoneId:"UTC",reducedMotion:"reduce"});
 ctx.setDefaultTimeout(45000);
 ctx.on("request",r=>{if(r.headers()["x-demo"])errors.push("demo header")});
 ctx.on("page",p=>p.on("pageerror",err=>errors.push(err.name)));
 contexts.push(ctx);
 return ctx.newPage();
}
const stamp=()=>new Date().toISOString();
// R12.2 and R13 have different orders. Keep an independent observation
// sequence instead of inferring any of these results from a green CI job.
const original=[];
const sequence=[
  "Вход администратора","Создание организации","Назначение ролей","Импорт CSV",
  "Второй источник","Дубли","Конфликт владельцев","Ответ получателя",
  "ERP, ESB, CRM, DealSystem","Описание Price","Сопоставление","Две подписи","Публикация",
  "Карта A4","Путь к A3","Влияние типа поля","Замена CRM","Договор","Лицензии",
  "Потенциал","Частичные счета","Частичное подтверждение","Корректировка и отмена",
  "Отказ ESB","Открытие инцидента","Процесс и SLA","Восстановление ESB","Вопрос AI",
  "Переход на карту","Ограниченная роль","Отзыв","Открытые вкладки и поверхности",
  "Перезапуск","Данные после запуска","Восстановление отдельного экземпляра",
];
const from38={3:1,4:2,6:3,9:4,10:7,12:11,13:12,14:13,15:14,20:20,21:22,23:23,26:25,27:26,28:27,29:28,30:29,32:31,33:32,34:33,35:34,38:35};
function observe(step,action,refs=[],screens=[],ids={},limit=""){
  assert.equal(step,original.length+1,"Historical journey must stay ordered");
  original.push({step,title:sequence[step-1],action,status:limit?"PARTIAL":"PASS",at:stamp(),refs,screens,ids,limit});
}
async function evidenceShot(page,name){
 await page.screenshot({path:resolve(evidence,name),quality:82});
 return name;
}
const exact=(page,name)=>page.getByRole("button",{name,exact:true});
const heading=(page,name)=>page.getByRole("heading",{name,exact:true});
const dialog=page=>page.locator("dialog[open]");
const comparison=page=>page.locator(".comparison");
const queue=page=>page.locator(".queue > div").first();
async function record(number,page,action,ids={}){
 assert.equal(number,steps.length+1);
 const item={step:number,action,at:stamp(),ids};
 if(page){
    item.screen=String(number).padStart(2,"0")+".jpg";
    item.path=new URL(page.url()).pathname;
    await page.evaluate(()=>document.fonts.ready);
    await page.screenshot({path:resolve(evidence,item.screen),quality:82,mask:[page.locator('input[type=password]:not(:placeholder-shown),input[name=token]')],maskColor:"#edf1f8"});
 }
 steps.push(item);
 const old=from38[number];
 if(old){
   const links=number===38?[36,37,38]:number===23?[22,23]:[number];
   const limitation=number===33?"Две вкладки и переходы по защищённым страницам. API, кеши, очереди и все варианты экспорта после отзыва требуют отдельных серверных тестов.":"";
   observe(old,action,links,item.screen?[item.screen]:[],ids,limitation);
 }
 console.log("PASS",number,action);
 await flush();
}
async function flush(){
 const legacy=sequence.map((title,i)=>original[i]||{step:i+1,title,status:errors.length&&i===original.length?"FAIL":"NOT_RUN"});
 const totals=Object.fromEntries(["PASS","PARTIAL","FAIL","NOT_RUN"].map(status=>[status,legacy.filter(row=>row.status===status).length]));
 await writeFile(resolve(evidence,"route35.json"),JSON.stringify({mode,sha,organization:"Механика",source:"route.json",totals,steps:legacy,complete:totals.PASS===sequence.length&&!errors.length},null,2));
 await writeFile(resolve(evidence,"route.json"),JSON.stringify({mode,sha,steps,changes,errors,phase,complete:steps.length===expected&&!errors.length},null,2));
}
async function signed(author,roles,mark=false){
 await author.waitForURL(/\/changes\/\d+$/);
 const id=Number(new URL(author.url()).pathname.split("/").at(-1));
 const target="/changes/"+id;
 const move=async (page,label,action)=>{
   const response=page.waitForResponse(r=>new URL(r.url()).pathname==="/api/v1"+target+"/"+action&&r.request().method()==="POST");
   await exact(page,label).click();
   assert((await response).ok(),"Approval transition "+action);
 };
 await move(author,"Отправить","submit");
 await heading(author,"№ "+id+" · На согласовании").waitFor();
 for(const actor of [roles.sender,roles.receiver]){
   await actor.goto(target);
   await move(actor,"Согласовать","review");
 }
 await roles.architect.goto(target);
 await heading(roles.architect,"№ "+id+" · Согласован").waitFor();
 if(mark)await record(13,roles.architect,"Две подписи от разных сотрудников",{id});
 await move(roles.architect,"Опубликовать","publish");
 await heading(roles.architect,"№ "+id+" · Опубликован").waitFor();
 changes.push(id);
 if(mark)await record(14,roles.architect,"Архитектор опубликовал правило",{id});
 return id;
}
const file=(name,text)=>({name,mimeType:"text/csv",buffer:Buffer.from(text)});
const ownerCode="R13-INV";
async function inventory(analyst,roles){
 const page=analyst;
 const code=ownerCode;
 const name="Система подготовки заказов";
 const operation="/r13/orders";
 const suffix="r13";
 const initialOwner="Сбыт", finalOwner="Группа продаж", conflictingOwner="Склад";
 const systemUrl="/systems/"+code;
 phase="import";
 await page.goto("/imports");
 const source=(await readFile("fixtures/systems.csv","utf8")).replace("owner_group","Ответственный за систему").trimEnd()+"\n"+[code,name,"Проверка","Продажи",initialOwner,""].join(",");
 await page.locator("input[type=file]").setInputFiles(file("systems.csv",source));
 await exact(page,"Сопоставить листы и поля").click();
 await heading(page,"Сопоставление таблиц").waitFor();
 await record(7,page,"Загружен CSV с семью системами");
 await page.locator(".importLayout").getByRole("combobox",{name:"Владелец",exact:true}).selectOption("Ответственный за систему");
 await exact(page,"Проверить").click();
 await page.getByText("Изменений · 7",{exact:true}).waitFor();
 await record(8,page,"Именованная колонка сопоставлена с группой владельца");
 await exact(page,"Создать проект").click();
 const inventory=await signed(page,roles);
 await page.goto(systemUrl);
 await page.getByText(initialOwner,{exact:true}).waitFor();
 await record(9,page,"Проверен утверждённый владелец импортированной системы",{inventory,code});
async function tools(page) {
  const opener = exact(page, "Источники и анкеты");
  if (
    (await opener.isVisible()) &&
    (await opener.getAttribute("aria-expanded")) !== "true"
  ) {
    await opener.click();
  }
}

async function importOpenApi(page, source) {
  await tools(page);
  await exact(page, "Загрузить файл").click();
  const sheet = dialog(page);
  await sheet.getByLabel("Тип источника").selectOption("openapi");
  const response = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" &&
      new URL(r.url()).pathname === "/api/v1/sources/openapi",
  );
  await sheet.locator('input[type="file"]').setInputFiles({
    name: code + ".openapi.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(source)),
  });
  const result = await response;
  assert(
    result.ok(),
    "OpenAPI · " + result.status() + " · " + (await result.text()),
  );
  await sheet.waitFor({ state: "hidden" });
  return await result.json();
}

async function survey(page, proposedName, owner) {
  await tools(page);
  await exact(page, "Начать с анкеты владельца").click();
  const sheet = dialog(page);
  await sheet.getByLabel("Код", { exact: true }).fill(code);
  await sheet.getByLabel("Система", { exact: true }).fill(proposedName);
  await sheet
    .getByLabel("Назначение", { exact: true })
    .fill("Синтетическое контрольное свидетельство");
  await sheet.getByLabel("Группа владельца", { exact: true }).fill(owner);
  if(owner===finalOwner)await sheet.locator("[name=peer]").fill("ERP");
  await sheet.getByLabel("Домен", { exact: true }).fill("Проверка");
  await exact(sheet, "Передать анкету").click();
  await sheet.waitFor({ state: "hidden" });
  await queue(page)
    .getByRole("button")
    .filter({ hasText: proposedName })
    .waitFor();
}

  await analyst.goto("/review");
  const spec = {
    source: code.toLowerCase(),
    environment: "TEST",
    openapi: "3.1.0",
    info: { title: name, version: "1.0.0" },
    paths: {
      [operation]: {
        get: {
          operationId: "evidence-" + suffix,
          "x-sender": code,
          responses: { 200: { description: "Synthetic evidence" } },
        },
      },
    },
  };
  assert.equal(await importOpenApi(analyst, spec), 1);
  assert.equal(await importOpenApi(analyst, spec), 0);
  const specification = queue(analyst)
    .getByRole("button")
    .filter({ hasText: "GET " + operation });
  assert.equal(await specification.count(), 1);
  await specification.click();
  await comparison(analyst)
    .getByText(new RegExp("Заявленный интерфейс · " + code))
    .first()
    .waitFor();
  await analyst.screenshot({path:resolve(evidence,"spec.jpg")});
  console.log(
    "PASS OpenAPI TEST · Одно свидетельство, при повторе новых строк 0",
  );

  observe(5,"Импорт OpenAPI TEST, проверен повтор без новых предложений",[9],["spec.jpg"],{operation});
  phase="duplicate";
  await page.goto("/imports");
  await page.locator("input[type=file]").setInputFiles(file("systems.csv","external_id,name,domain,purpose,owner_group\nR13-DUP,1С ERP,Учёт,Сомнительная копия,ERP"));
  await exact(page,"Проверить").click();
  await page.getByText("Изменений · 1",{exact:true}).waitFor();
  const dup=page.locator(".importSelection label").filter({hasText:"R13-DUP"});
  await dup.getByText(/Возможный дубль/).waitFor();
  assert.equal(await dup.getByRole("checkbox").isChecked(),false);
  await page.screenshot({path:resolve(evidence,"duplicate.jpg")});
  observe(6,"Совпадающая карточка не включена в проект автоматически",[9],["duplicate.jpg"],{code:"R13-DUP"});
  await analyst.goto("/review");
  await analyst.locator(".queue").first().waitFor();
  phase = "Сверка двух конфликтующих анкет";
  const accepted = name + " · подтверждённая анкета";
  const rejected = name + " · неподтверждённая анкета";
  await survey(analyst, accepted, finalOwner);
  await survey(analyst, rejected, conflictingOwner);
  const proposal = (title) =>
    queue(analyst).getByRole("button").filter({ hasText: title });
  await proposal(rejected).click();
  await comparison(analyst)
    .getByRole("heading", { name: "Конфликт владельцев · " + code })
    .waitFor();
  await comparison(analyst)
    .getByText(/Отклоните неверные анкеты/)
    .waitFor();
  assert.equal(
    await comparison(analyst)
      .getByRole("button", { name: /^Предложить владельца/ })
      .count(),
    0,
  );
  await analyst.screenshot({path:resolve(evidence,"owner-conflict.jpg")});
  await comparison(analyst)
    .getByLabel("Комментарий")
    .fill("Контроль: нет подтверждения от организации");
  await exact(comparison(analyst), "Отклонить").click();
  await proposal(rejected).waitFor({ state: "hidden" });
  await proposal(accepted).click();
  await comparison(analyst)
    .getByRole("link", { name: "Опубликовано · " + initialOwner })
    .waitFor();
  await comparison(analyst)
    .getByLabel("Комментарий")
    .fill("Контроль: представитель организации подтвердил группу");
  await exact(
    comparison(analyst),
    "Предложить владельца · " + finalOwner,
  ).click();
  await analyst.waitForURL(/\/changes\/\d+$/);
  const ownerDraft = analyst.url();

  phase = "Публикация решения и проверка карточки";
  await analyst.goto(systemUrl);
  await analyst.getByText(initialOwner, { exact: true }).waitFor();
  assert.equal(await analyst.getByText(finalOwner, { exact: true }).count(), 0);
  await analyst.goto(ownerDraft);
  const change = await signed(analyst, roles);
  await analyst.goto(systemUrl);
  await analyst.getByText(finalOwner, { exact: true }).waitFor();
  assert.equal(
    await analyst.getByText(initialOwner, { exact: true }).count(),
    0,
  );
  await record(10,page,"Загружен второй источник, проверен повтор, противоречащая анкета отклонена, владелец согласован",{change,code});
  phase="peer";
  await page.goto("/map?layer=observations");
  const route=ctx=>ctx.locator("section").filter({hasText:code}).filter({hasText:"ERP"}).last();
  await exact(route(page),"Запросить ответ получателя").click();
  await route(page).getByText("Ожидается ответ").waitFor();
  await roles.receiver.goto("/map?layer=observations");
  await route(roles.receiver).locator("[name=note]").fill("Подтверждаю получение заявки, требуется проверка состава");
  await exact(route(roles.receiver),"Отправить ответ").click();
  await route(roles.receiver).getByText("Получатель подтвердил").waitFor();
  await roles.receiver.screenshot({path:resolve(evidence,"peer.jpg")});
  observe(8,"Получатель отдельно подтвердил маршрут из анкеты",[10],["peer.jpg"],{code});
  const cards=[];
  for(const [id,title] of [["ERP","1С ERP"],["ESB","Шина ESB"],["CRM","CRM"],["CPQ","DealSystem"]]){
    await page.goto("/systems/"+id);
    await heading(page,title).first().waitFor();
    await page.locator(".subtitle code").filter({hasText:new RegExp("^"+id+"$")}).first().waitFor();
    cards.push(await evidenceShot(page,"card-"+id+".jpg"));
  }
  observe(9,"Открыты четыре карточки, сверены названия и коды",[9],cards,{systems:["ERP","ESB","CRM","CPQ"]});
  console.log("PASS independent recipient and unchecked duplicate");

}
async function architecture(page,roles){
 phase="route import";
 const files=await Promise.all(["flows","fields","mapping"].map(async k=>{
  const csv=(await readFile("fixtures/"+k+".csv","utf8")).replace(/^(?:FLD-31|FLD-41|M3),.*[\r\n]+/gm,"");
  assert(!csv.includes("purchasePrice"));
  return file(k+".csv",csv);
 }));
 async function upload(count){
   await page.goto("/imports");
   await page.locator("input[type=file]").setInputFiles(files);
   await exact(page,"Проверить").click();
   await page.getByText("Изменений · "+count,{exact:true}).waitFor();
 }
 await upload(19);
 await exact(page,"Создать проект").click();
 await signed(page,roles);
 await upload(0);
 phase="manual integration";
 await page.goto("/integrations");
 await exact(page,"Создать обмен").click();
 const sheet=dialog(page);
 await sheet.locator("[name=sender]").selectOption("CRM");
 await sheet.locator("[name=receiver]").selectOption("ERP");
 for(const [k,v] of Object.entries({external_id:"F-J1",interaction_id:"INT-J",interaction_name:"Расчёт скидки",local_code:"J1",label:"Запрос скидки",owner_group:"Продажи"}))await sheet.locator("[name="+k+"]").fill(v);
 await exact(sheet,"Сохранить проект").click();
 const flowChange=await signed(page,roles);
 await page.goto("/integrations/INT-J?flow=F-J1");
 await heading(page,"Расчёт скидки").waitFor();
 await record(11,page,"Создан и опубликован новый поток CRM → ERP",{flowChange});
 phase="manual fields";
 for(const [flow,path] of [["F-A3","Price"],["F-A4","purchasePrice"]]){
   await page.goto("/integrations/INT-142?flow="+flow);
   await exact(page,"Предложить новую версию").click();
   await sheet.locator("[name=path]").fill(path);
   await sheet.locator("[name=contract_version]").fill("2.2");
   await sheet.locator("[name=type]").fill("Decimal(18,2)");
   await sheet.locator("[name=master_id]").selectOption("ERP");
   await sheet.locator("[name=required]").selectOption("true");
   if(path==="Price"){
     observe(10,"Вручную введены имя, тип, обязательность, мастер и версия поля Price",[11], [await evidenceShot(page,"price-definition.jpg")],{flow,path});
   }
   await exact(sheet,"Создать проект версии").click();
   await signed(page,roles);
 }
 await page.goto("/integrations/INT-142?flow=F-A4");
 await exact(page,"Сопоставить поля").click();
 await sheet.locator("[name=source_field]").selectOption("F-A3.Price");
 await sheet.locator("[name=target_field]").selectOption("F-A4.purchasePrice");
 await sheet.locator("[name=external_id]").fill("M3");
 await sheet.locator("[name=rule]").fill("Без округления");
 await record(12,page,"Вручную созданы Price, purchasePrice и заполнено новое правило M3");
 await exact(sheet,"Создать проект правила").click();
 await signed(page,roles,true);
 phase="lineage";
 await page.goto("/map?flow=F-A4");
 await page.locator(".steps button.chosen").getByText("A4").waitFor();
 await record(15,page,"Выбран шаг A4 на карте");
 await page.locator(".inspector .primary").click();
 await page.getByText("Price",{exact:true}).first().click();
 await heading(page,"Price").waitFor();
 const sourceUrl=page.url();
 await page.getByText("На карте",{exact:true}).click();
 await page.waitForURL(/flow=F-A3/);
 await page.locator(".steps button.chosen").getByText("A3").waitFor();
 observe(15,"Из выделенного шага A4 открыт источник Price и его маршрут A3",[15],[await evidenceShot(page,"source-A3.jpg")]);
 await page.goto(sourceUrl);
 await heading(page,"Price").waitFor();
 await page.getByText("Проверить смену типа",{exact:true}).click();
 await page.locator("[name=target_type]").fill("String");
 await page.getByText("Рассчитать влияние",{exact:true}).click();
 await dialog(page).getByText(/purchasePrice/).first().waitFor();
 await page.screenshot({path:resolve(evidence,"field-impact.jpg")});
 observe(16,"Смена типа Price затрагивает purchasePrice",[15],["field-impact.jpg"]);
 await page.keyboard.press("Escape");
 await page.getByText("На карте",{exact:true}).click();
 await page.waitForURL(/flow=F-A3/);
 await page.locator(".steps button.chosen").getByText("A3").waitFor();
 await record(16,page,"От получателя A4 к Price в A3, проверено влияние изменения типа");
}
async function main(){
 await launch(DB_PORT);
 browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
 const admin=await open();
 await admin.goto("/login");
 await heading(admin,"Первый администратор").waitFor();
 await record(1,admin,"Первый запуск после миграций на чистом PostgreSQL");
 await accounts.bootstrap(admin);
 await record(2,admin,"Создан первый администратор");
 await accounts.logout(admin);
 await accounts.login(admin,"security");
 await record(3,admin,"Вход с новым паролем администратора");
 await accounts.addUser(admin,"analyst");
 const analyst=await open();
 await accounts.login(analyst,"analyst");
 await accounts.createOrg(analyst);
 await record(4,analyst,"Аналитик создал организацию «Механика»");
 await admin.goto("/settings");
 const roles={};
 for(const role of ["sender","receiver","architect","finance","director","ops","reader"]){
   await accounts.addUser(admin,role);
 }
 await record(5,admin,"Заведены восемь сотрудников");
 for(const batch of [["sender","receiver"],["architect","finance"],["director","ops"],["reader"]]){
   await Promise.all(batch.map(async role=>{
      roles[role]=await open();
      await accounts.login(roles[role],role);
   }));
 }
 await record(6,admin,"Выполнены независимые входы назначенных сотрудников");
 await inventory(analyst,roles);
 await architecture(analyst,roles);
 await scenario(roles.director,true);
 await complete(admin,analyst,roles);
 phase="complete";
 assert.equal(steps.length,expected);
 assert.equal(original.length,sequence.length);
 console.log("::notice title=Original route::"+JSON.stringify(Object.fromEntries(["PASS","PARTIAL"].map(s=>[s,original.filter(r=>r.status===s).length]))));
 assert.deepEqual(errors,[]);
 console.log("::notice title=Standalone browser::"+mode+" "+steps.length+"/38, "+changes.length+" independent approvals and publications");
}
const code="R13-CRM-001", suffix="R13", y=2024;
async function finance(page){
 phase="finance";
 const path=v=>new URL(v,baseURL).href;
 const dialog=()=>page.locator("dialog[open]");
 const amountText=a=>new RegExp(a.replace(/ /g,"\\s"));
  const licenses = path(`costs?contract=${code}&period=${y}`);
  await page.goto(licenses);
  await page
    .getByRole("button", { name: "Зарегистрировать договор", exact: true })
    .click();
  const registration = dialog();
  const terms = {
    system: "CRM",
    contract: code,
    publisher: "Контроль R12",
    paid_seats: "500",
    min_seats: "400",
    reserved_seats: "0",
    active_unique_90d: "310",
    annual_unit_price_rub: "16000",
    as_of: `${y}-03-16`,
    renewal: `${y + 1}-01-01`,
    review_by: `${y}-10-01`,
    permission_source: "Контрольный договор R12",
  };
  for (const [field, value] of Object.entries(terms))
    await registration.locator(`[name="${field}"]`).fill(value);
  await record(19,page,"Введены реквизиты договора",{code});
  await registration.locator('[name="coverage"]').selectOption("complete");
  await registration.locator('[name="can_reduce"]').selectOption("true");
  await registration
    .getByRole("button", { name: "Зарегистрировать", exact: true })
    .click();
  await page
    .getByRole("heading", { name: code + " · CRM", exact: true })
    .waitFor();

  observe(18,"Договор зарегистрирован для CRM",[19],[await evidenceShot(page,"agreement.jpg")],{code});
  await page.getByText(/К сокращению не более 100/).waitFor();
  observe(19,"Условия лицензирования подтверждены на карточке вместе с договором",[19],["agreement.jpg"],{code});
  await page.getByText(amountText("1 600 000")).first().waitFor();
  const confirmed=page.locator("div").filter({hasText:/^Подтверждено/}).last();
  await confirmed.getByRole("heading",{name:/^0[\s,0]*₽/}).waitFor();
  await record(20,page,"Опубликован договор на 500 мест, потенциал 1 600 000 ₽",{code});
  async function expense({ ref, amount, from, until, correction }) {
    await page.goto(path(`portfolio?period=${y}&kind=actual`));
    await page
      .getByRole("button", { name: "Добавить статью расходов" })
      .click();
    const sheet = dialog();
    await sheet
      .getByLabel("Уникальный номер строки", { exact: true })
      .fill(ref);
    await sheet.getByLabel("Номер договора в реестре").fill(code);
    await sheet.getByLabel("Поставщик").fill("Контроль R12");
    await sheet.getByLabel("Категория").selectOption("license");
    await sheet.getByLabel("Сумма с НДС").fill(amount);
    await sheet.locator('input[name="share_CRM"]').fill("100");
    await sheet
      .getByRole("button", { name: "Реквизиты счёта и корректировки" })
      .click();
    await sheet.getByLabel("Начало периода счёта").fill(from);
    await sheet.getByLabel("Конец периода счёта").fill(until);
    await sheet
      .getByLabel("Первичный документ", { exact: true })
      .fill("Счёт " + ref);
    if (correction) {
      await sheet
        .getByLabel("Вид корректировки", { exact: true })
        .selectOption("credit");
      await sheet
        .getByLabel("Уникальный номер исходной строки")
        .fill(correction);
    }
    await sheet.getByRole("button", { name: "Учесть расходы" }).click();
    await page.getByText(/^Учтено без НДС/).waitFor();
  }
  const first = "Q1-" + suffix, second = "Q2-" + suffix;
  const refund = "RETURN-" + suffix;
  const from = `${y}-01-01`,
    until = `${y}-03-31`;
  await expense({ ref: first, amount: "1600000", from, until });
  await expense({ ref: second, amount: "1650000", from: `${y}-04-01`, until:`${y}-06-30` });
  await page.goto(licenses);
  await page.getByRole("button", { name: "Сверить несколько счетов" }).click();
  let sheet = dialog();
  await sheet.getByLabel("Код статьи факта").fill(first);
  await sheet.getByLabel("Первичный документ").fill("Счёт " + first);
  await exact(sheet,"Добавить счёт").click();
  await sheet.getByLabel("Код статьи факта").nth(1).fill(second);
  await sheet.getByLabel("Первичный документ").nth(1).fill("Счёт "+second);
  observe(21,"Две отдельные статьи за I и II кварталы введены через формы и распределены на договор",[20],[await evidenceShot(page,"invoices.jpg")],{first,second});
  await sheet
    .getByLabel("Документ сверки")
    .fill("Промежуточный протокол " + suffix);
  await sheet.getByLabel("Затраты перехода, ₽ без НДС").fill("100000");
  await sheet.getByLabel("Месяц закрытого периода").fill("6");
  await sheet.getByRole("button", { name: "Предпросмотр сверки" }).click();
  await sheet.getByText(amountText("650 000")).waitFor();
  await sheet.getByRole("button", { name: "Зафиксировать сверку" }).click();
  await page.getByText(/закрыто месяцев с января: 6/).waitFor();

  await record(21,page,"Закрыты шесть месяцев, подтверждено 650 000 ₽",{first});
  await expense({
    ref: refund,
    amount: "50000",
    from,
    until,
    correction: first,
  });
  await page.goto(licenses);
  await page.getByText(/Сумма исключена из подтверждённой экономии/).waitFor();
  await page.getByRole("button", { name: "Открыть сверку счетов" }).click();
  sheet = dialog();
  await sheet
    .getByRole("button", { name: "Пересмотреть состав счетов" })
    .click();
  await sheet.getByLabel("Код статьи факта").nth(1).waitFor();
  assert.deepEqual(await sheet.getByLabel("Код статьи факта").evaluateAll(nodes=>nodes.map(n=>n.value).sort()),[first,second]);
  await sheet
    .getByRole("button", { name: "Добавить счёт", exact: true })
    .click();
  await sheet.getByLabel("Код статьи факта").nth(2).fill(refund);
  await sheet
    .getByLabel("Первичный документ")
    .nth(2)
    .fill("Счёт " + refund);
  await sheet.getByLabel("Основание пересмотра").fill("Подтверждён возврат");
  await sheet.getByRole("button", { name: "Предпросмотр сверки" }).click();
  await sheet.getByText(amountText("700 000")).waitFor();
  await sheet.getByRole("button", { name: "Зафиксировать сверку" }).click();
  await page.getByText(amountText("700 000")).first().waitFor();
  await page.getByRole("button", { name: "Открыть сверку счетов" }).click();
  await record(22,page,"Подтверждён возврат и пересмотр до 700 000 ₽",{refund});
  await dialog().getByLabel("Причина отмены").fill("Контроль возврата");
  await dialog().getByRole("button", { name: "Отменить сверку" }).click();
  await page
    .getByRole("button", { name: "Сверить несколько счетов" })
    .waitFor();

 await confirmed.getByRole("heading",{name:/^0[\s,0]*₽/}).waitFor();
 await record(23,page,"Подтверждение отменено, доступна новая сверка");
}
async function scenario(page,initial=false){phase="scenario";
  const due=initial?"2027-03-01":"2027-05-01";
  const basis=initial?"DEMO-CRM-02":"DEMO-CRM-03";
  await page.goto("/portfolio");
  await page.selectOption("[name=original]", "CRM");
  await page.selectOption("[name=alternative]", "CPQ");
  const click = (name) =>
    page.getByRole("button", { name, exact: true }).click();
  await click("Подготовить сценарий");
  const form = page
    .locator("form")
    .filter({ has: page.locator("[name=horizon]") });
  for (const [name, value] of Object.entries({
    horizon: "3",
    migration: "1500000",
    parallel: initial?"150000":"100000",
    retirement: "500000",
    extra_annual: "250000",
    owner: "Архитектура продаж",
    due,
    document: basis,
    rationale: "Проверить переход сделок на единый конфигуратор",
  })) {
    await form.locator('[name="' + name + '"]').fill(value);
  }
  await click("Рассчитать вариант");
  await page.locator(".scenarioTable").first().waitFor();
  if(!initial)await record(24,page,"Рассчитан сценарий перехода CRM в DealSystem");
  await click("Сохранить вариант");
  const plan = page
    .getByRole("button", { name: /Вариант №.*CRM → CPQ/ }).filter({hasText:due})
    .first();
  await plan.waitFor();
  await page.reload();
  await plan.click();
  await page
    .locator("dialog[open]")
    .getByText(new RegExp(basis))
    .first()
    .waitFor();

 await dialog(page).locator(".scenarioTable").getByText(/B1/).first().waitFor();
 if(initial){
    observe(17,"Сохранён и повторно открыт первый сценарий замены CRM на DealSystem",[16],[await evidenceShot(page,"crm-before-finance.jpg")],{basis,due});
    await page.keyboard.press("Escape");
    return;
 }
 await record(25,page,"После перезагрузки видны сохранённые последствия замены и поток B1");
}
async function createProcess(page){
 phase="process";
 const name="Проверка заказа R13";
 const click=(p,name)=>exact(p,name).click(),dialog=page.getByRole("dialog"),input=(form,key)=>form.locator("[name="+key+"]");
  await page.goto("/systems");
  await page
    .getByRole("navigation", { name: "Архитектура" })
    .getByRole("link", { name: "Бизнес-процессы", exact: true })
    .click();
  await page.waitForURL(/\/processes$/);
  await click(page, "Создать процесс");
  for (const [field, value] of Object.entries({
    name,
    department: "Сбыт",
    domain: "Продажи",
    owner: "Руководитель",
    documentation: "DEMO-SLA-03",
    sla: "99,90 %",
    rpo: "0",
    rto: "60",
    systems: "ERP, ESB",
    flows: "F-A2, F-A3",
  }))
    await input(dialog, field).fill(value);
  await input(dialog, "status").selectOption("Действует");
  await page.keyboard.press("Escape");
  await click(page, "Создать процесс");
  assert.equal(await input(dialog, "name").inputValue(), name);

  await click(dialog, "Сохранить процесс");
  await page.getByRole("heading", { name, exact: true }).waitFor();
  const original = page.url();
  await record(17,page,"Создан процесс и записаны SLA, RTO, RPO",{process: new URL(original).pathname});
  await page.getByRole("tab", { name: "Связи" }).click();
  await page.getByRole("link", { name: /ERP → ESB · F-A3/ }).waitFor();
  await page.locator('.processPage a[href^="/data/"]').first().waitFor();

 await record(18,page,"Из процесса доступен маршрут ERP → ESB и его поля");
 return original;
}
// The two test adapters never connect outside loopback. The operator records
// the observed state via the normal incident form, not via a data API.
function loopbackAdapter() {
  let port=0;
  let server;
  return {
    async start(){
      server=createServer((req,res)=>{
        if(req.url!=="/price"){res.writeHead(404).end();return;}
        res.setHeader("Connection","close");
        res.end(JSON.stringify({purchasePrice:12500}));
      });
      server.listen(port,"127.0.0.1");
      await once(server,"listening");
      port=server.address().port;
      return port;
    },
    async stop(){
      if(server?.listening){
        const closed=once(server,"close");
        server.close();
        await closed;
      }
    },
    async check(){
      const reply=await fetch("http://127.0.0.1:"+port+"/price",{signal:AbortSignal.timeout(3000)});
      assert(reply.ok);
      assert.deepEqual(await reply.json(),{purchasePrice:12500});
    },
  };
}
async function incident(page){phase="observations";
const prod=loopbackAdapter(),test=loopbackAdapter();
try {
 await prod.start();
 await test.start();
 await Promise.all([prod.check(),test.check()]);
const key = "r12-esb-" + Date.now().toString(36);
const sheet = () => page.locator("dialog[open]");
const click = (name) => page.getByRole("button", { name, exact: true }).click();
// Timestamps in the UI have second precision. The process must already exist
// at the instant of the failure, even on a fast CI runner.
const when = Math.ceil(Date.now() / 1000) * 1000;
await sleep(Math.max(0,when-Date.now()+100));
async function setup(env) {
  await page.goto("monitoring?env=" + env);
  await click("Настроить экземпляр");
  await sheet().getByLabel("Код системы", { exact: true }).fill("ESB");
  await sheet().getByLabel("Экземпляр", { exact: true }).fill(key);
  await sheet().getByLabel("Метка instance в Prometheus").fill(key);
  await sheet().getByLabel("Порог свежести, с").fill("3600");
  await sheet().getByLabel("UID панели Grafana").fill("ezarch-local");
  await click("Сохранить привязку");
  await sheet().waitFor({ state: "hidden" });
  await page.locator(".instance").filter({ hasText: key }).waitFor();
  await page.reload();
  await page.locator(".instance").filter({ hasText: key }).waitFor();
}
async function signal(up, at, env = "PROD") {
  await page
    .locator(".toolbar.instances")
    .getByRole("button", {
      name: "Зафиксировать событие",
      exact: true,
    })
    .press("Enter");
  await sheet().waitFor();
  await sheet().locator("[name=instance]").selectOption(key);
  await sheet()
    .locator("[name=occurred]")
    .fill(new Date(at).toISOString().slice(0, 19));
  await sheet()
    .locator("[name=classification]")
    .selectOption(up === 1 ? "Восстановление" : "Факт");
  await sheet()
    .locator("[name=fact]")
    .fill(
      up === 1
        ? "Синтетическая проверка доступна"
        : "Синтетическая проверка завершилась отказом",
    );
  await sheet()
    .locator("[name=source]")
    .fill("R12-UI-" + up);
  await sheet().locator("[name=up]").selectOption(String(up));
  if (env === "PROD") await sheet().locator("[name=flows]").fill("F-A4");
  await click("Сохранить подтверждение");
  await page.waitForURL(/event=\d+$/);
}
  await setup("TEST");
  await signal(1, when, "TEST");
  await setup("PROD");
  await prod.stop();
  await assert.rejects(prod.check(),error=>error.cause?.code==="ECONNREFUSED");
  await test.check();
  const stopped=Math.floor(Date.now()/1000)*1000;
  observe(24,"После остановки локального адаптера PROD вызов отклонён. Отдельный TEST вернул цену.",[26],[],{instance:key,prod:"ECONNREFUSED",test:"HTTP 200"});
  await signal(0, stopped);
  const event = page.url();
  const interval = page.getByRole("region", {
    name: "Интервал по наблюдениям",
  });
  await interval
    .getByText("Восстановление ещё не зафиксировано в журнале.")
    .waitFor();
  await record(26,page,"Оператор открыл инцидент и зарегистрировал наблюдаемый отказ ESB в PROD при работающем TEST",{instance:key});
  {
    const risk = page
      .locator("#impact section")
      .filter({ hasText: "DEMO-SLA-03" })
      .first();
    await risk.getByText("Возможное влияние на процесс").waitFor();
    await risk
      .getByText(/99,90 %/)
      .first()
      .waitFor();
    await risk.getByRole("link", { name: /Проверка заказа/ }).waitFor();
    assert.equal(
      await risk.getByText(/Нарушение процесса подтверждено/).count(),
      0,
    );
    await risk.scrollIntoViewIfNeeded();
    await record(27,page,"Последствия для заказа и SLA отделены от подтверждённого нарушения");
  }
  await click("TEST");
  await page
    .locator(".instance")
    .filter({ hasText: key })
    .getByText("Доступен", { exact: true })
    .waitFor();
  await page.goto("monitoring?env=PROD");
  await page.locator(".instance").filter({ hasText: key }).waitFor();
  await sleep(Math.max(0,stopped+2100-Date.now()));
  await prod.start();
  await Promise.all([prod.check(),test.check()]);
  const recovered=Math.floor(Date.now()/1000)*1000;
  const seconds=(recovered-stopped)/1000;
  assert(seconds>=2);
  await signal(1, recovered);
  await interval
    .getByText("R12-UI-1 · "+seconds+" с по наблюдениям", { exact: false })
    .waitFor();
  await page.goto(event);
  await interval.getByText("R12-UI-0", { exact: false }).waitFor();
  await interval.getByText("R12-UI-1 · "+seconds+" с по наблюдениям",{exact:false}).waitFor();
 await record(28,page,"После запуска обоих адаптеров запросы вернули цену. Интервал в журнале совпадает со временем наблюдений.",{seconds});
} finally {await Promise.all([test.stop(),prod.stop()]);}
}
async function assistant(page){
 phase="assistant";
 await page.goto("/assistant");
 await page.locator("[name=query]").waitFor();
 const tool=page.locator("[name=tool]");
 assert.equal(await tool.inputValue(),"");
 if(mode==="LIVE")await page.selectOption("[name=routing]","model");
 else assert.equal(await page.locator("[name=routing]").count(),0);
 await page.locator("[name=query]").fill("Откуда приходит purchasePrice?");
 await exact(page,"Выполнить").click();
 const label=mode==="LIVE"?/Действие выбрал ИИ/:/Без модели/;
 await page.locator(".answer .context").filter({hasText:label}).waitFor({timeout:90000});
 const link=page.locator('.answer a[href^="/contracts?"]').filter({hasText:/purchasePrice/}).first();
 const contract=new URL(await link.getAttribute("href"),baseURL);
 assert.equal(contract.searchParams.get("flow"),"F-A4");
 assert(Number(contract.searchParams.get("revision"))>0);
 await record(29,page,mode==="LIVE"?"Свободный вопрос, инструмент выбран моделью":"Свободный вопрос, ответ без модели",{contract:contract.pathname+contract.search});
 await link.click();
 await page.getByText("Правила на момент публикации").waitFor();
 await page.getByRole("link",{name:"Текущая карта →"}).click();
 await page.waitForURL(/map\?flow=F-A4/);
 await page.locator(".steps button.chosen").getByText("A4").waitFor();
 await record(30,page,"Из ответа открыта версия контракта, затем карта F-A4");
}
async function exportAndRevoke(admin,roles){
 phase="export";
 const page=roles.finance;
 await page.goto("/portfolio?period=2024&kind=actual");
 const download=page.waitForEvent("download");
 await exact(page,"Выгрузить CSV").click();
 const file=await download;
 const text=await readFile(await file.path(),"utf8");
 assert.match(text,/CRM/);
 await record(31,page,"Выгрузка CSV содержит расходы CRM",{sha256:createHash("sha256").update(text).digest("hex")});
 phase="revoke";
 const reader=roles.reader;
 await reader.goto("/assistant");
 await reader.locator("[name=tool]").waitFor();
 assert.equal(await reader.locator('[name=tool] option[value="trace_field"]').count(),0);
 observe(30,"Ограниченный читатель не может выбрать инструмент происхождения поля",[30],[await evidenceShot(reader,"reader-before.jpg")]);
 const second=await reader.context().newPage();
 await second.goto("/systems");
 await heading(second,"Системы").first().waitFor();
 await admin.goto("/settings");
 await accounts.editUser(admin,"reader","disable");
 await record(32,admin,"Администратор заблокировал читателя");
 await Promise.all([reader,second].map(async p=>{
  await heading(p,"Вход в EzArch").waitFor();
  await p.goto("/systems");
  await heading(p,"Вход в EzArch").waitFor();
  assert.equal(await p.locator("main .catalog").count(),0);
  assert(!/DealSystem|1С ERP/.test(await p.locator("body").innerText()));
 }));
 const surfaces=["/map?flow=F-A4","/systems/ERP","/integrations/INT-142?flow=F-A4","/data/F-A4.purchasePrice","/processes/1","/portfolio","/costs","/monitoring","/assistant","/review","/imports","/changes/"+changes.at(-1),"/settings"];
 for (const [index,target] of surfaces.entries()){
   const tab=index%2?reader:second;
   await tab.goto(target);
   await heading(tab,"Вход в EzArch").waitFor();
   assert.equal(await tab.locator(".localProfile,.answer,.scenarioTable,.instance,.processPage,.localUsers").count(),0);
   assert(!/DealSystem|1С ERP|purchasePrice|DEMO-CRM-03|R13-CRM-001/.test(await tab.locator("body").innerText()));
 }
 await record(33,reader,"Обе вкладки закрыты для читателя. Проверены повторные переходы по защищённым страницам",{surfaces});
}
async function verifyPublished(point){
 const page=await open();
 await accounts.login(page,"analyst");
 await page.goto("/systems/"+ownerCode);
 await page.getByText("Группа продаж",{exact:true}).waitFor();
 await page.goto("/integrations/INT-142?flow=F-A4");
 await page.getByText("purchasePrice",{exact:true}).first().waitFor();
 await page.getByText("Price",{exact:true}).first().waitFor();
 await page.goto(point);
 await heading(page,"Проверка заказа R13").waitFor();
 const financial=await open();
 await accounts.login(financial,"finance");
 await financial.goto("/costs?contract="+code+"&period=2024");
 await heading(financial,code+" · CRM").waitFor();
 await exact(financial,"Сверить несколько счетов").waitFor();
 await financial.locator("div").filter({hasText:/^Подтверждено/}).last().getByRole("heading",{name:/^0[\s,0]*₽/}).waitFor();
 return page;
}
function utility(cmd,args){
 return execFileSync(cmd,args,{env:{...process.env,PGPASSWORD:process.env.DB_PASSWORD},stdio:["ignore","pipe","inherit"],encoding:"utf8"});
}
async function complete(admin,analyst,roles){
 const point=await createProcess(roles.architect);
 await finance(roles.finance);
 await scenario(roles.director);
 await incident(roles.ops);
 await assistant(analyst);
 await exportAndRevoke(admin,roles);
 phase="restart";
 for(const ctx of contexts.splice(0))await ctx.close();
 await stop();
 await launch(DB_PORT);
 await record(34,null,"Штатно перезапущены API и worker");
 let restored=await verifyPublished(point);
 await record(35,restored,"После рестарта сохранены владелец, M3, процесс, договор и отмена сверки");
 for(const ctx of contexts.splice(0))await ctx.close();
 await stop();
 phase="backup";
 const started=Date.now();
 const file=resolve(R13_PRIVATE,"full.dump");
 const args=port=>["-h","127.0.0.1","-p",port,"-U","postgres"];
 utility("pg_dump",[...args(DB_PORT),"-Fc","-f",file,DB_NAME]);
 const bytes=(await stat(file)).size;
 assert(bytes>0 && utility("pg_restore",["-l",file]).includes("web_sessions"));
 await record(36,null,"Полный дамп в закрытом временном каталоге",{bytes,ms:Date.now()-started});
 phase="restore";
 const t=Date.now();
 utility("pg_restore",[...args(R13_RESTORED_PORT),"--single-transaction","--exit-on-error","-d",DB_NAME,file]);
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
 await record(37,null,"Восстановлен независимый сервер PostgreSQL, сверены данные, схема и последовательности",{...check,ms:Date.now()-t});
 await launch(R13_RESTORED_PORT);
 restored=await verifyPublished(point);
 await record(38,restored,"Аналитик и финансист повторно вошли в восстановленную организацию");
}

try{await main()}catch(e){
 errors.push({phase,last:steps.length,reason:e.name});
 console.error("::error title=Local "+mode+"::Phase "+phase+" after step "+steps.length+" ("+e.name+")");
 console.error("Failed phase",phase,"after",steps.length,e.message.split("\n")[0].slice(0,128));
 const where=e.stack?.split("\n").filter(x=>x.includes("r13-")).slice(-4)||[];
 for(const line of where)console.error("::error title=Local trace::"+line.trim());
 for (const ctx of contexts)for(const page of ctx.pages()){
   const alerts=await page.locator('[role=alert]').allTextContents().catch(()=>[]);
   if(alerts.length)console.error("Alerts",new URL(page.url()).pathname,alerts.map(a=>a.slice(0,120)));
   if(page.url()!=="about:blank"&&page.url().includes("/login")===false)await page.screenshot({path:resolve(evidence,"failed-"+contexts.indexOf(ctx)+".jpg"),quality:72,mask:[page.locator("input")]}).catch(()=>{});
 }
 process.exitCode=1;
}finally{
 await browser?.close();
 await stop();
 await flush();
}

