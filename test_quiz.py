"""Offline regression tests. No Codex session and no network needed."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from collections import Counter

BASE = Path(__file__).resolve().parent
SCRIPTS = BASE / '.agents' / 'skills' / 'moodle-quiz' / 'scripts'
SAMPLE = BASE / 'Пример'
INPUT = BASE / 'Лекции'
sys.path.insert(0, str(SCRIPTS))

import lectures
import quiz
import moodle
import author


class QuizTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)

    def tool(self, *args, fails=False):
        run = subprocess.run(
            [sys.executable, '-X', 'utf8', '-B', str(SCRIPTS / 'quiz.py'), *map(str, args)],
            cwd=self.tmp, capture_output=True, encoding='utf-8',
        )
        if fails:
            self.assertNotEqual(run.returncode, 0)
            self.assertFalse(run.stdout)
            return json.loads(run.stderr)['error']
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_example(self):
        blocks,warnings=lectures.load(INPUT)
        self.assertFalse(warnings)
        self.assertEqual(len({b['file'] for b in blocks}),3)
        bank=json.loads((SAMPLE/'Банк.json').read_text(encoding='utf-8'))
        questions=bank['questions']
        self.assertEqual(Counter(q['kind'] for q in questions),
                         dict(single=9,multiple=2,shortanswer=2,truefalse=2))
        self.assertEqual(sorted(Counter(blocks[q['source']-1]['file'] for q in questions).values()),[5,5,5])
        for b in bank['blocks']:
            self.assertEqual(b,blocks[b['id']-1])
        moodle.export(bank,self.tmp)
        xml=(self.tmp/'Moodle.xml').read_bytes()
        self.assertEqual(xml.decode('utf-8'),(SAMPLE/'Moodle.xml').read_text(encoding='utf-8'))
        for n in ET.fromstring(xml).findall('question'):
            if n.findtext('single')=='false':
                self.assertEqual(sorted(int(x.get('fraction')) for x in n.findall('answer')),[-50,-50,50,50])
            elif n.get('type')=='truefalse':
                self.assertEqual([x.findtext('text') for x in n.findall('answer')],['true','false'])
        self.assertEqual(questions[11]['right'],['85'])
        self.assertEqual(questions[12]['right'],['87 %'])

    def test_offline_and_rebuild(self):
        info=self.tool('local',INPUT,'--seed','14')
        directory=Path(info['job'])
        bank=quiz.read(Path(info['bank']))
        self.assertEqual(len(bank['questions']),15)
        q=bank['questions'][0]
        q['stem']='Пример 1 < 2 & 3 > 2. Какой ответ верен?'
        quiz.save(directory/'Банк.json',bank)
        report=self.tool('export',directory/'Банк.json')
        self.assertEqual(info['xml'],report['xml'])
        root=ET.parse(directory/'Moodle.xml')
        self.assertEqual(q['stem'],root.findtext('question/questiontext/text'))
        self.assertIn('1 &lt; 2 &amp; 3 &gt; 2',(directory/'Проверка.html').read_text(encoding='utf8'))
        q['wrong'].append(q['right'][0])
        with self.assertRaisesRegex(ValueError,'Повтор'):
            moodle.export(bank,directory)

    def test_prose_and_bad_file(self):
        with self.assertRaises(ValueError):
            lectures.load(self.tmp)
        with ZipFile(self.tmp/'Реки.DOCX','w') as z:
            z.writestr('word/document.xml',f"""<w:document xmlns:w="{lectures.W[1:-1]}"><w:body>
             <w:p><w:r><w:t>Горные реки текут по долинам с большим уклоном.</w:t></w:r></w:p>
             <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Скорость течения зависит от рельефа местности и глубины русла.</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
             <w:p><w:r><w:t>Дождевые паводки могут резко повышать уровень воды в реке.</w:t></w:r></w:p>
             </w:body></w:document>""")
        (self.tmp/'~$Временный.docx').touch()
        (self.tmp/'Ошибка.pptx').touch()
        report=self.tool('local',self.tmp,'--count','3')
        bank=quiz.read(Path(report['bank']))
        self.assertEqual(sum('Пропущен файл' in w for w in bank['warnings']),1)
        self.assertEqual(len(bank['questions']),3)
        self.assertTrue(all('____' in q['stem'] for q in bank['questions']))

    def test_author_and_editor(self):
        sample = quiz.read(SAMPLE / 'Банк.json')
        info = self.tool('prepare',INPUT,'--category',sample['category'],
                         '--seed',sample['seed'],'--output','Тест с пробелами')
        job = Path(info['job'])
        self.assertEqual(len(info['files']),3)
        self.assertTrue(job.is_relative_to(self.tmp/'Тест с пробелами'))
        self.assertEqual(quiz.read(Path(info['context']))['blocks'],lectures.load(INPUT)[0])
        draft=quiz.read(SAMPLE / 'Черновик.json')
        quiz.save(Path(info['draft']),draft)
        checked=self.tool('check',job)
        self.assertEqual(checked['count'],15)
        self.assertFalse((job/'Moodle.xml').exists())
        edited=sample['questions']
        edited[3]['right'].append(edited[3]['right'][0].upper())
        quiz.save(Path(checked['edited']),edited)
        result=self.tool('finish',job)
        self.assertEqual(result['types'],checked['types'])
        self.assertEqual(sorted(result['by_file'].values()),[5,5,5])
        self.assertEqual(quiz.read(Path(result['bank'])),quiz.read(SAMPLE / 'Банк.json'))
        self.assertEqual(quiz.read(Path(info['draft'])), draft)
        self.assertEqual({p.name for p in job.iterdir()},
                         {'Черновик.json','Банк.json','Moodle.xml','Проверка.html'})
        self.assertEqual(Path(result['xml']).read_text(encoding='utf-8'),
                         (SAMPLE/'Moodle.xml').read_text(encoding='utf-8'))

    def test_correction_and_retry(self):
        info=self.tool('prepare',INPUT)
        job=Path(info['job'])
        draft=quiz.read(SAMPLE / 'Черновик.json')
        quiz.save(Path(info['draft']),draft[:-1])
        self.assertIn('15',self.tool('check',job,fails=True))
        quiz.save(Path(info['draft']),draft)
        checked=self.tool('check',job)
        edited=quiz.read(SAMPLE / 'Банк.json')['questions']
        quiz.save(Path(checked['edited']),list(reversed(edited)))
        self.assertIn('Редактор',self.tool('finish',job,fails=True))
        self.assertTrue(Path(info['context']).is_file())
        self.assertTrue(Path(info['draft']).is_file())
        self.assertFalse((job/'Moodle.xml').exists())
        self.assertFalse((job/'Банк.json').exists())
        quiz.save(Path(checked['edited']),edited)
        self.assertEqual(self.tool('finish',job)['count'],15)

    def test_bad_input(self):
        for n in (2,61):
            self.assertIn('60',self.tool('prepare',INPUT,'--count',n,fails=True))
        self.assertIn('категории',self.tool('prepare',INPUT,'--category','А/Б',fails=True))
        self.assertIn('Нет читаемых',self.tool('prepare',self.tmp,fails=True))
        self.assertEqual(list(self.tmp.iterdir()),[])

    def test_offline_determinism(self):
        args=('local',INPUT,'--count',9,'--seed',7)
        first,second=self.tool(*args),self.tool(*args)
        self.assertNotEqual(first['job'],second['job'])
        self.assertEqual(Path(first['xml']).read_bytes(),Path(second['xml']).read_bytes())
        self.assertEqual(first['mode'],'local')
        self.assertFalse(first['warnings'])

    def test_various_sizes(self):
        blocks,_=lectures.load(INPUT)
        for n in range(3,61):
            draft=author.local(blocks,n,[],n)
            moodle.validate(draft,blocks,draft=True)
            self.assertGreater(sum(q['kind']=='single' for q in draft),len(draft)/2)

    def test_source_and_key_checks(self):
        bank=json.loads((SAMPLE/'Банк.json').read_text(encoding='utf-8'))
        q=bank['questions'][0]
        q['right'].append('Ещё один ключ')
        with self.assertRaisesRegex(ValueError,'один ключ'):
            moodle.export(bank,self.tmp)
        q['source']=0
        with self.assertRaisesRegex(ValueError,'источник'):
            moodle.export(bank,self.tmp)
        self.assertFalse((self.tmp/'Moodle.xml').exists())


if __name__=='__main__':
    unittest.main()
