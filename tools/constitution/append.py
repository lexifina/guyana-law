"""Add instruments the constitution names that are published only as page scans, as reference texts.

Run from the repository root, with standard-library Python 3.10 or later:

    python -X utf8 tools/constitution/append.py list
    python -X utf8 tools/constitution/append.py check  ITEM [--src DIR]   # fetch the scan, check its sha256,
                                                                          # compare the held text with a fresh OCR
    python -X utf8 tools/constitution/append.py commit ITEM               # write README.md and make the commit

What it does:

1. `check` fetches the official page scan (legislation.gov.uk, The National Archives) into DIR (default
   `.cache/constitution/`), checks its sha256 against the one recorded below, and, when pypdfium2 and Tesseract are
   installed, OCRs every page and compares the held transcription with it word by word (letters and digits only,
   in order, ignoring Markdown heading lines), printing each stretch that differs. The transcription was made from
   two OCR passes of the scan; every word the passes disagreed on was read on the page image. The held files are
   the transcription: one file per section/article (`# Section N`, the side-note heading, then one line per
   numbered paragraph as printed), as tools/constitution/ukleg.py lays out texts it takes from legislation.gov.uk XML.
2. `commit` writes the folder's README.md (instrument, date, in-force basis, source and sha256, the provision of
   the constitution that names it, and that it is a reference text) and makes one commit: author the enacting
   body at an address that cannot exist, dated noon UTC on the in-force day (before 1970: 1970-01-01, the true
   date in the `In-force:` trailer), `Kind: reference`; committer Lexifina, dated now, never earlier than HEAD's
   committer date.
"""
import argparse
import datetime as dt
import hashlib
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ITEMS = {
    'bna1965': dict(
        title='British Nationality Act 1965',
        dir='foreign/united-kingdom/1965-british-nationality-act',
        uri='ukpga/1965/34',
        pdf='https://www.legislation.gov.uk/ukpga/1965/34/pdfs/ukpga_19650034_en.pdf',
        sha256='0f6c2ca7b424ec6640298db8e60df152e2ccdbd1b2cdee92cda5f444f5460306',
        author='Parliament of the United Kingdom',
        in_force='1965-10-05',
        basis='s. 5(4): "shall come into force at the expiration of the period of two months beginning with the date '
              'on which it is passed"; passed 5 August 1965',
        named='art. 47(2)',
    ),
}


def git(*a, env=None):
    return subprocess.run(['git', *a], cwd=ROOT, check=True, capture_output=True, text=True, env=env).stdout


def words(text: str) -> list:
    text = re.sub(r'-\s*\n\s*', '', text)
    return re.findall(r'[a-z0-9]+', text.lower())


def held_words(folder: Path) -> list:
    out = []
    for f in sorted(folder.glob('*.md')):
        if f.name == 'README.md':
            continue
        out += words('\n'.join(l for l in f.read_text(encoding='utf-8').splitlines() if not l.startswith('#')))
    return out


def fetch(it: dict, src: Path) -> Path:
    src.mkdir(parents=True, exist_ok=True)
    pdf = src / it['pdf'].rsplit('/', 1)[1]
    if not pdf.exists():
        req = urllib.request.Request(it['pdf'], headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=300) as r:
            pdf.write_bytes(r.read())
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    print(f'{pdf.name} sha256 {sha} {"OK" if sha == it["sha256"] else "DIFFERS from " + it["sha256"]}')
    return pdf


def ocr(pdf: Path) -> str:
    try:
        import pypdfium2
    except ImportError:
        print('pypdfium2 not installed: OCR comparison skipped')
        return ''
    exe = shutil.which('tesseract') or 'C:/Program Files/Tesseract-OCR/tesseract.exe'
    doc, out = pypdfium2.PdfDocument(str(pdf)), []
    for i in range(len(doc)):
        bm = doc[i].render(scale=4.0, grayscale=True)
        pgm = pdf.with_suffix(f'.p{i + 1:03d}.pgm')
        w, h, stride = bm.width, bm.height, bm.stride
        buf = bytes(bm.buffer)
        with open(pgm, 'wb') as fh:
            fh.write(f'P5 {w} {h} 255\n'.encode())
            for y in range(h):
                fh.write(buf[y * stride:y * stride + w])
        env = dict(os.environ, OMP_THREAD_LIMIT='1')
        out.append(subprocess.run([exe, str(pgm), '-', '--psm', '4', '-l', 'eng'], capture_output=True, text=True,
                                  encoding='utf-8', env=env).stdout)
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['list', 'check', 'commit'])
    ap.add_argument('item', nargs='?')
    ap.add_argument('--src', default=str(ROOT / '.cache' / 'constitution'))
    ap.add_argument('--slug', default='guyana')
    a = ap.parse_args()
    if a.cmd == 'list':
        for k, it in ITEMS.items():
            print(k, it['dir'], it['in_force'])
        return
    it = ITEMS[a.item]
    folder = ROOT / it['dir']
    if a.cmd == 'check':
        pdf = fetch(it, Path(a.src))
        text = ocr(pdf)
        if text:
            import difflib
            o, t = words(text), held_words(folder)
            sm = difflib.SequenceMatcher(None, o, t, autojunk=False)
            print(f'ocr {len(o)} words, held {len(t)} words, ratio {sm.ratio():.4f}')
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag != 'equal':
                    print(tag, ' '.join(o[i1:i2]), '->', ' '.join(t[j1:j2]))
        return
    url = it['pdf']
    (folder / 'README.md').write_text(
        f'# {it["title"]}\n\n{it["title"]}, as enacted; in force {it["in_force"]} ({it["basis"]}).\n\n'
        f'A reference text: it is not a law of this state; the constitution names it ({it["named"]}).\n\n'
        f'Source: legislation.gov.uk (The National Archives), {url} (page scan of the printed text, sha256 '
        f'`{it["sha256"]}`), transcribed and checked against the scan; see tools/constitution/append.py.\n',
        encoding='utf-8', newline='\n')
    floor = int(git('log', '-1', '--format=%ct', 'HEAD').strip())
    now = max(int(dt.datetime.now(dt.timezone.utc).timestamp()), floor)
    day = it['in_force'] if it['in_force'] >= '1970-01-01' else '1970-01-01'
    email = f'{a.slug}-law@lexifina.com'
    env = dict(os.environ, GIT_AUTHOR_NAME=it['author'],
               GIT_AUTHOR_EMAIL=f'{it["uri"].replace("/", "-").lower()}@legislation-gov-uk.invalid',
               GIT_AUTHOR_DATE=f'{day}T12:00:00+00:00', GIT_COMMITTER_NAME='Lexifina', GIT_COMMITTER_EMAIL=email,
               GIT_COMMITTER_DATE=f'{now} +0000')
    git('add', '--sparse', it['dir'], 'tools/constitution/append.py')
    msg = (f'Foreign: {it["title"]} (reference text, as enacted)\n\nNamed by the constitution ({it["named"]}). '
           f'Transcribed from the official page scan.\n\n'
           f'In-force: {it["in_force"]}\nSource: https://www.legislation.gov.uk/{it["uri"]}/enacted\nKind: reference\n')
    git('-c', 'user.name=Lexifina', '-c', f'user.email={email}', 'commit', '-q', '-m', msg, env=env)
    print(git('log', '-1', '--format=%H').strip())


if __name__ == '__main__':
    sys.exit(main())
