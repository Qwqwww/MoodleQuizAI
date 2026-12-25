"""Offline regression tests. No Codex session and no network needed."""
import json
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from unittest.mock import patch
from collections import Counter

import lectures
import main
import moodle
import author

SAMPLE=main.BASE/'Пример'


class QuizTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)

    def test_example(self):
        blocks,warnings=lectures.load(main.INPUT)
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
        self.assertEqual(xml,(SAMPLE/'Moodle.xml').read_bytes())
        for n in ET.fromstring(xml).findall('question'):
            if n.findtext('single')=='false':
                self.assertEqual(sorted(int(x.get('fraction')) for x in n.findall('answer')),[-50,-50,50,50])
            elif n.get('type')=='truefalse':
                self.assertEqual([x.findtext('text') for x in n.findall('answer')],['true','false'])
        self.assertEqual(questions[11]['right'],['85'])
        self.assertEqual(questions[12]['right'],['87 %'])

    def test_offline_and_rebuild(self):
        directory,bank=main.generate(output=self.tmp,seed=14,progress=lambda _:None)
        self.assertEqual(len(bank['questions']),15)
        q=bank['questions'][0]
        q['stem']='Пример 1 < 2 & 3 > 2. Какой ответ верен?'
        main.save(directory/'Банк.json',bank)
        main.reexport(directory/'Банк.json')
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
        _,bank=main.generate(self.tmp,self.tmp,count=3,progress=lambda _:None)
        self.assertEqual(sum('Пропущен файл' in w for w in bank['warnings']),1)
        self.assertEqual(len(bank['questions']),3)
        self.assertTrue(all('____' in q['stem'] for q in bank['questions']))

    def test_two_sessions(self):
        draft=json.loads((SAMPLE/'Черновик.json').read_text(encoding='utf-8'))
        edited=json.loads((SAMPLE/'Банк.json').read_text(encoding='utf-8'))['questions']
        edited[3]['right'].append(edited[3]['right'][0].upper())
        with patch('intelligence.invoke',side_effect=[draft,edited]) as call:
            _,bank=main.generate(output=self.tmp,mode='codex',progress=lambda _:None)
            self.assertEqual(call.call_count,2)
            self.assertEqual(call.call_args.args[1]['draft'],draft)
            self.assertTrue(call.call_args.kwargs['editor'])
            self.assertEqual(len(bank['questions'][3]['right']),1)

    def test_various_sizes(self):
        blocks,_=lectures.load(main.INPUT)
        for n in range(3,61):
            draft=author.local(blocks,n,[],n)
            qs=moodle.prepare(draft,blocks,'local')
            moodle.validate(qs,blocks)
            self.assertGreater(sum(q['kind']=='single' for q in qs),len(qs)/2)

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

