"""Local file tools for the moodle-quiz skill. The model works in Codex."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
from random import SystemRandom
import sys

import author
import lectures
import moodle


DRAFT = 'Черновик.json'
BANK = 'Банк.json'
CONTEXT = '.quiz-context.json'
EDITS = '.quiz-edited.json'


def read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except json.JSONDecodeError as exc:
        raise ValueError(f'{path.name}, строка {exc.lineno}, столбец {exc.colno}. {exc.msg}') from exc


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def start(folder, output, count, category, seed, *, offline=False):
    if not 3 <= count <= 60:
        raise ValueError('Укажите от 3 до 60 вопросов.')
    moodle.check_category(category)
    blocks, warnings = lectures.load(folder)
    if not offline:
        blocks = author.select_context(blocks, warnings)
    if seed is None:
        seed = SystemRandom().randrange(2**32)
    job = Path(output).resolve() / datetime.now().strftime('%Y-%m-%d_%H-%M-%S_%f')
    job.mkdir(parents=True, exist_ok=False)
    context = dict(category=category.strip(), count=count, seed=seed, blocks=blocks,
                   warnings=warnings, mode='local' if offline else 'codex')
    return job, context


def prepare(**params):
    job, ctx = start(**params)
    save(job / CONTEXT, ctx)
    return dict(job=str(job), context=str(job / CONTEXT), draft=str(job / DRAFT),
                count=ctx['count'], category=ctx['category'], warnings=ctx['warnings'],
                files=dict(Counter(b['file'] for b in ctx['blocks'])))


def load_draft(job):
    ctx = read(job / CONTEXT)
    draft = moodle.clean(read(job / DRAFT))
    if len(draft) != ctx['count']:
        raise ValueError(f"В черновике {len(draft)} вопросов. Запрошено {ctx['count']}.")
    moodle.validate(draft, ctx['blocks'], draft=True)
    return ctx, draft


def check(job):
    ctx, draft = load_draft(job)
    return dict(job=str(job), edited=str(job / EDITS), count=len(draft),
                types=dict(Counter(q['kind'] for q in draft)), warnings=ctx['warnings'])


def summary(job, bank):
    files = {b['id']: b['file'] for b in bank['blocks']}
    questions = bank['questions']
    return dict(job=str(job), mode=bank['mode'], category=bank['category'],
                count=len(questions), types=dict(Counter(q['kind'] for q in questions)),
                by_file=dict(Counter(files[q['source']] for q in questions)),
                warnings=bank['warnings'], xml=str(job / 'Moodle.xml'),
                review=str(job / 'Проверка.html'), bank=str(job / BANK))


def publish(job, ctx, questions):
    sources = {q['source'] for q in questions}
    refs = [b for b in ctx['blocks'] if b['id'] in sources]
    warnings = list(ctx['warnings'])
    for name in sorted({b['file'] for b in ctx['blocks']} - {b['file'] for b in refs}):
        warnings.append('Нет заданий по файлу «' + name + '».')
    bank = dict(category=ctx['category'], mode=ctx['mode'], seed=ctx['seed'],
                questions=questions, blocks=refs, warnings=warnings)
    moodle.export(bank, job)
    save(job / BANK, bank)
    return summary(job, bank)


def finish(job):
    ctx, draft = load_draft(job)
    edited = moodle.clean(read(job / EDITS))
    moodle.validate(edited, ctx['blocks'])
    if [(q['kind'], q['source']) for q in edited] != [(q['kind'], q['source']) for q in draft]:
        raise ValueError('Редактор изменил число, типы, порядок или источники заданий.')
    result = publish(job, ctx, edited)
    # Keep temporary inputs for correction if validation fails. On success the
    # evidence needed for review and re-export is already in the bank.
    for name in (CONTEXT, EDITS):
        try:
            (job / name).unlink()
        except OSError:
            result['warnings'].append(f'В папке остался служебный файл {name}.')
    return result


def local(**params):
    job, ctx = start(**params, offline=True)
    draft = author.local(ctx['blocks'], ctx['count'], ctx['warnings'], ctx['seed'])
    save(job / DRAFT, draft)
    edited = [dict(q, title=q['feedback'].split(' — ')[0][:68]) for q in draft]
    return publish(job, ctx, moodle.clean(edited))


def reexport(path):
    path = path.resolve()
    bank = read(path)
    moodle.clean(bank['questions'])
    moodle.export(bank, path.parent)
    return {**summary(path.parent, bank), 'bank': str(path)}


def parse(argv):
    parser = argparse.ArgumentParser(description='Работа с файлами навыка moodle-quiz')
    commands = parser.add_subparsers(required=True)
    for func, help_text in [(prepare, 'Подготовить фрагменты для автора'),
                            (local, 'Составить тест по шаблонам без ИИ')]:
        cmd = commands.add_parser(func.__name__, help=help_text)
        cmd.set_defaults(func=func)
        cmd.add_argument('folder', type=Path, nargs='?', default=Path('Лекции'))
        cmd.add_argument('--count', type=int, default=15)
        cmd.add_argument('--category', default='Тест по лекциям')
        cmd.add_argument('--output', type=Path, default=Path('Результаты'))
        cmd.add_argument('--seed', type=int)
    for func, help_text in [(check, 'Проверить черновик автора'),
                            (finish, 'Проверить редакцию и собрать Moodle XML')]:
        cmd = commands.add_parser(func.__name__, help=help_text)
        cmd.set_defaults(func=func)
        cmd.add_argument('job', type=Path)
    cmd = commands.add_parser('export', help='Пересобрать XML и HTML по Банк.json')
    cmd.set_defaults(func=reexport)
    cmd.add_argument('path', type=Path)
    return vars(parser.parse_args(argv))


def main(argv=None):
    params = parse(argv)
    func = params.pop('func')
    try:
        result = func(**params)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
