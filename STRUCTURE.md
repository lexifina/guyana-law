# Structure

The law of Guyana: the Constitution in `constitution/`, every Act in `acts/`, reference texts of foreign law in
`foreign/`, and a few shared files.

## Top-level folders

- `constitution/`: the Constitution of the Co-operative Republic of Guyana (Cap. 1:01), one file per article
  (`art-119d.md`), `preamble.md` and the schedules (`sch-3.md`); `constitution/act/` holds the Constitution of the
  Co-operative Republic of Guyana Act 1980 that enacts it. See its `README.md`.
- `acts/`: the Acts, in two series:
  - `acts/<name>/`: the 38 chapters of the Laws of Guyana held as revised editions, one folder per Act, named after
    its short title (`acts/labour/` is the Labour Act, Cap. 98:01; `acts/criminal-law-offences/` is Cap. 8:01), with
    the Constitution (Amendment) Acts 2015 and 2016 as enacted (`acts/constitution-amendment-2015/`);
  - `acts/<year>/<NNN>-<name>/`: 1,388 Acts of Parliament as Parliament publishes them, by year and number
    (`acts/2025/011-regional-security-system-act/` is Act 11 of 2025), each in one `full.md`.
- `foreign/`: reference texts of foreign law that applied to Guyana, by country (`foreign/united-kingdom/`: the
  British Nationality Acts 1948 and 1965 and the Guyana Independence Order 1966, as made).
- `data/`: tables the tools read (`versions.json`, `laws.csv`, `commits.csv`, `parts.json`, `repo.json`) and
  `paths.json`, which maps each chapter's old top-level folder to its folder in `acts/`.
- `tools/`: the build, append, check and reading scripts (`in_force_on.py` and `on.py` read a law on a given day).
- `vulnerabilities/` and `visualisations/`: placeholders, each with a `README.md`; nothing found or drawn yet.

Until 2026-12-17 the 38 chapter folders were at the top of the repository (`labour/`, `companies/`). The commit
`Layout: the 38 chapter Acts from the top level into acts/` moved them, file for file, with no change to any text, so
commits and tags before it hold the old paths: `git log --follow acts/labour/sec-005.md` follows a file across the
move, and `tools/on.py` and `tools/in_force_on.py` take either name (`labour` or `acts/labour`) and read either layout.

## Inside a law folder

For example `acts/labour/` holds:

- `README.md`: the Act's provisions and how often each changed.
- `sec-001.md`, `sec-005.md`, ...: one file per section, the number padded to three digits.
- `sch-1.md`, ...: the schedules, where the Act has them (`acts/companies/sch-1.md`).

In `constitution/` the files are `art-<n>.md`; an Act of Parliament in `acts/<year>/` is one `full.md`.

## Top-level files

- `README.md`: what the repository is, the commands, the rules for crediting changes.
- `REPRODUCE.md`: how the history was built, every act with its versions, the checks and the decisions made by hand.
- `corpus.json` and `jurisdiction.json`: describe the corpus for tools that read several Lexifina law repositories.
- `LICENSE`: CC0 for the history, messages, tables and tools.

## How commits are dated

Each commit is the day a change took effect, at noon in Georgetown, with the `In-force:` trailer giving the day
exactly. Read one chapter with `git log -- acts/<name> <name>` (both paths, for the commits before the move) or
`python tools/in_force_on.py <date> <name> [section]`.
