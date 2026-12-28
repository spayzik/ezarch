"""Bundle real Chromium captures only. No server, third-party scripts or remote images."""
import argparse
import base64
import json
from pathlib import Path

GROUPS={
 "Вход и доступ":{
 "login":"Вход по паролю","bootstrap":"Первый администратор","demo-entry":"Выбор учебной роли","enterprise-entry":"Корпоративный вход","members":"Сотрудники","add-user":"Новая учётная запись","users":"Управление ролями","settings":"Права аудитора"},
 "Управление ИТ":{"portfolio":"ИТ-портфель","landscape":"Распределение систем","licenses":"Лицензии","costs":"Договор","review-license":"Проверка условий","invoice":"Сверка счетов"},
 "Архитектура":{"map":"Карта • F-A4","registry":"Системы","systems":"Карточка 1С ERP","new-system":"Новая система","edit-system":"Изменение системы","operation":"Условия эксплуатации","processes":"Бизнес-процесс","new-process":"Создание процесса"},
 "Интеграции":{"exchanges":"Обмены","integrations":"Атрибутный состав","new-flow":"Добавление обмена","delivery":"Условия обмена","field":"Происхождение цены","field-form":"Описание поля","mapping":"Сопоставление","schema":"Сравнение с JSON Schema","snapshot":"Версия контракта"},
 "Качество данных":{"onboarding":"Наполнение реестра","imports":"Загрузка","review":"Сверка","relations":"Основания связей","quality":"Пробелы данных","approval":"История проекта"},
 "Эксплуатация":{"monitoring":"Состояние сервисов","instance":"Настройка экземпляра","up":"ESB работает","maintenance":"Обслуживание","saturation":"Деградация","down":"Отказ PROD","impact":"Влияние на процесс","recovery":"Восстановление","closed":"Закрытый интервал","grafana":"График Grafana","source-offline":"Нет свежего сигнала"},
 "Сквозной путь":{"assistant":"Вопрос архитектору","peer":"Подтверждение второй стороной","owner-conflict":"Конфликт владельца","13":"Согласование","22":"Подтверждение эффекта","24":"Сценарий замены CRM","29":"Ответ с выбором модели","30":"Переход к источнику","38":"Повторный вход после восстановления"},
}
def pack(frames,auth,monitor,journey):
    result=[]
    for group,entries in GROUPS.items():
        for key,label in entries.items():
            items={}
            for width in [1920,1536,1440,1366,1280,1024,390]:
                for d in (frames,auth):
                    path=d/f"{key}-{width}.jpg"
                    if path.exists():items[str(width)]=path
            if items:
                assert len(items)==7,key
            else:
                path=monitor/(key+".jpg")
                if not path.exists():path=journey/(key+".jpg")
                items["Оригинал"]=path
            pics={}
            for width,file in items.items():
                binary=file.read_bytes()
                assert binary[:2]==b"\xff\xd8",file
                pics[width]=base64.b64encode(binary).decode()
            result.append(dict(group=group,label=label,key=key,pics=pics))
    return result

html="""<!doctype html><html lang="ru"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline';style-src 'unsafe-inline';img-src data:">
<title>EzArch R13 • Галерея</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#1c314b;background:#f4f6fa;font:14px/1.5 system-ui,sans-serif}
header,nav,footer{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header{background:#fff;border-bottom:1px solid #dfe5ed;padding:16px 3%}
strong{font-size:19px;color:#114da9}h1{font-size:19px;margin:0 auto 0 0}
button,select{font:inherit;padding:8px 12px;color:#1f477d;background:#fff;border:1px solid #c9d4e4;border-radius:9px;max-width:100%;cursor:pointer}
button:hover{background:#e8f1ff}button:focus-visible,select:focus-visible{outline:3px solid #2155c6;outline-offset:3px}
main{width:94%;margin:16px auto}nav,footer{margin:14px auto;color:#52637d}figure{margin:0}
figure img{display:block;max-width:100%;max-height:calc(100vh - 211px);height:auto;margin:auto;box-shadow:0 6px 26px #162b4814;border-radius:9px;cursor:zoom-in}
dialog{max-width:100vw;max-height:100vh;border:0;padding:0}dialog img{cursor:zoom-out;display:block}dialog button{position:fixed;right:24px;top:14px}
#position{margin-left:auto}footer{font-size:13px}#size{font-variant-numeric:tabular-nums}
@media(max-width:780px){header,nav{gap:7px}h1{width:100%}select{flex:1 1 43%}#view{flex-basis:100%}figure img{max-height:none}#position{margin-left:0}}
</style></head>
<body><header><strong>EzArch R13</strong><span>Галерея продукта</span><span id="position"></span></header>
<main><nav aria-label="Выбор экрана"><select id="group" aria-label="Раздел"></select><select id="view" aria-label="Экран"></select><select id="width" aria-label="Ширина"></select></nav>
<nav aria-label="Просмотр"><h1 id="title" aria-live="polite"></h1><button id="prev" aria-label="Предыдущий экран">←</button><button id="next" aria-label="Следующий экран">→</button><button id="full">Оригинал</button></nav>
<figure><img id="image" alt=""></figure>
<footer><span id="size"></span> • Синтетические данные • Chromium • Для выхода из полноразмерного просмотра нажмите Esc</footer></main>
<dialog id="zoom" aria-label="Оригинальный размер"><button id="close">Закрыть</button><img alt=""></dialog>
<script>
const rows=PAYLOAD, get=id=>document.getElementById(id), groups=get("group"), views=get("view"), widths=get("width"), pic=get("image"), zoom=get("zoom");
let preferred="1440";
groups.add(new Option("Все разделы",""));for(const g of new Set(rows.map(r=>r.group)))groups.add(new Option(g,g));
function paint(){let entry=rows.find(r=>r.key===views.value);let keys=Object.keys(entry.pics).reverse();widths.replaceChildren(...keys.map(k=>new Option(k==="Оригинал"?k:k+" px",k)));widths.value=keys.includes(preferred)?preferred:keys[0];
get("position").textContent=(views.selectedIndex+1)+" / "+views.length;get("title").textContent=entry.label;pic.alt=entry.label;pic.src="data:image/jpeg;base64,"+entry.pics[widths.value];}
function filter(){views.replaceChildren(...rows.filter(r=>!groups.value||r.group===groups.value).map(r=>new Option(r.label,r.key)));paint()}
pic.onload=()=>{get("size").textContent=pic.naturalWidth+" × "+pic.naturalHeight};groups.onchange=filter;views.onchange=paint;
widths.onchange=()=>{preferred=widths.value;paint()};
function step(n){views.selectedIndex=(views.selectedIndex+n+views.length)%views.length;paint()}
get("prev").onclick=()=>step(-1);get("next").onclick=()=>step(1);
get("full").onclick=pic.onclick=()=>{zoom.lastElementChild.src=pic.src;zoom.lastElementChild.alt=pic.alt;zoom.showModal();zoom.scrollTo(0,0)};
zoom.onclick=()=>zoom.close();document.onkeydown=e=>{if(zoom.open||e.target.tagName==="SELECT")return;if(e.key==="ArrowLeft")step(-1);if(e.key==="ArrowRight")step(1)};
filter();
</script></body></html>"""
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("frames","auth","monitor","journey","out"):parser.add_argument(name,type=Path)
    args=parser.parse_args()
    rows=pack(args.frames,args.auth,args.monitor,args.journey)
    args.out.write_text(html.replace("PAYLOAD",json.dumps(rows,ensure_ascii=False)),encoding="utf-8")
    print(len(rows),sum(len(r['pics']) for r in rows))
