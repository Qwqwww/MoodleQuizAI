"""Validate a Moodle question bank, grade answers and serialize XML and HTML."""
from collections import Counter
from html import escape
from random import Random
import re
import xml.etree.ElementTree as ET

LABEL = {'single':'Один ответ','multiple':'Два ответа','truefalse':'Верно или неверно','shortanswer':'Короткий ответ'}
BOOL = {'true':'Верно','false':'Неверно'}


def clean(questions):
    if not isinstance(questions, list):
        raise ValueError('Ожидается массив вопросов.')
    for q in questions:
        if (isinstance(q, dict) and q.get('kind')=='shortanswer'
                and isinstance(q.get('right'), list)
                and all(isinstance(v, str) for v in q['right'])):
            unique={}
            for v in q['right']:
                unique.setdefault(v.strip().casefold(),v.strip())
            q['right']=list(unique.values())
    return questions


def validate(questions, blocks, *, draft=False):
    if not isinstance(questions,list) or not questions:
        raise ValueError('Банк пуст.')
    ids={b['id'] for b in blocks}
    seen=set()
    for i,q in enumerate(questions,1):
        def check(ok, message):
            if not ok:
                raise ValueError(f'Вопрос {i}. {message}')
        check(isinstance(q,dict) and {'source','stem','kind','right','wrong','feedback'}<=q.keys(),'Не все поля заполнены.')
        k,a,b=q['kind'],q['right'],q['wrong']
        check(type(q['source']) is int and q['source'] in ids,'Неизвестный источник.')
        check(isinstance(k,str) and k in LABEL and isinstance(a,list) and isinstance(b,list),'Неизвестный формат.')
        texts = [q['stem'], q['feedback']] + a + b
        if not draft:
            texts.append(q.get('title'))
        check(all(isinstance(v,str) and v.strip() and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',v)
                  for v in texts),'Пустая или некорректная строка.')
        norm=lambda x:' '.join(x.casefold().split()).rstrip('.?!')
        stem=norm(q['stem'])
        check(stem not in seen,'Повтор вопроса.')
        seen.add(stem)
        check(len({norm(v) for v in a+b})==len(a+b),'Повтор варианта.')
        if k=='single':
            check(len(a)==1 and 2<=len(b)<=5,'Для одиночного выбора нужен один ключ и 2–5 отвлекающих ответов.')
        elif k=='multiple':
            check(len(a)==len(b)==2,'Для множественного выбора нужно по два верных и неверных ответа.')
        elif k=='truefalse':
            check(a in (['true'],['false']) and not b,'Нужен один ключ true или false.')
        else:
            check(a and not b and all('*' not in v for v in a),'Проверьте ключ короткого ответа.')
    if len(questions)>=3 and sum(q['kind']=='single' for q in questions) not in range(len(questions)//2+1,len(questions)):
        raise ValueError('Для теста от трёх заданий нужен преимущественно одиночный выбор и минимум один другой тип.')


def graded(q,rng):
    k=q['kind']
    if k=='truefalse':
        return [(x,100 if x in q['right'] else 0) for x in ('true','false')]
    answers=[(x.strip(),50 if k=='multiple' else 100) for x in q['right']]
    answers.extend((x.strip(),-50 if k=='multiple' else 0) for x in q['wrong'])
    if k!='shortanswer':
        rng.shuffle(answers)
    return answers


def field(node,key,value,**attrs):
    ET.SubElement(node,key,**attrs).text=str(value)


def rich(node,key,value):
    field(ET.SubElement(node,key,format='plain_text'),'text',value)


def check_category(category):
    if not isinstance(category,str) or not category.strip() or len(category)>120 or re.search(r'[/\\\x00-\x1f]',category):
        raise ValueError('Введите название категории до 120 знаков без косых черт.')


def export(bank, directory):
    questions,blocks,category=bank['questions'],bank['blocks'],bank['category']
    validate(questions,blocks)
    check_category(category)
    by_id={b['id']:b for b in blocks}
    rng=Random(bank['seed'])
    quiz=ET.Element('quiz')
    cat=ET.SubElement(quiz,'question',type='category')
    field(ET.SubElement(cat,'category'),'text','$course$/'+category)
    cards=[]
    for i,q in enumerate(questions,1):
        k=q['kind']
        source=by_id[q['source']]
        mc=k in ('single','multiple')
        node=ET.SubElement(quiz,'question',type='multichoice' if mc else k)
        field(ET.SubElement(node,'name'),'text',f"{i:02d}. {q['title'][:120]}")
        rich(node,'questiontext',q['stem'])
        rich(node,'generalfeedback',q['feedback'])
        field(node,'defaultgrade',1)
        field(node,'penalty','1' if k=='truefalse' else '0.3333333')
        field(node,'hidden',0)
        if mc:
            field(node,'single',str(k=='single').lower())
            field(node,'shuffleanswers',1)
            field(node,'answernumbering','abc')
        elif k=='shortanswer':
            field(node,'usecase',0)
        lines=[]
        for text,weight in graded(q,rng):
            ans=ET.SubElement(node,'answer',fraction=str(weight),format='plain_text')
            field(ans,'text',text)
            rich(ans,'feedback','')
            label=BOOL[text] if k=='truefalse' else text
            lines.append(f'<li class="{"yes" if weight>0 else "no"}">{escape(label)}</li>')
        ref=escape(source['file']+', '+source['where'])
        cards.append(f"""<article data-kind="{k}"><small>{i:02d} &nbsp; / &nbsp; {LABEL[k]}</small>
<h2>{escape(q['stem'])}</h2><ul>{''.join(lines)}</ul>
<p>{escape(q['feedback'])}</p><details><summary>{ref}</summary>
<blockquote>{escape(source['text'])}</blockquote></details></article>""")
    ET.indent(quiz,space='  ')
    raw=ET.tostring(quiz,encoding='utf-8',xml_declaration=True)
    verify(raw,questions)
    preview=review(bank,cards)
    for name,data in [('Проверка.html',preview.encode()),('Moodle.xml',raw)]:
        path=directory/name
        tmp=path.with_suffix('.tmp')
        tmp.write_bytes(data)
        tmp.replace(path)


def verify(raw, questions):
    root=ET.fromstring(raw)
    nodes=[n for n in root if n.get('type')!='category']
    if root.tag!='quiz' or len(nodes)!=len(questions):
        raise ValueError('Ошибка структуры XML.')
    for node,q in zip(nodes,questions):
        keys={a.findtext('text') for a in node.findall('answer') if int(a.get('fraction'))>0}
        if keys!={v.strip() for v in q['right']} or node.findtext('questiontext/text')!=q['stem']:
            raise ValueError('Содержание XML расходится с ключом.')
        if node.get('type')=='multichoice':
            scores=[int(a.get('fraction')) for a in node.findall('answer')]
            if sum(x for x in scores if x>0)!=100 or (q['kind']=='multiple' and sum(scores)!=0):
                raise ValueError('Проверьте веса ответов.')


def review(bank,cards):
    counts=Counter(q['kind'] for q in bank['questions'])
    options=''.join(f'<option value="{k}">{LABEL[k]} ({n})</option>' for k,n in counts.items())
    notes=''.join('<p class="warn">'+escape(x)+'</p>' for x in bank['warnings'])
    return """<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Проверка теста</title><style>
*{box-sizing:border-box}body{margin:0;background:#f3f6f6;color:#16354a;font:17px/1.48 "Segoe UI",sans-serif}
main{max-width:860px;margin:auto;padding:36px 18px}h1{font-size:32px;line-height:1.2;margin:12px 0}
nav{display:flex;gap:10px;flex-wrap:wrap;padding:16px 0}small{font-weight:650;color:#08685e;letter-spacing:.05em}
button,select{padding:10px 14px;border-radius:6px;border:1px solid #bccdce;background:white;font:inherit;color:inherit}
button{background:#075b56;color:white;cursor:pointer}article{background:white;padding:26px;margin:14px 0;
border:1px solid #d8e2e5;border-radius:10px;break-inside:avoid;overflow-wrap:anywhere}
h2{font-size:20px;margin:10px 0;white-space:pre-line;line-height:1.4}
li{padding:4px}li.yes{color:#00644d;font-weight:650}li.yes::marker{content:'✓  '}
summary{color:#08685e;cursor:pointer}blockquote{margin:12px 0;color:#496572}
.warn{color:#96470b}.off .yes{font-weight:400;color:inherit}.off .yes::marker{content:normal}
.off article p,.off details,.off [data-kind=shortanswer] ul{display:none}
@media print{nav{display:none}main{padding:0}article{padding:14px}body{background:white;font-size:14px}h2{font-size:16px}}
</style><main><small>МАТЕРИАЛЫ ПРЕПОДАВАТЕЛЯ</small><h1>"""+escape(bank['category'])+f"""</h1>
Всего заданий — {len(cards)}. Каждое задание даёт 1 балл. Правильные ответы отмечены галочкой.
{notes}<nav><select aria-label="Тип вопроса" onchange="document.querySelectorAll('article').forEach(a=>a.hidden=!!this.value&&a.dataset.kind!=this.value)">
<option value="">Все типы</option>{options}</select>
<button onclick="this.textContent=document.body.classList.toggle('off')?'Показать ответы':'Скрыть ответы'">Скрыть ответы</button>
<button onclick="window.print()">Печать</button></nav>{''.join(cards)}</main></html>"""

