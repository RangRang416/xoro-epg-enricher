import json, re, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import enricher as E

FIX = Path(__file__).resolve().parent / 'fixtures' / 'recinfo'
ORDNER = json.loads((FIX / '_ordner.json').read_text(encoding='utf-8'))

SOLL_VERLAENGERT = {
    'A_I_K_2001.bin': 'A.I. - Künstliche Intelligenz',
    'Bares_f_2018.bin': 'Bares für Rares',
    'Das_Ende_einer_Aff_1999.bin': 'Das Ende einer Affäre',
    'Der_Unbestechliche_M_2014.bin': 'Der Unbestechliche - Mörderisches Marseille',
    'Die_Addams_Family_in_verr_1993.bin': 'Die Addams Family in verrückter Tradition',
    'Die_Sch_2018.bin': 'Die Schöne und das Biest',
    'Identit_2002.bin': 'Identität',
    'Maigret_und_das_tote_M_2022.bin': 'Maigret und das tote Mädchen',
    'Mr_Brooks_Der_M_2007.bin': 'Mr. Brooks - Der Mörder in dir',
    'No_Way_Out_Es_gibt_kein_Zur_1987.bin': 'No Way Out - Es gibt kein Zurück',
    'Picknick_mit_B_2015.bin': 'Picknick mit Bären',
    'Stiefbr_2008.bin': 'Stiefbrüder',
    'Suspect_Zero_Im_Auge_des_M_2004.bin': 'Suspect Zero - Im Auge des Mörders',
    'The_Courier_T_2019.bin': 'The Courier - Tödlicher Auftrag',
    'The_Last_King_Schlacht_der_K_2016.bin': 'The Last King - Schlacht der Könige',
    'White_Squall_Rei_1996.bin': 'White Squall - Reißende Strömung',
    'Zum_Verwechseln_2017.bin': 'Zum Verwechseln ähnlich',
}
KONTROLLEN = [n for n in ORDNER if n not in SOLL_VERLAENGERT]


def _ohne_jahr(name):
    return re.sub(r' \(\d{4}\)$', '', name)


def _alt(path):
    """parse_recinfo ohne den Fix (Verhalten vor #59)."""
    orig = E._extend_latin1_title
    E._extend_latin1_title = lambda data, channel, title: title
    try:
        return E.parse_recinfo(path)
    finally:
        E._extend_latin1_title = orig


class RecinfoTitel(unittest.TestCase):
    def test_anzahl(self):
        self.assertEqual(len(SOLL_VERLAENGERT), 17)
        self.assertEqual(len(KONTROLLEN), 6)

    def test_verlaengerte_titel_und_kanal(self):
        for name, soll in SOLL_VERLAENGERT.items():
            with self.subTest(name):
                neu = E.parse_recinfo(FIX / name)
                self.assertEqual(neu['title'], soll)
                self.assertEqual(neu['channel'], _alt(FIX / name)['channel'])

    def test_kontrollen_unveraendert(self):
        for name in KONTROLLEN:
            with self.subTest(name):
                neu = E.parse_recinfo(FIX / name)
                self.assertEqual(neu['title'], _ohne_jahr(ORDNER[name]))
                self.assertEqual(neu, _alt(FIX / name))

    def test_rohbytes_umlaut(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'RECInfo.txt'
            p.write_bytes(b'\x00\x00ZDF HD\x00\x05Die Sch\xf6ne und das Biest\x00\x00')
            r = E.parse_recinfo(p)
            self.assertEqual(r['channel'], 'ZDF HD')
            self.assertEqual(r['title'], 'Die Schöne und das Biest')


class ExtendNegativ(unittest.TestCase):
    def _titel(self, feld):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'RECInfo.txt'
            p.write_bytes(b'\x00\x00ZDF HD\x00' + feld + b'\x00\x00')
            return E.parse_recinfo(p)['title']

    def test_positiv(self):
        self.assertEqual(self._titel(b'\x05Die Sch\xf6ne und das Biest'), 'Die Schöne und das Biest')

    def test_kennbyte_nicht_05(self):
        self.assertEqual(self._titel(b'\x10Die Sch\xf6ne'), 'Die Sch')

    def test_iso6937_artig(self):
        self.assertEqual(self._titel(b'\x1fDie Sch\xc8one'), 'Die Sch')

    def test_laengengrenze_hochbyte_dann_muell(self):
        self.assertEqual(self._titel(b'\x05Die Sch\xf6' + b'a' * 200), 'Die Sch')

    def test_utf8_folge(self):
        self.assertEqual(self._titel(b'\x05Die Sch\xc3\xb6ne'), 'Die Sch')


if __name__ == '__main__':
    unittest.main()
