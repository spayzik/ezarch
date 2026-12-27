"""Pack only local Playwright JPEGs, with no external styles or requests."""

from pathlib import Path
import base64
import json
import sys

before, after, out = map(Path, sys.argv[1:])
names = {
    "portfolio": "Портфель директора",
    "landscape": "Системы и домены",
    "map": "Карта F-A4",
    "systems": "Карточка ERP",
    "integrations": "Обмен Price",
    "processes": "Процесс и SLA",
    "quality": "Проверка данных",
    "imports": "Импорт",
    "costs": "Регистрация договора",
    "licenses": "Лицензии",
    "monitoring": "Мониторинг",
    "assistant": "AI-архитектор",
    "settings": "Настройки",
    "new-system": "Новая система",
    "new-flow": "Новый обмен",
    "edit-system": "Редактор системы",
    "mapping": "Сопоставление полей",
    "new-process": "Новый процесс",
    "review-license": "Пересмотр лицензии",
    "invoice": "Сверка счетов",
    "instance": "Экземпляр системы",
}
rows = {}
for version, folder in [("R12.2", after), ("R12.1", before)]:
    for row in json.loads((folder / "checks.json").read_text()):
        if "error" in row:
            raise RuntimeError(row)
        name, width = row["file"].removesuffix(".jpg").rsplit("-", 1)
        data = (folder / row["file"]).read_bytes()
        assert name in names and data[:2] == b"\xff\xd8"
        rows.setdefault(name, {}).setdefault(width, {})[version] = base64.b64encode(
            data
        ).decode()
assert set(rows) == set(names) and all(len(r) == 7 for r in rows.values())
html = """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>EzArch · Галерея R12.2</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#192e46;background:#edf2f8;font:15px system-ui}
header{display:flex;align-items:center;gap:12px;padding:14px 3%;background:white;flex-wrap:wrap;border-bottom:1px solid #d5dfe9}
strong{font-size:19px;margin-right:auto}button,select{font:inherit;background:white;color:#174e94;border:1px solid #c9d6e5;padding:8px 12px;border-radius:9px;max-width:100%}
button{cursor:pointer}button:enabled:hover,button[aria-pressed=true]{background:#e2eeff}button:disabled{opacity:.55}
main{display:flex;align-items:start;gap:16px;padding:1% 3%}figure{margin:0;flex:1;min-width:0}figcaption,p{color:#4a637c;font-size:14px}figcaption{margin-bottom:10px}p{margin:12px 3%}
img{display:block;max-width:100%;margin:auto;border-radius:8px;box-shadow:0 2px 15px #1a37551a;cursor:zoom-in}
dialog{max-width:100vw;max-height:100vh;padding:0;border:0}dialog img{max-width:none;cursor:zoom-out}
@media(max-width:900px){main{display:block}figure{margin-top:16px}header{gap:6px}}
</style><header><strong>EzArch · R12.2</strong><button id="prev" aria-label="Предыдущий раздел">←</button><select id="view" aria-label="Раздел"></select><button id="next" aria-label="Следующий раздел">→</button><select id="widths" aria-label="Ширина"></select><button id="pair">Сравнить с R12.1</button><button id="full">В полный размер</button></header>
<p id="info" aria-live="polite"></p><main></main><dialog aria-label="Полный размер"><img alt="Оригинал снимка"></dialog>
<script>
const data=DATA, names=NAMES, el=id=>document.getElementById(id), select=el('view'),size=el('widths'),pair=el('pair'),box=document.querySelector('dialog'),root=document.querySelector('main');
for(let [k,v] of Object.entries(names)) select.add(new Option(v,k));
for(let w of [1920,1440,1366,1280,1024,834,390])size.add(new Option(w===390?'Телефон · 390':w+' px',w));size.value='1440';
let both=false;
function draw(){const item=data[select.value][size.value];pair.disabled=!item['R12.1'];pair.setAttribute('aria-pressed',String(both&&!pair.disabled));
el('info').textContent='Chromium · синтетический стенд · '+(pair.disabled?'Новый экран R12.2':'Одинаковая ширина окна в обеих версиях')+' · Нажмите на снимок для просмотра оригинала.';
root.replaceChildren();
for(const version of both&&!pair.disabled?['R12.1','R12.2']:['R12.2']){
const fig=document.createElement('figure'),cap=document.createElement('figcaption'),img=new Image();cap.textContent=version+' · '+names[select.value];img.alt=cap.textContent;img.src='data:image/jpeg;base64,'+item[version];img.onclick=()=>{box.firstChild.src=img.src;box.showModal()};fig.append(cap,img);root.append(fig)}}
box.onclick=()=>box.close();el('full').onclick=()=>root.lastChild.lastChild.click();pair.onclick=()=>{both=!both;draw()};
select.onchange=size.onchange=draw;for(let [id,d] of [['prev',-1],['next',1]])el(id).onclick=()=>{select.selectedIndex=(select.selectedIndex+d+select.length)%select.length;draw()};
draw()
</script></html>"""
out.write_text(
    html.replace("NAMES", json.dumps(names, ensure_ascii=False)).replace(
        "DATA", json.dumps(rows)
    ),
    encoding="utf-8",
)
