"""Read visible Office paragraphs without starting Word or PowerPoint."""
from pathlib import Path
import posixpath
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def paragraphs(tree, ns):
    for p in tree.iter(ns+'p'):
        s = ''.join((e.text or '') if e.tag == ns+'t' else ' '
                    for e in p.iter() if e.tag in (ns+'t', ns+'br', ns+'tab'))
        if s.strip():
            yield ' '.join(s.split())


def read_file(path):
    with ZipFile(path) as z:
        remaining = 64 * 1024 * 1024

        def xml(name):
            nonlocal remaining
            remaining -= z.getinfo(name).file_size
            if remaining < 0:
                raise ValueError('Слишком большой объём XML в документе.')
            data = z.read(name)
            if b'<!DOCTYPE' in data or b'<!ENTITY' in data:
                raise ValueError('Служебные объявления XML не поддерживаются.')
            return ET.fromstring(data)

        if path.suffix.lower() == '.docx':
            for n, text in enumerate(paragraphs(xml('word/document.xml'), W), 1):
                yield f'абзац {n}', text
            return
        rels = {r.get('Id'): r.get('Target') for r in xml('ppt/_rels/presentation.xml.rels')
                if r.get('Type', '').endswith('/slide') and r.get('TargetMode') != 'External'}
        slides = xml('ppt/presentation.xml').findall(f'{P}sldIdLst/{P}sldId')
        for n, slide in enumerate(slides, 1):
            target = rels[slide.get(R+'id')]
            name = posixpath.normpath(posixpath.join('ppt', target)).lstrip('/')
            for text in paragraphs(xml(name), A):
                yield f'слайд {n}', text


def load(folder):
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(f'Нет папки {folder}')
    items, warnings = [], []
    for f in sorted(folder.iterdir(), key=lambda f: f.name.casefold()):
        if f.name.startswith('~$') or not f.is_file() or f.suffix.lower() not in ('.pptx', '.docx'):
            continue
        try:
            rows = list(read_file(f))
            if not rows:
                raise ValueError('нет доступного текста')
        except (OSError, BadZipFile, KeyError, ValueError, RuntimeError, ET.ParseError) as e:
            warnings.append(f'Пропущен файл «{f.name}» ({e})')
            continue
        for where, text in rows:
            for part in re.findall(r'.{1,1600}(?:\s|$)|.{1600}', text):
                items.append(dict(id=len(items)+1, file=f.name, where=where, text=part.strip()))
    if not items:
        raise ValueError('Нет читаемых DOCX или PPTX в выбранной папке.\n'+'\n'.join(warnings))
    return items, warnings

