"""Launch GUI with no arguments, or run the same workflow from the CLI."""
from argparse import ArgumentParser
from datetime import datetime
import json
from pathlib import Path
from random import SystemRandom
import sys

import author
import lectures
import moodle

BASE = Path(__file__).resolve().parent
INPUT = BASE/'Лекции'
OUT = BASE/'Результаты'


def save(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2), encoding='utf-8')


def generate(folder=INPUT, output=OUT, category='Тест по лекциям', count=15, mode='local',
             seed=None, progress=print):
    if not 3<=count<=60:
        raise ValueError('Укажите от 3 до 60 вопросов.')
    if not category.strip() or len(category)>120 or any(c in category for c in '/\\'):
        raise ValueError('Введите название категории до 120 знаков без косых черт.')
    if mode not in ('codex','local'):
        raise ValueError('Неизвестный режим.')
    progress('Чтение лекций DOCX и PPTX…')
    blocks,warnings=lectures.load(folder)
    seed=seed if seed is not None else SystemRandom().randrange(2**32)
    directory=Path(output)/datetime.now().strftime('%Y-%m-%d_%H-%M-%S_%f')
    directory.mkdir(parents=True,exist_ok=False)
    progress(f'Агент 1 составляет вопросы по материалам из {len({b["file"] for b in blocks})} файл(ов)…')
    draft=author.create(blocks,count,mode,warnings,seed)
    if mode=='codex' and len(draft)!=count:
        warnings.append(f'Агент составил {len(draft)} из запрошенных {count} вопросов.')
    save(directory/'Черновик.json',draft)
    progress('Агент 2 проверяет ответы и готовит Moodle XML…')
    try:
        questions=moodle.clean(moodle.prepare(draft,blocks,mode))
        sources={q['source'] for q in questions}
        refs=[b for b in blocks if b['id'] in sources]
        for name in sorted({b['file'] for b in blocks}-{b['file'] for b in refs}):
            warnings.append('Нет заданий по файлу «'+name+'».')
        bank=dict(category=category.strip(),mode=mode,seed=seed,questions=questions,blocks=refs,warnings=warnings)
        save(directory/'Банк.json',bank)
        moodle.export(bank,directory)
    except Exception as e:
        raise ValueError(f'{e}\nМатериалы для проверки сохранены в {directory}') from e
    return directory, bank


def reexport(path):
    path=Path(path).resolve()
    bank=json.loads(path.read_text(encoding='utf-8-sig'))
    moodle.clean(bank['questions'])
    moodle.export(bank,path.parent)
    return path.parent,bank


def cli():
    p=ArgumentParser(description='Тест по лекциям для банка вопросов Moodle')
    p.add_argument('folder',type=Path,nargs='?',default=INPUT,help='папка DOCX и PPTX')
    p.add_argument('--mode', choices=['codex','local'],default='local',help='codex отправляет текст в Codex, local работает без сети')
    p.add_argument('--count',type=int,default=15,help='число вопросов, от 3 до 60')
    p.add_argument('--category', default='Тест по лекциям',help='категория Moodle')
    p.add_argument('--output',type=Path,default=OUT,help='родительская папка результатов')
    p.add_argument('--seed',type=int,help='число для воспроизводимого перемешивания')
    p.add_argument('--export',type=Path,help='пересобрать XML по исправленному Банк.json')
    a=p.parse_args()
    directory,bank=(reexport(a.export) if a.export else
                    generate(a.folder,a.output,a.category,a.count,a.mode,a.seed))
    for warning in bank['warnings']:
        print(warning)
    print(f"Готово заданий — {len(bank['questions'])}\n{directory/'Moodle.xml'}")


if __name__=='__main__':
    if len(sys.argv)==1:
        from window import launch
        launch(generate, reexport, INPUT, OUT)
    else:
        try:
            cli()
        except Exception as exc:
            sys.exit('Ошибка. '+str(exc))

