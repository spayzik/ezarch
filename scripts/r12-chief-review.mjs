import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const [sha, file] = process.argv.slice(2);
assert(/^[a-f0-9]{40}$/.test(sha) && file);
const safe = (value) =>
  value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const report = await readFile(
  new URL("../docs/r12/REPORT.md", import.meta.url),
  "utf8",
);
const profile = await readFile(
  new URL("../docs/r12/gallery/quality-1440.png", import.meta.url),
);
const money = await readFile(
  new URL("../docs/r12/gallery/finance-interim-1440.png", import.meta.url),
);

const sections = [];
let table = [];
function flush() {
  if (!table.length) return;
  sections.push(
    "<table>" +
      table
        .map(
          (row, index) =>
            "<tr>" +
            row
              .map(
                (cell) =>
                  "<" +
                  (index ? "td" : "th") +
                  ">" +
                  safe(cell) +
                  "</" +
                  (index ? "td" : "th") +
                  ">",
              )
              .join("") +
            "</tr>",
        )
        .join("") +
      "</table>",
  );
  table = [];
}
for (const line of report.split("\n")) {
  if (line.startsWith("|")) {
    if (!/^\|[-:| ]+\|$/.test(line))
      table.push(
        line
          .split("|")
          .slice(1, -1)
          .map((s) => s.trim()),
      );
    continue;
  }
  flush();
  if (!line || line.startsWith("# ")) continue;
  const text = line
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replaceAll("**", "")
    .replaceAll(String.fromCharCode(96), "");
  if (text.startsWith("## "))
    sections.push("<h2>" + safe(text.slice(3)) + "</h2>");
  else sections.push("<p>" + safe(text) + "</p>");
}
flush();
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
});
try {
  const page = await browser.newPage();
  await page.setContent(
    '<!doctype html><meta charset="utf-8"><title>EzArch R12 · Chief Review</title><style>' +
      "@page{size:A4;margin:16mm 17mm} body{font:11.5pt system-ui,sans-serif;color:#182438;line-height:1.43}" +
      "h1{font-size:26pt;line-height:1.1;margin:7pt 0 10pt} h2{font-size:15pt;margin:20pt 0 4pt;break-after:avoid}" +
      "p{margin:5pt 0} header{border-bottom:2px solid #155bc6;padding-bottom:12pt} small{color:#52627a}" +
      "table{border-collapse:collapse;width:100%;margin:7pt 0} th,td{font-size:10pt;text-align:left;padding:4pt 5pt;border-bottom:1px solid #dfe5ee;vertical-align:top}" +
      "th{background:#e9f2ff;color:#163d76} tr,figure{break-inside:avoid} figure{margin:8pt 0;break-before:page} img{width:100%;border:1px solid #dfe5ee}" +
      "figcaption{color:#52627a;font-size:10pt;margin-top:3pt}</style>" +
      "<header><small>EZARCH · ENTERPRISE 1.0</small><h1>Кандидат для Chief Review</h1><p>Draft PR № 11</p><small>" +
      safe(sha) +
      "</small></header>" +
      sections.join("") +
      '<figure><img alt="Очередь качества" src="data:image/png;base64,' +
      profile.toString("base64") +
      '"><figcaption>Рабочее представление качества данных</figcaption></figure>' +
      '<figure><img alt="Финансовая сверка" src="data:image/png;base64,' +
      money.toString("base64") +
      '"><figcaption>Проверенный предпросмотр частичного финансового эффекта</figcaption></figure>',
  );
  await page.pdf({
    path: file,
    printBackground: true,
    preferCSSPageSize: true,
  });
} finally {
  await browser.close();
}
