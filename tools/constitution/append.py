"""Add instruments the constitution names that are published only as page scans, as reference texts.

Run from the repository root, with standard-library Python 3.10 or later:

    python -X utf8 tools/constitution/append.py list
    python -X utf8 tools/constitution/append.py check  ITEM [--src DIR]   # fetch the scan, check its sha256,
                                                                          # compare the held text with a fresh OCR
    python -X utf8 tools/constitution/append.py commit ITEM               # write README.md and make the commit
    python -X utf8 tools/constitution/append.py commit ITEM --message M   # a later commit on the same item (e.g.
                                                                          # corrections), M as its subject line
    python -X utf8 tools/constitution/append.py notes                     # constitution/notes.json + README line

What it does:

1. `check` fetches the official page scan (legislation.gov.uk, The National Archives) into DIR (default
   `.cache/constitution/`), checks its sha256 against the one recorded below, and, when pypdfium2 and Tesseract are
   installed, OCRs every page and compares the held transcription with it word by word (letters and digits only,
   in order, ignoring Markdown heading lines), printing each stretch that differs. The transcription was made from
   two OCR passes of the scan; every word the passes disagreed on was read on the page image,
   and every line where they or the transcription differed was proof-read again on the page image. The held files are
   the transcription: one file per section/article (`# Section N`, the side-note heading, then one line per
   numbered paragraph as printed), as tools/constitution/ukleg.py lays out texts it takes from legislation.gov.uk XML.
2. `commit` writes the folder's README.md (instrument, date, in-force basis, source and sha256, the provision of
   the constitution that names it, and that it is a reference text) and makes one commit: author the enacting
   body at an address that cannot exist, dated noon UTC on the in-force day (before 1970: 1970-01-01, the true
   date in the `In-force:` trailer), `Kind: reference`; committer Lexifina, dated now, never earlier than HEAD's
   committer date.
3. `notes` writes constitution/notes.json (NOTES below: what the two revised editions changed, from the 2022
   edition's own "Amended by" list and a word comparison of the versions) and one line in constitution/README.md,
   and commits them (`Kind: documentation`, author the Ministry of Legal Affairs, dated noon on 2022-12-31).
"""
import argparse
import datetime as dt
import hashlib
import json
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
    'gio1966': dict(
        title='Guyana Independence Order 1966',
        dir='foreign/united-kingdom/1966-guyana-independence-order',
        uri='uksi/1966/575',
        pdf='https://www.legislation.gov.uk/uksi/1966/575/pdfs/uksi_19660575_en.pdf',
        sha256='cad1de305fd7968a48fbdd69d95569be6b48b008414379ab245f15b8693834aa',
        author='Privy Council',
        in_force='1966-05-26',
        basis='s. 1(2): "this Order shall come into operation on 26th May 1966", sections 4 and 13 on 16 May 1966; '
              'Schedule 2 is the Constitution of Guyana of 1966, in schedule-02/ (arrangement, preamble, art-NNN.md, '
              'sch-N.md); footnotes.md holds the page footnotes',
        named='Act No. 2 of 1980, s. 3, and art. 152',
    ),
}

ORDER = ['long-title', 'section', 'schedule-01', 'arrangement', 'preamble', 'art', 'sch', 'explanatory-note']

NOTES = {
    "status": [],
    "notes": [
        {
            "provision": "Constitution (whole text), version of 2012-12-31",
            "note": "Revised edition of the Laws of Guyana authorised by L.R.O. 1/2012 (Law Revision Act, Cap. 2:02, s. 11). Its changes against the 2009 text are revision edits (gender-neutral wording, punctuation, capitalisation, corrections of the earlier consolidation); the official \"Amended by\" list names no Act between 5 of 2009 and 2 of 2015.",
            "source": "https://web.archive.org/web/20210404214043id_/https://mola.gov.gy/sites/default/files/Cap.101%20Constitution.pdf"
        },
        {
            "provision": "Constitution (whole text), version of 2022-12-31",
            "note": "Revised edition authorised by L.R.O. 1/2022 (\"Current Authorised Pages 1 - 338 ... 1/2022\"). Its \"Amended by\" list names no Act after 1 of 2016; its changes against the 2016 text are revision edits only.",
            "source": "https://www.mola.gov.gy/laws/Volume 1 Cap. 1.01 - 3.041785162884.pdf"
        },
        {
            "provision": "Constitution, amending Acts 2007-2022",
            "note": "Amended by (2022 edition, after 2006): 22 of 2007 (in the 2007-08-28 version), 5 of 2009 (Art. 119D, 2009-03-17), 2 of 2015 and 1 of 2016 (Third Schedule); each is held as its own dated commit.",
            "source": "https://www.mola.gov.gy/laws/Volume 1 Cap. 1.01 - 3.041785162884.pdf"
        }
    ]
}
NOTES_LINE = ('Notes: [notes.json](notes.json) records the revised editions (L.R.O. 1/2012, 1/2022) behind the two '
              'versions no Act explains, and the amending Acts since 2007.')


