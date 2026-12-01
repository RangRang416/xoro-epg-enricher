"""Aufnahmen bekommen Trailer wie Downloads; Fehler beim Abruf brechen nichts ab."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import enricher as E

VIDS = [{'site': 'YouTube', 'type': 'Trailer', 'key': 'abcDEF12345', 'iso_639_1': 'de', 'official': True}]


class FakeTMDb:
    def __init__(self, fail=False): self.fail = fail
    def movie_videos(self, tmdb_id):
        if self.fail: raise RuntimeError('Netz weg')
        return VIDS


class FakeTVDb:
    def series_details(self, tvdb_id):
        return {'trailers': [{'url': 'https://www.youtube.com/watch?v=xyzXYZ78901', 'language': 'deu'}]}


def test_movie_trailer_ok():
    assert 'abcDEF12345' in E.movie_trailer(FakeTMDb(), 42)

def test_movie_trailer_fehler_gibt_leer():
    assert E.movie_trailer(FakeTMDb(fail=True), 42) == ''

def test_movie_trailer_ohne_id_oder_client():
    assert E.movie_trailer(FakeTMDb(), None) == ''
    assert E.movie_trailer(None, 42) == ''

def test_series_trailer_ok():
    assert 'xyzXYZ78901' in E.series_trailer(FakeTVDb(), {'tvdb_id': '123', 'id': 'series-123'})

def test_series_trailer_fehler_gibt_leer():
    assert E.series_trailer(None, {'tvdb_id': '123'}) == ''
    assert E.series_trailer(FakeTVDb(), {}) == ''

def test_nfo_enthaelt_trailer():
    nfo = E.build_movie_nfo({'id': 42, 'title': 'Alamo'}, trailer=E.movie_trailer(FakeTMDb(), 42))
    assert '<trailer>' in nfo and 'abcDEF12345' in nfo
