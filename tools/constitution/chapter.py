"""Add an Act of the Laws of Guyana that the Constitution names, from the Ministry of Legal Affairs' revised edition.

Run from the repository root, with standard-library Python 3.10 or later and `pdftotext` (xpdf 4.x or poppler):

    python -X utf8 tools/constitution/chapter.py --src DIR KEY             # fetch, check, write the files
    python -X utf8 tools/constitution/chapter.py --src DIR KEY --commit    # ... and commit them on HEAD

KEY is one of CHAPTERS: defence (Defence Act, Cap. 15:01; Constitution arts 197, 197A) or inquiry (Commissions of
Inquiry Act, Cap. 19:03; art. 225).

What it does (as tools/constitution/enacting_act.py does for Cap. 1:01):

1. Fetches the chapter's PDF from mola.gov.gy into DIR (unless already there).
2. Reads it with `pdftotext -layout` from the long title to its subsidiary legislation (or the end). On each page it
   drops the running heads and page numbers, finds the body's left edge (the commonest start of long lines) and sets
   the marginal notes apart (left out: the section titles and amending Acts the margins print). Paragraphs are the
   blank-line-separated blocks, one line each (a paragraph that fails the check in step 4 only because one to four
   margin words were read onto its start loses those words); a block that starts "N." (or "NA.") with N above the last section
   starts section N; a "... SCHEDULE" heading starts a Schedule. A Schedule any of whose paragraphs fails the check
   in step 4 (a table set in columns) is left out and named in the README.
3. Writes <slug>/long-title.md, <slug>/sec-NNN.md (`# Section N`), <slug>/sch-N.md (`# ... Schedule`) and README.md,
   the layout of the repository's other chapters (evidence/, ...).
4. Checks each paragraph against a second reading (`pdftotext -raw`), letters and digits only: each must occur in
   it, whole or in at most three consecutive pieces. It stops if any does not.
5. --commit: one commit, authored by the revised edition (the Ministry of Legal Affairs), dated noon in Georgetown on
   the edition's date (31 December 2012 for L.R.O. 1/2012, as the repository's other chapters), `In-force:` that
   day; committer Lexifina, dated now, never earlier than HEAD's committer date.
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
CHAPTERS = {
    'defence': {'slug': 'defence', 'cap': '15:01', 'title': 'Defence Act', 'running': 'Defence',
                'url': 'https://www.mola.gov.gy/laws/Volume 5 Cap. 12.22 - 17.021696969797.pdf', 'edition': 'L.R.O. 1/2012',
                'named': 'arts 197 and 197A'},
    'inquiry': {'slug': 'commissions-of-inquiry', 'cap': '19:03', 'title': 'Commissions of Inquiry Act',
                'running': 'Commissions of Inquiry',
                'url': 'https://www.mola.gov.gy/laws/Volume 6 Cap. 18.01 - 23.011696968487.pdf', 'edition': 'L.R.O. 1/2012',
                'named': 'art. 225'},
}
EDITION_DAY = {'L.R.O. 1/2012': '2012-12-31', 'L.R.O. 1/2022': '2022-12-31'}
COMMITTER = ('Lexifina', 'guyana-law@lexifina.com')
AUTHOR = ('Ministry of Legal Affairs, Laws of Guyana', 'mola@lawsofguyana.invalid')
HEAD = None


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


def head_re(ch: dict):
    cap = re.escape(ch['cap'])
    return re.compile(r'^\s*(L\.R\.O\. 1/20\d\d|\d*\s*LAWS OF GUYANA\s*(Cap\. ' + cap + r')?\s*\d*|\d*\s*Cap\. ' + cap
                      + r'\s*(LAWS OF GUYANA)?\s*\d*|' + re.escape(ch['running']) + r'|_+|\d{1,4}|c\. \d+:\d+)\s*$')


def parse(lay: str, ch: dict) -> tuple:
    global HEAD
    HEAD = head_re(ch)
    start = re.search(r'An Act to ', lay).start()
    start = lay.rfind('\n', 0, start) + 1
    m = re.search(r'\n\s*SUBSIDIARY LEGISLATION\s*\n', lay[start:])
    end = m.start() + start if m else len(lay)
    blocks, margins = [], []  # blocks: list of (text, margin texts seen beside it)
    for page in lay[start:end].split('\f'):
        lines = [l.rstrip() for l in page.split('\n') if not HEAD.match(l)]
        ind = Counter()
        for l in lines:
            if len(l.strip()) > 45:
                m = re.match(r'^(\S.{0,24}?)\s{3,}(?=\S)', l)
                lead = len(l) - len(l.lstrip())
                ind[m.end() if m and lead == 0 else lead] += 1
        if not ind:
            continue
        left = ind.most_common(1)[0][0]
        cur, side = [], []
        for l in lines + ['']:
            m_left, body = l[:left].strip(), l[left:]
            if m_left and len(l) > left and l[left - 1] != ' ':  # a body line that starts left of the edge
                k = l.rfind(' ', 0, left)
                if 10 <= k and re.match(r'^\S+(?: \S+)?,? ?$', l[:k].strip() + ' ') and len(l[:k].strip()) <= 16:
                    m_left, body = l[:k].strip(), l[k:]  # a margin note set one space from the body
                else:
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


ORD = {'FIRST': 1, 'SECOND': 2, 'THIRD': 3, 'FOURTH': 4, 'FIFTH': 5, 'SIXTH': 6, 'SEVENTH': 7, 'EIGHTH': 8}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True, type=Path)
    ap.add_argument('key', choices=sorted(CHAPTERS))
    ap.add_argument('--commit', action='store_true')
    a = ap.parse_args()
    ch = CHAPTERS[a.key]
    a.src.mkdir(parents=True, exist_ok=True)
    pdf = a.src / f'cap-{ch["cap"].replace(":", "-")}.pdf'
    if not pdf.exists():
        req = urllib.request.Request(urllib.parse.quote(ch['url'], safe=':/'), headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=300) as r:
            pdf.write_bytes(r.read())
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    blocks = parse(pdftext(pdf, '-layout'), ch)
    units, order, cur_sec, cur = {}, [], 0, 'long-title'
    units[cur] = []
    order.append(cur)
    for lines, side in blocks:
        text = join(lines)
        sm = re.match(r'^(?:\{|\[)?([A-Z]+ )?SCHEDULE\b', text)
        m = re.match(r'^(\d+)([A-Z]{0,2})\.\s*(?=\S|$)', text)
        if sm and len(text) < 40 and not cur.startswith('sch-') or sm and cur.startswith('sch-') and len(text) < 40:
            n = ORD.get((sm.group(1) or '').strip(), 1 if not sm.group(1) else None)
            if n is None:
                sys.exit(f'schedule heading not read: {text}')
            cur = f'sch-{n}'
            units[cur] = [text]
            order.append(cur)
            continue
        if m and not cur.startswith('sch-') and int(m.group(1)) >= max(cur_sec, 1) and (int(m.group(1)) > cur_sec or m.group(2)):
            cur_sec = int(m.group(1))
            cur = f'sec-{cur_sec:03d}' + (f'-{m.group(2).lower()}' if m.group(2) else '')
            if cur in units:
                sys.exit(f'{cur} twice')
            units[cur] = []
            order.append(cur)
        units[cur].append(text)
    secs = [k for k in order if k.startswith('sec-')]
    raw = pdftext(pdf, '-raw')
    stream = keep(raw)
    for k in order:  # a margin word the layout glued to the start of a paragraph: drop it if the rest is found
        for i, p in enumerate(units[k]):
            if not covered(keep(p), stream):
                words = p.split(' ')
                for n in range(1, 5):
                    rest = ' '.join(words[n:])
                    if covered(keep(rest), stream) and keep(' '.join(words[:n])) in stream:
                        units[k][i] = rest
                        break
    bad_units = [k for k in order if any(not covered(keep(p), stream) for p in units[k])]
    dropped = [k for k in bad_units if k.startswith('sch-')]  # tables in two columns: the layout reading interleaves them
    order = [k for k in order if k not in dropped]
    paras = [p for k in order for p in units[k]]
    ok = sum(1 for p in paras if covered(keep(p), stream))
    print(f'{ch["title"]}: {ok}/{len(paras)} paragraphs found in the second reading; {len(secs)} sections '
          f'(last {secs[-1]}), {sum(1 for k in order if k.startswith("sch-"))} schedules'
          + (f'; left out (tables not read reliably): {", ".join(dropped)}' if dropped else ''))
    if ok != len(paras):
        for p in paras:
            if not covered(keep(p), stream):
                print('NOT FOUND:', p[:100])
        sys.exit(1)
    out = ROOT / ch['slug']
    if out.exists() and any(out.iterdir()) or git('ls-tree', '--name-only', 'HEAD', ch['slug']).strip():
        sys.exit(f'{ch["slug"]}/ already held')
    out.mkdir(parents=True, exist_ok=True)
    for k in order:
        if k == 'long-title':
            body = '\n'.join(units[k])
        elif k.startswith('sec-'):
            n = re.match(r'sec-0*(\d+)(?:-(\w+))?', k)
            body = f'# Section {n.group(1)}{(n.group(2) or "").upper()}\n' + '\n'.join(units[k])
        else:
            body = '# ' + units[k][0].title().replace('—', ' ').strip() + '\n' + '\n'.join(units[k][1:])
        (out / f'{k}.md').write_text(body + '\n', encoding='utf-8', newline='\n')
    day = EDITION_DAY[ch['edition']]
    (out / 'README.md').write_text(
        f'# {ch["title"]} (Cap. {ch["cap"]})\n\n'
        f'{ch["title"]}, Chapter {ch["cap"]} of the Laws of Guyana, as the revised edition {ch["edition"]} prints it '
        f'(without its marginal notes and without its subsidiary legislation). Named by the Constitution ({ch["named"]}).\n\n'
        + (f'Not included: {", ".join(d.replace("sch-", "Schedule ") for d in dropped)} (tables set in columns, which the '
           'text layer does not read in a checkable order).\n\n' if dropped else '')
        + 
        f'Source: Ministry of Legal Affairs, Laws of Guyana, {ch["url"]} (sha256 `{sha}`), retrieved '
        f'{dt.date.today().isoformat()}; see tools/constitution/chapter.py.\n', encoding='utf-8', newline='\n')
    if a.commit:
        floor = int(git('log', '-1', '--format=%ct', 'HEAD').strip())
        now = max(int(dt.datetime.now(dt.timezone.utc).timestamp()), floor)
        y, mo, d = map(int, day.split('-'))
        env = dict(os.environ, GIT_AUTHOR_NAME=AUTHOR[0], GIT_AUTHOR_EMAIL=AUTHOR[1],
                   GIT_AUTHOR_DATE=dt.datetime(y, mo, d, 12, tzinfo=ZoneInfo('America/Guyana')).isoformat(),
                   GIT_COMMITTER_NAME=COMMITTER[0], GIT_COMMITTER_EMAIL=COMMITTER[1], GIT_COMMITTER_DATE=f'{now} +0000')
        git('add', '--sparse', ch['slug'], 'tools/constitution/chapter.py')
        msg = (f'{ch["title"]} (Cap. {ch["cap"]}): {len(secs)} sections, revised edition {ch["edition"]}\n\n'
               f'Named by the Constitution ({ch["named"]}).\n\n'
               f'In-force: {day}\nSource: {ch["url"]}\nKind: law\n')
        git('-c', f'user.name={COMMITTER[0]}', '-c', f'user.email={COMMITTER[1]}', 'commit', '-q', '-m', msg, env=env)
        print(git('log', '-1', '--format=%H').strip())


if __name__ == '__main__':
    main()
