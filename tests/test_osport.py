"""osport's alignment on synthetic disassemblies: no firmware needed."""
import json, pathlib, sys, tempfile, unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / 'skills/digitone-2-modding-skill/scripts'))
import osport


def listing(body, base=0x40000400, data_shift=0):
    """[(address, bytes, text)] with 2-byte instructions; '@k' in a text becomes RAM word k, shifted by data_shift."""
    out, a = [], base
    for i, t in enumerate(body):
        if '@' in t:
            op, k = t.split('@')
            t = op + f'0x{0x80001000 + data_shift + 4 * int(k):08x}'
        out.append((a, f'{i:04x}', t))
        a += 2
    return out


BODY = [f'op{i % 13} %d{i % 5},@{i % 7}' if i % 3 == 0 else f'op{i % 11} %a{i % 4}' for i in range(400)]


class Align(unittest.TestCase):
    def setUp(self):
        old = listing(BODY)
        new = listing(BODY[:200] + ['nop', 'nop'] + BODY[200:], data_shift=0x10)   # 4 bytes of code inserted, data moved
        self.code, self.data, self.stats = osport.align(old, new)

    def test_code_before_and_after_the_insert(self):
        self.assertEqual(self.code[0x40000400 + 2 * 10], 0x40000400 + 2 * 10)
        self.assertEqual(self.code[0x40000400 + 2 * 300], 0x40000400 + 2 * 302)

    def test_data_is_voted(self):
        self.assertEqual(self.data[0x80001000], 0x80001010)

    def test_map_translates_and_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 'map.json'
            p.write_text(json.dumps({'old': d + '/none', 'new': d + '/none',
                                     'code': {f'{k:x}': f'{v:x}' for k, v in self.code.items()},
                                     'data': {f'{k:x}': f'{v:x}' for k, v in self.data.items()}, 'stats': self.stats}))
            m = osport.Map(p)
            self.assertEqual(m.va(0x40000400 + 2 * 300 + 1), 0x40000400 + 2 * 302 + 1)      # inside an instruction
            self.assertEqual(m.va(0x80001006), 0x80001016)                                   # between two voted neighbours
            with self.assertRaises(KeyError):
                m.va(0x80009000)


if __name__ == '__main__':
    unittest.main()
