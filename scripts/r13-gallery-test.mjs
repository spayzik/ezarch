import {chromium} from "playwright";
import {readFile} from "node:fs/promises";
import assert from "node:assert/strict";
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||"/usr/bin/chromium"});
try{
 const page=await browser.newPage({offline:true});
 const errors=[];
 page.on("pageerror",error=>errors.push(error.name));
 await page.setContent(await readFile(process.argv[2],"utf-8"),{timeout:120000});
 const count=await page.locator("#view option").count();
 assert.equal(count,57);
 for(let i=0;i<count;i++){
   await page.selectOption("#view",{index:i});
   await page.locator("#image").evaluate(i=>i.decode());
 }
 await page.selectOption("#view","map");await page.selectOption("#width","390");
 await page.click("#full");
 await page.locator("dialog[open] img").evaluate(i=>i.decode());
 assert.equal(await page.locator("dialog img").evaluate(i=>i.naturalWidth),390);
 await page.keyboard.press("Escape");await page.selectOption("#group","Эксплуатация");
 await page.selectOption("#view","down");
 await page.locator("#image").evaluate(i=>i.decode());
 assert.equal(await page.locator("h1").innerText(),"Отказ PROD");
 assert.deepEqual(errors,[]);
 console.log("PASS offline HTML, 57 screens, filter, full size, mobile and Esc");
}finally{await browser.close()}
