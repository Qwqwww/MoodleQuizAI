"""Agent 1. Write a JSON draft from lecture text, independently of Moodle."""
from collections import Counter, defaultdict
from itertools import zip_longest
from random import Random
import re

import intelligence


def interleave(groups):
    return [v for group in zip_longest(*groups) for v in group if v is not None]


def select_context(blocks, warnings, budget=65000):
    groups = defaultdict(list)
    for b in blocks:
        groups[b['file']].append(b)
    if sum(len(b['text'])+100 for b in blocks) <= budget:
        return blocks
    warnings.append('Длинные лекции. Для ИИ взяты фрагменты из разных частей каждого файла.')
    chosen = []
    for group in groups.values():
        count = max(1, int(len(group)*budget/len(groups)/sum(len(b['text'])+100 for b in group)))
        chosen.extend(group[round((len(group)-1)*(j+0.5)/count)] for j in range(count))
    if sum(len(b['text'])+100 for b in chosen)>budget*1.5:
        raise ValueError('Слишком много крупных файлов. Разделите их на две папки.')
    return chosen


def sentences(block):
    for sent in re.split(r'(?<=[.!?])\s+(?=[А-ЯЁA-Z0-9])',block['text']):
        if 24 <= len(sent) <= 340 and not sent.endswith('?') and 'http' not in sent:
            yield sent.rstrip('.')


def normalize(text):
    return ' '.join(text.casefold().replace('ё','е').split())


def local(blocks, count, warnings, seed):
    rng = Random(seed)
    files = defaultdict(list)
    definitions, other = defaultdict(list), defaultdict(list)
    seen = set()
    words = Counter()
    token = re.compile(r'\b[а-яёa-z][а-яёa-z-]{4,}\b',re.I)
    for b in blocks:
        f = b['file']
        files[f].append(b)
        words.update(token.findall(b['text'].lower()))
        for s in sentences(b):
            m = re.fullmatch(r'([А-ЯЁа-яёA-Za-z][\w -]{0,62}?)\s*(?:\s[—–-]\s|: | это | представляет собой )\s*(?:это )?(.{12,})',s)
            if m and len(m[1].split())<=6:
                term, desc = (v.strip() for v in m.groups())
                if normalize(term) not in seen and normalize(term) not in normalize(desc):
                    definitions[f].append((term,desc,b))
                    seen.add(normalize(term))
                if len(token.findall(s))>=3:
                    other[f].append((s,b))
            elif len(s)>=45 and len(token.findall(s))>=3:
                other[f].append((s,b))
    pool = interleave(definitions.values())
    if len(pool)<3:
        definitions.clear()
        pool=[]
    else:
        protected={b['id'] for _,_,b in pool}
        for f in other:
            other[f]=[(s,b) for s,b in other[f] if b['id'] not in protected]
    for values in definitions.values():
        rng.shuffle(values)
    groups = {f:list(definitions[f]) for f in files}
    # For ordinary prose, mask one salient word. Distractors come from the lectures.
    used = set()
    vocabulary = [w for w,_ in words.most_common(2500)]
    for f in files:
        for s,b in other[f]:
            if len(groups[f])>=count:
                break
            candidates = sorted(token.finditer(s), key=lambda m: (words[m[0].lower()],len(m[0])),reverse=True)
            for m in candidates:
                key=m[0].lower()
                if key in used or key in seen or key in {'которые','который','может','например','только','между','после','также','чтобы','можно','когда','одного','более','которую','каждый','среди'}:
                    continue
                if s.lower().count(key)!=1:
                    continue
                alt = [w for w in vocabulary if w not in s.lower() and w!=key]
                rng.shuffle(alt)
                alt.sort(key=lambda w:(w[-2:]!=key[-2:],w[-1:]!=key[-1:],abs(len(w)-len(key))))
                if len(alt)<2:
                    continue
                used.add(key)
                groups[f].append((key, s[:m.start()]+'____'+s[m.end():], b, alt[:3], s))
                break
    selected = interleave(groups.values())[:count]
    if not selected:
        raise ValueError('Недостаточно связного текста для автономного режима. Выберите Codex или добавьте определения.')
    if len(selected)<count:
        warnings.append(f'Хватило материала на {len(selected)} из {count} вопросов.')
    if any(len(entry)==5 for entry in selected):
        warnings.append('В заданиях с пропусками проверьте грамматику и допустимые синонимы.')
    questions = []
    for i,entry in enumerate(selected):
        term, desc, b = entry[:3]
        kind = 'single'
        if i%5==2:
            kind = 'shortanswer'
        if i%10 in (5,9):
            kind = 'truefalse'
        right, wrong = [term], []
        if len(entry)==5:
            if kind=='truefalse':
                kind='shortanswer'
            wrong=entry[3] if kind=='single' else []
            stem=('Выберите пропущенное слово.' if wrong else 'Впишите пропущенное слово в нужной форме.')+'\n'+desc+'.'
            feedback=entry[4]+'.'
        else:
            similar = [x for x in pool if x[0]!=term and normalize(x[1])!=normalize(desc)]
            rng.shuffle(similar)
            similar.sort(key=lambda x:(x[2]['file']!=b['file'],x[0].split()[-1]!=term.split()[-1]))
            variants = similar[:3]
            feedback=f'{term} — {desc}.'
            if len(variants)<2 and kind=='single':
                kind='shortanswer'
            if kind=='truefalse':
                correct=not variants or rng.choice([True,False])
                stem=f'{term} — {desc if correct else variants[0][1]}.'
                right=[str(correct).lower()]
            elif kind=='shortanswer':
                stem='Введите термин из лекции в именительном падеже.\n'+desc[:1].upper()+desc[1:]+'.'
                if 'ё' in term.lower():
                    right.append(term.lower().replace('ё','е'))
            elif i%2:
                stem=f'Какое определение соответствует понятию «{term}»?'
                right=[desc]
                wrong=[x[1] for x in variants]
            else:
                stem='Какому понятию соответствует это определение?\n'+desc[:1].upper()+desc[1:]+'.'
                wrong=[x[0] for x in variants]
        questions.append(dict(kind=kind, stem=stem, right=right, wrong=wrong, source=b['id'], feedback=feedback))
    return questions


def create(blocks, count, mode, warnings, seed):
    if mode=='codex':
        return intelligence.author(select_context(blocks, warnings),count)
    return local(blocks, count, warnings, seed)

