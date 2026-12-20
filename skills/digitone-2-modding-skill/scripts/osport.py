#!/usr/bin/env python3
"""Translate ColdFire (section 3) addresses between two OS releases, e.g. 1.11 -> 1.12, from YOUR two stock images.

Sections 2 / 4 / 7 / 8 were byte-identical from 1.11 to 1.12; section 3 (MAIN OS) is a relink (+4 KB), so every ColdFire
address moved. This aligns the two disassemblies with every address-like operand masked and records:
  * code: each aligned instruction's old address -> its new address;
  * data: the absolute operands of aligned instruction pairs, voted (an old RAM / table address -> the new one).
`Map.va(addr)` translates an address inside an aligned instruction, a voted data address, an address between two voted
neighbours with the same shift, or a string found again near that shift. Anything else is refused (KeyError): check
it by hand (cfatlas.py, cfx.sh) instead of guessing.

    python3 osport.py build OLD_section_3.bin NEW_section_3.bin    # disassembles both (cfdis.sh), aligns them, caches the map
    python3 osport.py 0x40027ac0 0x402a0dec                          # the new addresses
    python3 osport.py --file references/coldfire.md                  # every address in a text, translated or refused

Get the sections with `dnfw extract IMAGE.syx` (or dn2setup.py in a workspace per OS). The map is made from your images:
keep it in your workspace, never share it. Data tables need the data map, not the code map, and GCC encoded some constants
shorter in the 1.12 relink: patch by symbol / translated address, not by copying bytes between releases.
"""
from __future__ import annotations

import bisect
import collections
import difflib
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dn2paths as P  # noqa: E402

BASE = 0x40000400
OUT = P.WS / 'osport'
CACHE = OUT / 'map.json'
K = 10                                          # anchor length, instructions
ADDR = re.compile(r'0x4[0-7][0-9a-f]{6}\b|0x4e[0-7][0-9a-f]{5}\b|0x8000[0-9a-f]{4}\b')   # DDR, its uncached alias, SRAM
DEC = re.compile(r'(?<![\w$])(10[7-9]\d{7}|11\d{8}|12[0-1]\d{7}|131[3-6]\d{6}|-21474\d{5})\b')   # objdump prints some in decimal
LINE = re.compile(r'^([0-9a-f]{8}):\t((?:[0-9a-f]{4} ?)+)\s*\t?(.*)$')
DATA_TABLES = {3192192: (0x401DC000, 0x402EF000), 3196288: (0x401DD000, 0x402F0000)}   # section 3 size (1.11, 1.12) -> tables


def tables(size):
    """(start, end) of the data tables / vtables / strings between the code and the fast code: their junk disassembly
    aligns at wrong offsets, so they go through the data map only."""
    return DATA_TABLES.get(size, (0x401DC000, 0x402EF000))


def parse(path):
    out = []
    for line in path.read_text(errors='replace').splitlines():
        m = LINE.match(line)
        if m:
            out.append((int(m.group(1), 16), m.group(2).replace(' ', ''), m.group(3).strip()))
    return out


def addrs(text):
    found = [(m.start(), int(m.group(0), 16)) for m in ADDR.finditer(text)]
    found += [(m.start(), int(m.group(1)) & 0xffffffff) for m in DEC.finditer(text)
              if 0x40000000 <= int(m.group(1)) & 0xffffffff < 0x48000000
              or 0x4e000000 <= int(m.group(1)) & 0xffffffff < 0x4e800000
              or 0x80000000 <= int(m.group(1)) & 0xffffffff < 0x80010000]
    return [a for _, a in sorted(found)]


def mask(text):
    return DEC.sub('D', ADDR.sub('A', text))


def disassemble(sec3, out):
    if not out.exists() or out.stat().st_mtime < sec3.stat().st_mtime:
        end = BASE + sec3.stat().st_size
        with open(out, 'w') as f:
            subprocess.run([str(HERE / 'cfdis.sh'), hex(BASE), hex(end), str(sec3)], stdout=f, check=True)
    return out


def align(a, b):
    """Two parsed disassemblies [(address, hex bytes, text)] -> ({old: new} code, {old: new} data, stats)."""
    ka, kb = [mask(t) for _, _, t in a], [mask(t) for _, _, t in b]
    grams = lambda k: collections.Counter(hash(tuple(k[i:i + K])) for i in range(len(k) - K))
    ca, cb = grams(ka), grams(kb)
    where_b = {}
    for i in range(len(kb) - K):
        h = hash(tuple(kb[i:i + K]))
        if cb[h] == 1 and ca[h] == 1:
            where_b[h] = i
    anchors = [(i, where_b[h]) for i in range(len(ka) - K) for h in [hash(tuple(ka[i:i + K]))] if h in where_b]
    tails, prev, idx = [], [None] * len(anchors), []        # the longest chain increasing in both (patience LIS)
    for n, (_, j) in enumerate(anchors):
        p = bisect.bisect_left(tails, j)
        if p == len(tails):
            tails.append(j); idx.append(n)
        else:
            tails[p] = j; idx[p] = n
        prev[n] = idx[p - 1] if p else None
    chain, n = [], idx[-1] if idx else None
    while n is not None:
        chain.append(anchors[n]); n = prev[n]
    chain.reverse()
    pairs = {}
    for (i0, j0), (i1, j1) in zip(chain, chain[1:] + [(len(ka), len(kb))]):
        if i1 - i0 == j1 - j0 and ka[i0:i1] == kb[j0:j1]:
            pairs.update({i0 + t: j0 + t for t in range(i1 - i0)})
            continue
        sm = difflib.SequenceMatcher(None, ka[i0:i1], kb[j0:j1], autojunk=False)
        for blk in sm.get_matching_blocks():
            pairs.update({i0 + blk.a + t: j0 + blk.b + t for t in range(blk.size)})
    code = {a[i][0]: b[j][0] for i, j in pairs.items() if len(a[i][1]) == len(b[j][1])}
    votes = collections.defaultdict(collections.Counter)
    for i, j in pairs.items():
        xa, xb = addrs(a[i][2]), addrs(b[j][2])
        if len(xa) == len(xb):
            for u, v in zip(xa, xb):
                votes[u][v] += 1
    data = {}
    for u, c in votes.items():
        (v, n), = c.most_common(1)
        if n == sum(c.values()) or n >= 3 * (sum(c.values()) - n):
            data[u] = v
    return code, data, {'old': len(a), 'new': len(b), 'anchors': len(chain), 'pairs': len(pairs)}


