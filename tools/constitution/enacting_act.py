"""Add sections 1 to 22 of the Constitution of the Co-operative Republic of Guyana Act (Cap. 1:01) to constitution/act/.

Run from the repository root, with standard-library Python 3.10 or later and `pdftotext` (xpdf 4.x or poppler):

    python -X utf8 tools/constitution/enacting_act.py --src DIR             # fetch, check, write the files
    python -X utf8 tools/constitution/enacting_act.py --src DIR --commit    # ... and commit them on HEAD

Why: Act No. 2 of 1980 enacts the Constitution as its Schedule; its own sections 1 to 22 (the appointed day,
existing laws, transitional Parliament, President, Ministers, courts, officers, oaths, ...) carry the transitional
provisions. constitution/ held only the Schedule.

What it does:

1. Fetches Cap. 1:01 of the Laws of Guyana, revised edition L.R.O. 1/2022, from the Ministry of Legal Affairs
   (SOURCE) into DIR (unless already there).
2. Reads it with `pdftotext -layout`, from the long title to the Schedule's heading. On each page it drops the running
   heads and page numbers, finds the body's left edge (the commonest indent of long lines) and sets the marginal notes
   (left of the body, or right of it) apart. Paragraphs are the page's blank-line-separated blocks, joined into one
   line each; a block that starts "N." starts section N. The marginal notes (section titles, amending Acts) are left
   out: the layout does not tie them to one section reliably.
3. Writes constitution/act/sec-001.md ... sec-022.md (`# Section N`, then its paragraphs, as the repository's other
   Acts), constitution/act/long-title.md, and a README.md.
4. Checks each paragraph against a second reading (`pdftotext -raw`, which sets the margins apart as their own
   lines), letters and digits only: each must occur in it, whole or in at most three consecutive pieces (a
   paragraph broken by a page). It stops if any does not, or if sections 1 to 22 are not all found.
5. --commit: one commit, authored by Act No. 2 of 1980 at an address that cannot exist, dated noon in Georgetown on
   the appointed day, 6 October 1980 (section 4); committer Lexifina,
   dated now, never earlier than HEAD's committer date. The text is the 2022 revised edition's (as amended by
   Acts 23 of 1990, 2 of 2015 and 1 of 2016, which the margins name).
"""
import argparse
import datetime as dt
import hashlib
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
SOURCE = 'https://www.mola.gov.gy/laws/Volume 1 Cap. 1.01 - 3.041785162884.pdf'
OUT = ROOT / 'constitution' / 'act'
HEAD = re.compile(r'^\s*(L\.R\.O\. 1/2022|LAWS OF GUYANA|\d*\s*Cap\. 1:01 Constitution of the Co-operative Republic of Guyana|'
                  r'Constitution of the Co-operative Republic of Guyana Cap\. 1:01\s*\d*|_+)\s*$')
COMMITTER = ('Lexifina', 'guyana-law@lexifina.com')
AUTHOR = ('Act No. 2 of 1980', 'act-2-1980@lawsofguyana.invalid')


def pdftext(pdf: Path, mode: str) -> str:
    return subprocess.run(['pdftotext', '-enc', 'UTF-8', mode, str(pdf), '-'], capture_output=True, check=True).stdout.decode('utf-8')


def keep(s: str) -> str:
    return re.sub(r'[\W_]', '', s)


def covered(piece: str, stream: str) -> bool:
    pos, rest = 0, piece
    for _ in range(3):
        i = stream.find(rest, pos)
        if i >= 0:
            return True
        lo, hi = 0, len(rest)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if stream.find(rest[:mid], pos) >= 0:
                lo = mid
            else:
                hi = mid - 1
        if lo < 15:
            return False
        pos = stream.find(rest[:lo], pos) + lo
        rest = rest[lo:]
    return False


def parse(lay: str) -> tuple:
    start = lay.index('An Act to enact a new Constitution')
    start = lay.rfind('\n', 0, start) + 1
    end = re.search(r'\n\s*SCHEDULE\s*\n', lay[start:]).start() + start
    blocks, margins = [], []  # blocks: list of (text, margin texts seen beside it)
    for page in lay[start:end].split('\f'):
        lines = [l.rstrip() for l in page.split('\n') if not HEAD.match(l)]
        ind = Counter()
        for l in lines:
            if len(l.strip()) > 45:
                m = re.match(r'^(\s*\S.*?\S?)\s{2,}(?=\S)', l)
                lead = len(l) - len(l.lstrip())
                ind[m.end() if m and m.end() < 30 and lead == 0 else lead] += 1
        if not ind:
            continue
        left = ind.most_common(1)[0][0]
        cur, side = [], []
        for l in lines + ['']:
            m_left, body = l[:left].strip(), l[left:]
            if m_left and len(l) > left and l[left - 1] != ' ':  # a body line that starts left of the edge
                m_left, body = '', l
            m_right = ''
            m = re.match(r'^(.*?\S)\s{3,}(\S.{0,30})$', body)
            if m and len(m.group(1)) > 50:
                body, m_right = m.group(1), m.group(2)
            for s in (m_left, m_right):
                if s:
                    side.append(s)
            if body.strip():
                cur.append(body.strip())
            elif cur and not l.strip():
                blocks.append((cur, side))
                cur, side = [], []
        if cur:
            blocks.append((cur, side))
    return blocks


