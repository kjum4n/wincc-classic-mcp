"""Build an offline inspection report in a new directory."""
from pdl import analyse,Path,collections,sys
from html import escape
import csv

project=Path(sys.argv[1]).resolve(strict=True)
assert project.suffix.lower()=='.mcp'
folder=Path(sys.argv[2]).resolve()
folder.mkdir(exist_ok=False)
screens={p.name:analyse(p,'report') for p in sorted((project.parent/'GraCS').glob('*.pdl'))}
assert screens
tags=set()
counts=collections.Counter()
body=[]
def e(value):
    return escape(str(value))
def table(columns,rows):
    return '<table><thead><tr>'+''.join('<th>'+e(c)+'</th>' for c in columns)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(c)+'</td>' for c in row)+'</tr>' for row in rows)+'</tbody></table>'
def safe(value):
    s=str(value)
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) or s.startswith(('\t','\r','\n')) else s
with (folder/'tags.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f,delimiter=';')
    writer.writerow(['Экран','Объект','Тег','Тип','Свойство','Событие','Значение или код','Источник'])
    for screen,r in screens.items():
        assert not r['errors'],r['errors']
        counts['bindings']+=len(r['bindings'])
        counts['actions']+=len(r['actions'])
        counts['links']+=len(r['navigation'])
        counts['missing']+=sum(b['picture'].casefold() not in {x.casefold() for x in screens} for b in r['navigation'])
        refs=[]
        for t in r['tags']:
            tags.add(t['tag'])
            counts[t['type']]+=1
            row=[t['object'],t['tag'],t['type'],t.get('property',''),t.get('event',t.get('eventId','')),t.get('text',t.get('value',''))]
            writer.writerow(map(safe,[screen,*row,t['source']]))
            refs.append(row)
        refs.sort(key=lambda x:x[2] not in ('write','possibleWrite'))
        body.append(f"""<section><img alt="Миниатюра" src="data:image/png;base64,{r['preview'][0]['png']}"><h2>{e(screen)}</h2>
        <p>{len(r['bindings'])} записей динамики · {len(set(x[1] for x in refs))} имён тегов · {len(r['writes'])} мест возможной записи</p>
        <p>{' '.join(e(b['object'])+' → '+e(b['picture']) for b in r['navigation'])}</p>""")
        if refs:
            body.append('<details><summary>Теги и свойства</summary>'+table(['Объект','Тег','Тип','Свойство','Событие','Значение или код'],refs)+'</details>')
        if r['actions']:
            body.append('<details><summary>Код Events</summary>'+''.join('<pre>'+e(a['code'])+'</pre>' for a in r['actions'])+'</details>')
        body.append('</section>')
print(len(screens),len(tags),counts)
html=f"""<!DOCTYPE html><html lang="ru"><meta charset="utf-8"><title>WinCC · {e(project.stem)}</title>
<style>body{{max-width:1140px;margin:auto;background:#edf2f5;color:#142f40;font:16px system-ui;padding:24px}}section{{background:white;display:flow-root;padding:20px;margin:12px 0;border-radius:12px}}section[hidden]{{display:none}}img{{width:145px;float:right;margin-left:18px}}summary{{cursor:pointer;font-weight:bold;color:#00695f;padding:8px}}details[open]{{clear:both}}table{{width:100%;border-collapse:collapse;font-size:14px}}td,th{{border-bottom:1px solid #ddd;padding:7px;text-align:left;overflow-wrap:anywhere}}th{{background:#dce9ed}}pre{{white-space:pre-wrap;background:#edf2f5;padding:10px}}input{{font:inherit;padding:12px;width:95%}}header{{position:sticky;top:0;background:#edf2f5;padding:8px 0}}h2{{margin:0}}</style>
<h1>WinCC Classic · {e(project.stem)}</h1>
<p>Экранов {len(screens)} · Записей динамики {counts['bindings']} · Различных имён тегов {len(tags)} · Переходов {counts['links']} · Без файла назначения {counts['missing']}</p>
<p>В Events найдено {counts['write']} вызовов .Write. Ещё {counts['possibleWrite']} записей DynamicsStream помечены possibleWrite по структуре файла. Это кандидаты для проверки, выполнение команд не проверялось. Миниатюры сохранены внутри PDL. Поиск не охватывает вычисляемые имена и все виды скриптов.</p>
<header><input type="search" placeholder="Найти экран, объект, тег или код" aria-label="Поиск"></header>
{''.join(body)}
<script>document.querySelector('input').oninput=function(){{const q=this.value.trim().toLowerCase();for(const s of document.querySelectorAll('section')){{s.hidden=!s.textContent.toLowerCase().includes(q);for(const d of s.querySelectorAll('details'))d.open=!!q&&d.textContent.toLowerCase().includes(q);for(const t of s.querySelectorAll('tbody tr'))t.hidden=!s.querySelector('h2').textContent.toLowerCase().includes(q)&&!t.textContent.toLowerCase().includes(q)}}}}</script></html>"""
(folder/'index.html').write_text(html,encoding='utf8')
from pdl import multiple
multi=multiple((s,t) for s,r in screens.items() for t in r['writes'])
with (folder/'multiwriters.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.writer(f,delimiter=';')
    writer.writerow(['Тег','Количество объектов','Экран','Объект','Тип записи'])
    for group in multi:
        for t in group['locations']:
            writer.writerow(map(safe,[group['tag'],group['count'],t['screen'],t['object'],', '.join(t['kinds'])]))
