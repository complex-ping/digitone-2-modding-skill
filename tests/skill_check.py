#!/usr/bin/env python3
"""What keeps this repo honest without any firmware: skill frontmatter and size, routing, named tools exist, cross-references
resolve, knowledge is findable (tests/retrieval.json), no Elektron data or personal data, every script compiles."""
import json, pathlib, py_compile, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = ROOT / 'skills/digitone-2-modding-skill'
bad = []
text = (SKILL / 'SKILL.md').read_text()
m = re.match(r'---\nname: (\S+)\ndescription: (.*?)\n---\n', text, re.S)
if not m or m.group(1) != SKILL.name:
    bad.append('SKILL.md: frontmatter name must match its folder')
elif len(m.group(2)) > 1024:
    bad.append('SKILL.md: description over 1024 characters')
if len(text.encode()) > 12000:
    bad.append('SKILL.md: over 12 KB, move detail to a reference')
for f in sorted((SKILL / 'references').glob('*.md')):
    if f'references/{f.name}' not in text:
        bad.append(f'{f.name}: not routed from SKILL.md')
docs = text + ''.join(f.read_text() for f in (SKILL / 'references').glob('*.md'))
for tool in sorted(set(re.findall(r'`scripts/([\w-]+\.(?:py|sh|c))\b', docs))):
    if not (SKILL / 'scripts' / tool).exists():
        bad.append(f'scripts/{tool}: named in the docs, not shipped')
norm = lambda s: ' '.join(s.split()).lower()
pages = {f.name: f.read_text() for f in (SKILL / 'references').glob('*.md')}
pages['SKILL.md'] = text
anchors = {n: [norm(h) for h in re.findall(r'^#{1,4} (.*)$', t, re.M)] + [norm(b) for b in re.findall(r'\*\*([^*]+)', t)]
           for n, t in pages.items()}
for n, t in pages.items():                                  # `file.md "Heading"`: a heading or bold label of that file
    for f, h in re.findall(r'(\w+\.md)`?"? "([^"]+)"', t):
        if f in anchors and not any(a.startswith(norm(h)) for a in anchors[f]):
            bad.append(f'{n}: {f} "{norm(h)}" names no heading or bold label there')
sections = []                                              # retrieval evals: a query's file in the top 3 sections
for n, t in pages.items():
    for s in re.split(r'^(?=## )', t, flags=re.M):
        sections.append((n, s.lower()))
cases = json.loads((ROOT / 'tests/retrieval.json').read_text())
for c in cases:
    terms = c['q'].lower().split()
    top = sorted(sections, key=lambda s: (-sum(w in s[1] for w in terms), len(s[1])))[:3]
    if c['file'] not in [f for f, _ in top]:
        bad.append(f"retrieval {c['q']!r} wants {c['file']}, top 3: {[f for f, _ in top]}")
tracked = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True).stdout.split()
for t in tracked:
    if re.search(r'\.(syx|bin|snap|snap\.gz|dis|sqlite|hex)$', t):
        bad.append(f'{t}: firmware-derived file tracked')
    p = ROOT / t
    if p.is_file() and p.stat().st_size > 400_000:
        bad.append(f'{t}: {p.stat().st_size:,} B, check this is not firmware data')
    if p.suffix in ('.md', '.py', '.sh', '.c', '.S', '.json', '.yml', '.patch') and p.name != 'skill_check.py':
        body = p.read_text(errors='replace')
        if re.search(r'/Users/[a-z]|/home/[a-z]', body):
            bad.append(f'{t}: personal path')
        if re.search(r'[\w.+-]+@(?!users\.noreply\.github\.com|anthropic\.com)[\w-]+\.[a-z]{2,}', body):
            bad.append(f'{t}: an e-mail address')
        if re.search(r'(?<![0-9a-fA-F])[0-9a-fA-F]{65,}', body):
            bad.append(f'{t}: a hex blob over 64 digits (firmware bytes or a key?)')
with tempfile.TemporaryDirectory() as d:
    for f in sorted(SKILL.rglob('*.py')) + sorted((ROOT / 'tests').glob('*.py')):
        try:
            py_compile.compile(str(f), cfile=f'{d}/x.pyc', doraise=True)
        except py_compile.PyCompileError as e:
            bad.append(f'{f.name}: {e}')
for b in bad:
    print('FAIL', b)
print(f'{len(tracked)} files checked, {len(cases)} retrieval evals, {len(bad)} problems')
sys.exit(1 if bad else 0)