def join(lines: list) -> str:
    s = ''
    for piece in lines:
        m = re.search(r'(\w+)-$', s)
        if m and piece[:1].islower():  # a word broken at the line end: short prefixes (Co-, re-, non-) keep the hyphen
            s = (s if len(m.group(1)) <= 3 else s[:-1]) + piece
        else:
            s = s + ' ' + piece if s else piece
    return s


def git(*a, env=None):
    return subprocess.run(['git', *a], cwd=ROOT, capture_output=True, text=True, check=True, env=env).stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True, type=Path)
    ap.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    a.src.mkdir(parents=True, exist_ok=True)
    pdf = a.src / 'cap101.pdf'
    if not pdf.exists():
        req = urllib.request.Request(urllib.parse.quote(SOURCE, safe=':/'), headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=300) as r:
            pdf.write_bytes(r.read())
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    blocks = parse(pdftext(pdf, '-layout'))
    secs, cur, notes = {}, None, {}
    long_title = []
    for lines, side in blocks:
        text = join(lines)
        m = re.match(r'^(\d+)\.\s*(?=\S)', text)
        if m and (cur is None and m.group(1) == '1' or cur is not None and int(m.group(1)) == cur + 1):
            cur = int(m.group(1))
            secs[cur] = []
            notes[cur] = []
        if cur is None:
            long_title.append(text)
        else:
            secs[cur].append(text)
            notes[cur].extend(side)
    if sorted(secs) != list(range(1, 23)):
        sys.exit(f'sections found: {sorted(secs)}')
    raw = pdftext(pdf, '-raw')
    stream = keep(raw)
    paras = [p for v in secs.values() for p in v] + long_title
    ok = sum(1 for p in paras if covered(keep(p), stream))
    print(f'{ok}/{len(paras)} paragraphs found in the second reading; 22 sections')
    if ok != len(paras):
        for p in paras:
            if not covered(keep(p), stream):
                print('NOT FOUND:', p[:100])
        sys.exit(1)
    OUT.mkdir(parents=True, exist_ok=True)
    for n, ps in secs.items():
        (OUT / f'sec-{n:03d}.md').write_text(f'# Section {n}\n' + '\n'.join(ps) + '\n',
                                             encoding='utf-8', newline='\n')
    (OUT / 'long-title.md').write_text('\n'.join(long_title) + '\n', encoding='utf-8', newline='\n')
    (OUT / 'README.md').write_text(
        '# Constitution of the Co-operative Republic of Guyana Act (Cap. 1:01), sections 1 to 22\n\n'
        'Act No. 2 of 1980, which enacts the Constitution as its Schedule (constitution/): its long title and its own '
        'sections 1 to 22 (the transitional provisions), as the revised edition L.R.O. 1/2022 prints them (without '
        'its marginal notes).\n\n'
        f'Source: Ministry of Legal Affairs, Laws of Guyana, {SOURCE} (sha256 `{sha}`), retrieved '
        f'{dt.date.today().isoformat()}; see tools/constitution/enacting_act.py.\n', encoding='utf-8', newline='\n')
    if a.commit:
        floor = int(git('log', '-1', '--format=%ct', 'HEAD').strip())
        now = max(int(dt.datetime.now(dt.timezone.utc).timestamp()), floor)
        env = dict(os.environ, GIT_AUTHOR_NAME=AUTHOR[0], GIT_AUTHOR_EMAIL=AUTHOR[1],
                   GIT_AUTHOR_DATE=dt.datetime(1980, 10, 6, 12, tzinfo=ZoneInfo('America/Guyana')).isoformat(), GIT_COMMITTER_NAME=COMMITTER[0],
                   GIT_COMMITTER_EMAIL=COMMITTER[1], GIT_COMMITTER_DATE=f'{now} +0000')
        git('add', '--sparse', 'constitution/act', 'tools/constitution/enacting_act.py')
        msg = ('Constitution: the enacting Act\'s sections 1 to 22 (Act No. 2 of 1980)\n\n'
               'The transitional sections of the Constitution of the Co-operative Republic of Guyana Act, Cap. 1:01, '
               'as the revised edition L.R.O. 1/2022 prints them.\n\n'
               f'In-force: 1980-10-06\nSource: {SOURCE}\nKind: constitution\n')
        git('-c', f'user.name={COMMITTER[0]}', '-c', f'user.email={COMMITTER[1]}', 'commit', '-q', '-m', msg, env=env)
        print(git('log', '-1', '--format=%H').strip())


if __name__ == '__main__':
    main()
