import importlib.util, os, shutil, sys, tempfile, unittest
from unittest import mock
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import enricher as E

_spec = importlib.util.spec_from_file_location('titel_reparatur', ROOT / 'scripts' / 'titel_reparatur.py')
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)

FIX = ROOT / 'tests' / 'fixtures' / 'recinfo'
NFO = ('<?xml version="1.0" encoding="UTF-8"?>\n<movie>\n  <title>%s</title>\n'
       '  <plot>Text &amp; mehr ä</plot>\n  <year>2018</year>\n</movie>\n')


class NfoTitel(unittest.TestCase):
    def test_rest_byte_gleich(self):
        raw = (NFO % 'Die Sch').encode('utf-8')
        neu = T.replace_nfo_title(raw, 'Die Schöne und das Biest')
        self.assertEqual(neu, (NFO % 'Die Schöne und das Biest').encode('utf-8'))

    def test_escaping(self):
        raw = (NFO % 'Tom').encode('utf-8')
        neu = T.replace_nfo_title(raw, 'Tom & Jerry "X" <ä>')
        self.assertIn(b'<title>Tom &amp; Jerry "X" &lt;\xc3\xa4&gt;</title>', neu)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'movie.nfo')
            with open(p, 'wb') as fh:
                fh.write(neu)
            self.assertEqual(T.read_nfo_title(p)[1], 'Tom & Jerry "X" <ä>')
            import xml.etree.ElementTree as ET
            ET.parse(p)  # wohlgeformt


class Kandidaten(unittest.TestCase):
    def _ordner(self, root, name, fixture, nfo_titel):
        f = Path(root) / name
        f.mkdir()
        shutil.copy(FIX / fixture, f / 'RECInfo.txt')
        if nfo_titel is not None:
            (f / 'movie.nfo').write_bytes((NFO % nfo_titel).encode('utf-8'))
        return str(f)

    def test_kriterium(self):
        with tempfile.TemporaryDirectory() as d:
            a = self._ordner(d, 'Die Sch (2018)', 'Die_Sch_2018.bin', 'Die Sch')
            self._ordner(d, 'Ordner B', 'Die_Sch_2018.bin', 'Anderer Titel')      # NFO-Titel passt nicht
            self._ordner(d, 'Ordner C', 'Die_Sch_2018.bin', 'Die Schöne und das Biest')  # schon repariert
            self._ordner(d, 'Tully (2002)', 'Tully_2002.bin', 'Tully')           # ASCII-Titel, nichts zu tun
            self._ordner(d, 'Ohne NFO', 'Die_Sch_2018.bin', None)
            self._ordner(d, 'Bares f (2018)', 'Bares_f_2018.bin', 'Bares f')    # Ausnahme
            c, skipped = T.candidates(E, d)
            self.assertEqual([(x['ordner'], x['alt'], x['neu']) for x in c],
                             [(a, 'Die Sch', 'Die Schöne und das Biest')])
            self.assertEqual(skipped, ['Bares f (2018)'])

    def test_wiederaufnahme(self):
        with tempfile.TemporaryDirectory() as d:
            c_ = self._ordner(d, 'Ordner C', 'Die_Sch_2018.bin', 'Die Schöne und das Biest')
            self.assertEqual(T.candidates(E, d)[0], [])
            c, _ = T.candidates(E, d, begonnen={c_})
            self.assertEqual(len(c), 1)
            self.assertTrue(c[0]['resume'])


class JfCycle(unittest.TestCase):
    """jf_cycle ohne Netz: req wird gemockt; die Sperre muss IMMER wieder gesetzt werden."""

    def _run(self, refresh_error):
        posts = []

        def fake_req(p, m="GET", body=None):
            if m == "POST":
                posts.append((p, dict(body) if isinstance(body, dict) else body))
                if "/Refresh" in p and refresh_error:
                    raise OSError("Refresh kaputt")
                return None
            return {"Id": "x", "Name": "Neuer Titel", "LockData": True}

        with mock.patch.object(T, "req", side_effect=fake_req), \
                mock.patch.object(T.time, "sleep", lambda s: None):
            res = T.jf_cycle("u", "x", T.REFRESH_TITEL, "Neuer Titel")
        return res, posts

    def test_refresh_fehler_sperrt_trotzdem(self):
        res, posts = self._run(True)
        self.assertIn("Refresh kaputt", res["fehler"])
        self.assertFalse(res["fertig"])
        item_posts = [b for p, b in posts if p == "/Items/x"]
        self.assertEqual([b["LockData"] for b in item_posts], [False, True])

    def test_ok_sperrt(self):
        res, posts = self._run(False)
        self.assertIsNone(res["fehler"])
        self.assertTrue(res["fertig"])
        item_posts = [b for p, b in posts if p == "/Items/x"]
        self.assertEqual([b["LockData"] for b in item_posts], [False, True])
        self.assertEqual(res["item"]["Name"], "Neuer Titel")


class Restore(unittest.TestCase):
    def _args(self, d):
        import argparse
        return argparse.Namespace(backup_dir=d, apply=False)

    def test_index_fehlt(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as cm:
                T.run_restore(self._args(d))
            self.assertNotEqual(cm.exception.code, 0)

    def test_index_leer(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "index.jsonl").write_text("\n")
            with self.assertRaises(SystemExit) as cm:
                T.run_restore(self._args(d))
            self.assertNotEqual(cm.exception.code, 0)


if __name__ == '__main__':
    unittest.main()