def git(*a, env=None):
    return subprocess.run(['git', *a], cwd=ROOT, check=True, capture_output=True, text=True, env=env).stdout


def words(text: str) -> list:
    text = re.sub(r'-\s*\n\s*', '', text)
    return re.findall(r'[a-z0-9]+', text.lower())


def held_words(folder: Path) -> list:
    out = []
    def key(f):
        stem = f.stem
        rank = next((i for i, k in enumerate(ORDER) if stem.startswith(k)), len(ORDER))
        return rank, stem
    for f in sorted(folder.rglob('*.md'), key=key):
        if f.name in ('README.md', 'footnotes.md'):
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


def notes(slug: str):
    d = ROOT / 'constitution'
    (d / 'notes.json').write_text(json.dumps(NOTES, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    readme = (d / 'README.md').read_text(encoding='utf-8')
    if NOTES_LINE not in readme:
        (d / 'README.md').write_text(readme.rstrip('\n') + '\n\n' + NOTES_LINE + '\n', encoding='utf-8', newline='\n')
    floor = int(git('log', '-1', '--format=%ct', 'HEAD').strip())
    now = max(int(dt.datetime.now(dt.timezone.utc).timestamp()), floor)
    email = f'{slug}-law@lexifina.com'
    env = dict(os.environ, GIT_AUTHOR_NAME='Ministry of Legal Affairs, Laws of Guyana',
               GIT_AUTHOR_EMAIL='mola@lawsofguyana.invalid', GIT_AUTHOR_DATE='2022-12-31T12:00:00-04:00',
               GIT_COMMITTER_NAME='Lexifina', GIT_COMMITTER_EMAIL=email, GIT_COMMITTER_DATE=f'{now} +0000')
    git('add', '--sparse', 'constitution/notes.json', 'constitution/README.md', 'tools/constitution/append.py')
    msg = ('Constitution: notes on the revised editions of 2012 and 2022\n\n'
           'The versions of 2012-12-31 and 2022-12-31 are the revised editions authorised by L.R.O. 1/2012 and\n'
           'L.R.O. 1/2022; the official "Amended by" list names no Act after 1 of 2016, and every Act it names\n'
           'since 2007 (5 of 2009, 2 of 2015, 1 of 2016) is held as its own dated commit.\n\n'
           'In-force: 2022-12-31\nSource: https://www.mola.gov.gy/laws-of-guyana\nKind: documentation\n')
    git('-c', 'user.name=Lexifina', '-c', f'user.email={email}', 'commit', '-q', '-m', msg, env=env)
    print(git('log', '-1', '--format=%H').strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['list', 'check', 'commit', 'notes'])
    ap.add_argument('item', nargs='?')
    ap.add_argument('--src', default=str(ROOT / '.cache' / 'constitution'))
    ap.add_argument('--slug', default='guyana')
    ap.add_argument('--message', help='subject line of a later commit on the same item, e.g. corrections')
    a = ap.parse_args()
    if a.cmd == 'list':
        for k, it in ITEMS.items():
            print(k, it['dir'], it['in_force'])
        return
    if a.cmd == 'notes':
        return notes(a.slug)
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
    made = 'made' if it['uri'].startswith('uksi') else 'enacted'
    (folder / 'README.md').write_text(
        f'# {it["title"]}\n\n{it["title"]}, as {made}; in force {it["in_force"]} ({it["basis"]}).\n\n'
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
    msg = (f'{a.message}\n\n' if a.message else
           f'Foreign: {it["title"]} (reference text, as {made})\n\nNamed by the constitution ({it["named"]}). '
           f'Transcribed from the official page scan.\n\n')
    msg += (
           f'In-force: {it["in_force"]}\nSource: https://www.legislation.gov.uk/{it["uri"]}/{made}\nKind: reference\n')
    git('-c', 'user.name=Lexifina', '-c', f'user.email={email}', 'commit', '-q', '-m', msg, env=env)
    print(git('log', '-1', '--format=%H').strip())


if __name__ == '__main__':
    sys.exit(main())