def build(old, new):
    OUT.mkdir(parents=True, exist_ok=True)
    code, data, stats = align(parse(disassemble(old, OUT / 'old.dis')), parse(disassemble(new, OUT / 'new.dis')))
    CACHE.write_text(json.dumps({'old': str(old), 'new': str(new),
                                 'code': {f'{k:x}': f'{v:x}' for k, v in code.items()},
                                 'data': {f'{k:x}': f'{v:x}' for k, v in data.items()}, 'stats': stats}))


class Map:
    def __init__(self, path=CACHE):
        if not path.exists():
            sys.exit(f'no map yet: python3 osport.py build OLD_section_3.bin NEW_section_3.bin')
        j = json.loads(path.read_text())
        self.old, self.new = pathlib.Path(j['old']), pathlib.Path(j['new'])
        self.code = {int(k, 16): int(v, 16) for k, v in j['code'].items()}
        self.data = {int(k, 16): int(v, 16) for k, v in j['data'].items()}
        self.stats = j['stats']
        self.ckeys, self.dkeys = sorted(self.code), sorted(self.data)
        self.tables = tables(self.old.stat().st_size) if self.old.exists() else tables(0)

    def va(self, x: int, kind: str = 'any') -> int:
        """The new address of old address x, or KeyError. Inside an instruction: its offset carried over."""
        if kind == 'any' and self.tables[0] <= x < self.tables[1]:
            kind = 'data'
        if kind in ('any', 'code'):
            p = bisect.bisect_right(self.ckeys, x) - 1
            if p >= 0 and x - self.ckeys[p] < 10:
                k = self.ckeys[p]
                if x == k or (p + 1 < len(self.ckeys) and x < self.ckeys[p + 1]):
                    return self.code[k] + (x - k)
        if kind in ('any', 'data'):
            if x in self.data:
                return self.data[x]
            p = bisect.bisect_right(self.dkeys, x)
            lo = self.dkeys[p - 1] if p else None
            hi = self.dkeys[p] if p < len(self.dkeys) else None
            if lo is not None and hi is not None and self.data[lo] - lo == self.data[hi] - hi:
                return x + self.data[lo] - lo
            s = self.string(x, lo)
            if s is not None:
                return s
        raise KeyError(f'{x:#010x}: no safe translation')

    def string(self, x, lo):
        """x inside a NUL-terminated old string: the same string in the new image nearest the shift of the voted data below it."""
        if not hasattr(self, 'a'):
            if not (self.old.exists() and self.new.exists()):
                return None
            self.a, self.b = self.old.read_bytes(), self.new.read_bytes()
        i = x - BASE
        if not (0 <= i < len(self.a)) or not (0x20 <= self.a[i] < 0x7f or self.a[i] == 0):
            return None
        s = i
        while s > 0 and self.a[s - 1] != 0:
            s -= 1
        e = self.a.index(0, i)
        body = self.a[s - 1:e + 1]
        if e - s < 2 or not all(0x20 <= c < 0x7f or c in (9, 10) for c in self.a[s:e]):
            return None
        shift = self.data[lo] - lo if lo is not None else 0
        hits, k = [], self.b.find(body)
        while k >= 0:
            hits.append(k + 1 - s)
            k = self.b.find(body, k + 1)
        if not hits:
            return None
        best = min(hits, key=lambda d: abs(d - shift))
        if sum(abs(d - shift) == abs(best - shift) for d in hits) > 1 or abs(best - shift) > 0x4000:
            return None
        return x + best


def main(argv):
    if argv[:1] == ['build'] and len(argv) == 3:
        build(pathlib.Path(argv[1]).expanduser(), pathlib.Path(argv[2]).expanduser())
        m = Map()
        print(m.stats, len(m.code), 'code addresses', len(m.data), 'data addresses ->', CACHE)
        return 0
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__)
        return 0
    m = Map()
    xs = argv
    if argv[0] == '--file':
        text = pathlib.Path(argv[1]).read_text()
        xs = sorted(set(re.findall(r'0x4[0-7][0-9a-fA-F]{6}\b|0x8000[0-9a-fA-F]{4}\b', text)), key=lambda s: int(s, 16))
    for s in xs:
        x = int(s, 16)
        try:
            print(f'{x:#010x} -> {m.va(x):#010x}')
        except KeyError as e:
            print(f'{x:#010x} -> ?  ({e.args[0].split(": ", 1)[1]})')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
