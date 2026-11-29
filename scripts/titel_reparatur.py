#!/usr/bin/env python3
"""#59: Abgeschnittene Filmtitel (Umlaut-Fehler im RECInfo-Notweg) in movie.nfo und Jellyfin reparieren.

Laeuft auf der NAS. Standard = Probelauf (nur Liste alt -> neu, aendert nichts).
  K=<jellyfin-key> python3 titel_reparatur.py                      # Probelauf
  K=... python3 titel_reparatur.py --apply --limit 5 --backup-dir /volume1/dvb-library/titel-backup-<datum>
  K=... T=<tmdb-key> python3 titel_reparatur.py --neu-tmdb <id> --ordner "Die Sch (2018)" [--apply --backup-dir ...]
  K=... python3 titel_reparatur.py --restore --backup-dir <dir> [--apply]   # Sicherung zurueckspielen
Nichts wird umbenannt oder geloescht. Nur Python-Standardbibliothek (3.8)."""
import argparse
import datetime
import glob
import importlib.util
import json
import os
import re
import shutil
import sys
import time
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape, unescape

BASE = "http://192.168.2.9:8096"
FILME = "/volume1/1/Filme"
MAPS = {"/volume1/1/Filme": "/bestehende-filme"}
# Felder, die sich beim Refresh/Sperren legitim aendern (wie trailer_rollout.py) + Name/Sortierung.
SKIP = {"RemoteTrailers", "LockData", "Etag", "DateLastSaved", "DateLastRefreshed", "UserData",
        "Name", "SortName", "ForcedSortName"}
TITLE_RE = re.compile(rb"<title>([^<]*)</title>")
ENT = {"&quot;": '"', "&apos;": "'"}
REFRESH_TITEL = ("/Items/{iid}/Refresh?Recursive=false&MetadataRefreshMode=FullRefresh&ImageRefreshMode=None"
                 "&ReplaceAllMetadata=false&ReplaceAllImages=false")
REFRESH_ALLES = ("/Items/{iid}/Refresh?Recursive=false&MetadataRefreshMode=FullRefresh&ImageRefreshMode=FullRefresh"
                 "&ReplaceAllMetadata=true&ReplaceAllImages=true")

k = os.environ.get("K", "")
LOG = None


def load_enricher(path):
    spec = importlib.util.spec_from_file_location("enricher", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def req(p, m="GET", body=None):
    h = {"X-Emby-Token": k}
    if body is not None:
        h["Content-Type"] = "application/json"
    r = urllib.request.urlopen(urllib.request.Request(
        BASE + p, method=m, headers=h,
        data=json.dumps(body).encode() if body is not None else None), timeout=90)
    b = r.read()
    return json.loads(b) if b else None


def log(d):
    d["zeit"] = datetime.datetime.now().strftime("%H:%M:%S")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(d, ensure_ascii=False) + "\n")


def jf(p):
    for a, b in MAPS.items():
        if p.startswith(a):
            return b + p[len(a):]
    return p


def snap(x):
    return {kk: vv for kk, vv in x.items() if kk not in SKIP}


def _read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _read_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.readlines()


def read_nfo_title(nfo_path):
    """Gibt (bytes, titel) zurueck; titel None, wenn nicht genau ein einfaches <title> vorhanden."""
    raw = _read_bytes(nfo_path)
    m = TITLE_RE.findall(raw)
    if len(m) != 1:
        return raw, None
    return raw, unescape(m[0].decode("utf-8"), ENT)


def replace_nfo_title(raw, new_title):
    """Nur den Text des einen <title> ersetzen (XML-Escaping, UTF-8); Rest bleibt byte-gleich."""
    new_b = escape(new_title).encode("utf-8")
    return TITLE_RE.sub(lambda m: b"<title>" + new_b + b"</title>", raw, count=1)


def load_items(user):
    return req(f"/Users/{user}/Items?Recursive=true&IncludeItemTypes=Movie&Fields=Path")["Items"]


def find_item(items, folder):
    """Jellyfin-Film zu einem NAS-Ordner (ueber Path)."""
    d = jf(folder)
    hit = [i for i in items if os.path.dirname(i.get("Path") or "") == d]
    return hit[0]["Id"] if len(hit) == 1 else None


def admin_user():
    return [x for x in req("/Users") if x.get("Policy", {}).get("IsAdministrator")][0]["Id"]


def wait_name(user, iid, name, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(5)
        if req(f"/Users/{user}/Items/{iid}").get("Name") == name:
            return True
    return False


def jf_cycle(user, iid, refresh, name, extra_wait=0):
    """Entsperren -> Refresh -> warten; finally sperrt IMMER wieder. Gibt dict mit fertig/fehler/item zurueck."""
    res = {"fertig": False, "fehler": None, "item": None}
    try:
        a = req(f"/Users/{user}/Items/{iid}")
        a["LockData"] = False
        req(f"/Items/{iid}", "POST", a)
        req(refresh.format(iid=iid), "POST")
        res["fertig"] = wait_name(user, iid, name)
        if extra_wait:
            time.sleep(extra_wait)
    except Exception as e:  # noqa: BLE001 - Ergebnis wird geloggt, Sperre muss trotzdem gesetzt werden
        res["fehler"] = repr(e)
    finally:
        try:
            b = req(f"/Users/{user}/Items/{iid}")
            b["LockData"] = True
            req(f"/Items/{iid}", "POST", b)
        except Exception as e:  # noqa: BLE001
            res["fehler"] = (res["fehler"] or "") + " Sperren: " + repr(e)
    try:
        res["item"] = req(f"/Users/{user}/Items/{iid}")
    except Exception as e:  # noqa: BLE001
        res["fehler"] = (res["fehler"] or "") + " Lesen: " + repr(e)
    return res


def backup(backup_dir, files):
    """Sicherung der Originaldateien + index.jsonl. files: Liste Pfade. Gibt Zielordner zurueck."""
    os.makedirs(backup_dir, exist_ok=True)
    idx = os.path.join(backup_dir, "index.jsonl")
    n = len(_read_lines(idx)) if os.path.exists(idx) else 0
    sub = os.path.join(backup_dir, "%04d" % (n + 1))
    os.makedirs(sub)
    for f in files:
        if os.path.exists(f):
            shutil.copy2(f, os.path.join(sub, os.path.basename(f)))
            with open(idx, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"original": f, "sicherung": os.path.join(sub, os.path.basename(f)),
                                     "zeit": datetime.datetime.now().isoformat()}, ensure_ascii=False) + "\n")
    return sub


def write_bytes_keep_mode(path, data):
    """Atomar schreiben (tmp + replace); Dateimodus des Vorgaengers bleibt erhalten, falls vorhanden."""
    tmp = path + ".tmp59"
    with open(tmp, "wb") as f:
        f.write(data)
    if os.path.exists(path):
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


def log_state():
    """Aus allen Logdateien: (fertig, begonnen) = Ordner mit Ergebnis-Zeile bzw. begonnen ohne spaeteres Ergebnis."""
    fertig, begonnen = set(), set()
    for lf in sorted(glob.glob(os.path.join(os.path.dirname(LOG), "titel_reparatur_*.jsonl"))):
        for l in _read_lines(lf):
            try:
                d = json.loads(l)
            except ValueError:
                continue
            o = d.get("ordner")
            if not o:
                continue
            if "begonnen" in d:
                begonnen.add(o)
                fertig.discard(o)
            elif "id" in d and d.get("ok") is True:
                begonnen.discard(o)
                fertig.add(o)
            # ok=False: bleibt 'begonnen' (NFO ist schon geaendert) -> naechster Lauf = Wiederaufnahme.
            # Keine Endlosschleife: ein Fehler beendet den Lauf (break), zusaetzlich begrenzt --limit.
    return fertig, begonnen


def candidates(E, filme, begonnen=()):
    """Kandidaten: NFO-<title> ist der abgeschnittene Anfang des neuen Titels.
    Zusaetzlich 'resume'-Eintraege: Ordner mit begonnener, nicht abgeschlossener Reparatur, deren NFO-Titel
    schon dem neuen Titel entspricht (Jellyfin-Schritt wiederholen)."""
    cands, skipped = [], []
    for name in sorted(os.listdir(filme)):
        folder = os.path.join(filme, name)
        rec, nfo = os.path.join(folder, "RECInfo.txt"), os.path.join(folder, "movie.nfo")
        if not (os.path.isfile(rec) and os.path.isfile(nfo)):
            continue
        if name.startswith("Bares f"):
            skipped.append(name)
            continue
        new = (E.parse_recinfo(Path(rec)) or {}).get("title", "")
        try:
            raw, old = read_nfo_title(nfo)
        except (OSError, UnicodeDecodeError):
            continue
        if not (old and new) or new.isascii():
            continue
        if old.isascii() and len(new) > len(old) and new.startswith(old):
            cands.append({"ordner": folder, "nfo": nfo, "alt": old, "neu": new, "resume": False})
        elif old == new and folder in begonnen:
            cands.append({"ordner": folder, "nfo": nfo, "alt": None, "neu": new, "resume": True})
    return cands, skipped


def run_titel(args, E):
    fertig_set, begonnen = log_state() if os.path.isdir(args.log_dir) else (set(), set())
    cands, skipped = candidates(E, args.filme, begonnen)
    print("Kandidaten: %d (uebersprungen: %s)" % (len(cands), ", ".join(skipped) or "-"))
    for c in cands:
        print("  %s -> %s   [%s]%s" % (c["alt"], c["neu"], os.path.basename(c["ordner"]),
                                      " (Wiederaufnahme)" if c["resume"] else ""))
    if not args.apply:
        print("Probelauf - nichts geaendert.")
        return
    if not args.backup_dir:
        sys.exit("--backup-dir ist bei --apply Pflicht")
    if not k:
        sys.exit("Umgebungsvariable K (Jellyfin-Key) fehlt")
    user = admin_user()
    items = load_items(user)
    todo = [c for c in cands if c["resume"] or c["ordner"] not in fertig_set]
    log({"start": len(todo), "uebersprungen_ausnahme": skipped})
    for n_i, c in enumerate(todo):
        if n_i >= args.limit:
            log({"pause": "Stichprobe nach %d" % args.limit})
            break
        if datetime.datetime.now().hour >= 19:
            log({"abbruch": "19 Uhr"})
            break
        iid = find_item(items, c["ordner"])
        if not iid:
            log({"ordner": c["ordner"], "fehler": "Jellyfin-Eintrag nicht eindeutig gefunden"})
            continue
        a = req(f"/Users/{user}/Items/{iid}")
        # Nur wenn Name stimmt UND gesperrt: sonst jf_cycle (sperrt auch nach SSH-Abbruch/NAS-Neustart wieder).
        if c["resume"] and a.get("Name") == c["neu"] and a.get("LockData") is True:
            log({"id": iid, "ordner": c["ordner"], "neu": c["neu"], "name_jetzt": a.get("Name"),
                 "ok": True, "gesperrt": a.get("LockData"), "hinweis": "Wiederaufnahme: Jellyfin schon korrekt"})
            continue
        s_vor = snap(a)
        if not c["resume"]:
            backup(args.backup_dir, [c["nfo"]])
        log({"begonnen": True, "ordner": c["ordner"], "id": iid, "neu": c["neu"], "resume": c["resume"]})
        if not c["resume"]:
            write_bytes_keep_mode(c["nfo"], replace_nfo_title(_read_bytes(c["nfo"]), c["neu"]))
        r = jf_cycle(user, iid, REFRESH_TITEL, c["neu"])
        cc = r["item"] or {}
        diff = sorted(kk for kk in set(s_vor) | set(snap(cc)) if s_vor.get(kk) != snap(cc).get(kk))
        ok = bool(r["fertig"] and not r["fehler"] and cc.get("Name") == c["neu"] and not diff
                  and cc.get("LockData") is True)
        log({"id": iid, "ordner": c["ordner"], "alt": c["alt"], "neu": c["neu"], "name_jetzt": cc.get("Name"),
             "ok": ok, "gesperrt": cc.get("LockData"),
             **({} if ok else {"geaenderte_felder": diff, "fehler": r["fehler"]})})
        print(("OK   " if ok else "FEHLER ") + c["ordner"])
        if not ok:
            log({"abbruch": "Name falsch, andere Felder geaendert, Fehler oder Sperre fehlt", "id": iid})
            break
    log({"fertig": True})


def run_neu_tmdb(args, E):
    folder = os.path.join(args.filme, args.ordner)
    nfo = os.path.join(folder, "movie.nfo")
    poster = os.path.join(folder, "poster.jpg")
    if not os.path.isdir(folder):
        sys.exit("Ordner nicht gefunden: " + folder)
    rec = E.parse_recinfo(Path(os.path.join(folder, "RECInfo.txt"))) or {}
    channel, title = rec.get("channel", ""), rec.get("title", "")
    tkey = os.environ.get("T", "")
    if not tkey:
        sys.exit("Umgebungsvariable T (TMDb-Key) fehlt")
    tmdb = E.TMDb(tkey, "de-DE")
    d = tmdb.movie_details(args.neu_tmdb)
    print("Ordner: %s | Titel (neu): %s | Kanal: %s" % (args.ordner, title, channel))
    print("TMDb: %s | Jahr %s | Original: %s | Laufzeit: %s min" % (
        d.get("title"), (d.get("release_date") or "")[:4], d.get("original_title"), d.get("runtime")))
    print("Beschreibung: %s" % (d.get("overview") or "")[:200])
    if not args.apply:
        print("Nur Anzeige - nichts geaendert.")
        return
    if not args.backup_dir:
        sys.exit("--backup-dir ist bei --apply Pflicht")
    if not k:
        sys.exit("Umgebungsvariable K (Jellyfin-Key) fehlt")
    if not title:
        sys.exit("Kein Titel aus RECInfo - Abbruch")
    if datetime.datetime.now().hour >= 19:
        log({"abbruch": "19 Uhr"})
        sys.exit("Ab 19 Uhr keine Aenderungen")
    user = admin_user()
    iid = find_item(load_items(user), folder)
    if not iid:
        sys.exit("Jellyfin-Eintrag nicht eindeutig gefunden")
    # Alles vorab in den Speicher holen: bei Netzfehler bleibt die Platte unberuehrt.
    try:  # alter Trailer gehoert zum falsch zugeordneten Film -> neuen Trailer aus TMDb
        trailer = E.tmdb_trailer_tag(tmdb.movie_videos(args.neu_tmdb))
    except Exception:  # noqa: BLE001
        trailer = ""
    xml = E.build_movie_nfo(d, channel, epg_title=title, trailer=trailer).encode("utf-8")
    url = tmdb.poster_url(d)
    poster_bytes = E.http_get_bytes(url) if url else None
    backup(args.backup_dir, [nfo, poster])
    log({"begonnen": True, "ordner": folder, "id": iid, "neu_tmdb": args.neu_tmdb})
    try:
        write_bytes_keep_mode(nfo, xml)
        if poster_bytes:
            write_bytes_keep_mode(poster, poster_bytes)
    except Exception as e:  # noqa: BLE001
        log({"id": iid, "ordner": folder, "neu_tmdb": args.neu_tmdb, "ok": False, "fehler": "Schreiben: " + repr(e)})
        raise
    r = jf_cycle(user, iid, REFRESH_ALLES, title, extra_wait=15)  # Bilder nachladen lassen
    c = r["item"] or {}
    ok = bool(r["fertig"] and not r["fehler"] and c.get("Name") == title and c.get("LockData") is True
              and (c.get("ProviderIds") or {}).get("Tmdb") == str(args.neu_tmdb))
    log({"id": iid, "ordner": folder, "neu_tmdb": args.neu_tmdb, "name_jetzt": c.get("Name"),
         "jahr": c.get("ProductionYear"), "tmdb_jetzt": (c.get("ProviderIds") or {}).get("Tmdb"),
         "ok": ok, "gesperrt": c.get("LockData"), "fehler": r["fehler"]})
    print("OK" if ok else "FEHLER - siehe Log " + LOG)


def run_restore(args):
    """Sicherung aus index.jsonl zurueckspielen (je Datei die aelteste Sicherung) + Jellyfin-Ablauf."""
    if not args.backup_dir:
        sys.exit("--restore braucht --backup-dir")
    idx = os.path.join(args.backup_dir, "index.jsonl")
    first = {}
    try:
        lines = _read_lines(idx)
    except OSError as e:
        sys.exit("Sicherungs-Index nicht lesbar (%s): %s" % (idx, e))
    for l in lines:
        if l.strip():
            d = json.loads(l)
            first.setdefault(d["original"], d["sicherung"])
    if not first:
        sys.exit("Sicherungs-Index ist leer: " + idx)
    folders = {}
    for orig, sich in first.items():
        folders.setdefault(os.path.dirname(orig), []).append((orig, sich))
    for fo, files in folders.items():
        print("Zurueck: %s <- %s" % (fo, ", ".join(os.path.basename(s) for _, s in files)))
    if not args.apply:
        print("Nur Anzeige - nichts geaendert.")
        return
    if not k:
        sys.exit("Umgebungsvariable K (Jellyfin-Key) fehlt")
    user = admin_user()
    items = load_items(user)
    for fo, files in folders.items():
        if datetime.datetime.now().hour >= 19:
            log({"abbruch": "19 Uhr"})
            break
        iid = find_item(items, fo)
        if not iid:
            log({"ordner": fo, "fehler": "Jellyfin-Eintrag nicht eindeutig gefunden"})
            continue
        log({"begonnen": True, "ordner": fo, "id": iid, "restore": True})
        for orig, sich in files:
            write_bytes_keep_mode(orig, _read_bytes(sich))
        nfo = os.path.join(fo, "movie.nfo")
        _, name = read_nfo_title(nfo)
        mit_poster = any(os.path.basename(o) == "poster.jpg" for o, _ in files)
        r = jf_cycle(user, iid, REFRESH_ALLES if mit_poster else REFRESH_TITEL, name or "",
                     extra_wait=15 if mit_poster else 0)
        c = r["item"] or {}
        ok = bool(r["fertig"] and not r["fehler"] and c.get("LockData") is True)
        log({"id": iid, "ordner": fo, "restore": True, "name_jetzt": c.get("Name"), "ok": ok,
             "gesperrt": c.get("LockData"), "fehler": r["fehler"]})
        print(("OK   " if ok else "FEHLER ") + fo)
        if not ok:
            break


def main():
    global LOG
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--enricher", default="/volume1/dvb-library/enricher.py")
    ap.add_argument("--filme", default=FILME)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--backup-dir")
    ap.add_argument("--neu-tmdb", type=int)
    ap.add_argument("--ordner")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--log-dir", default="/volume1/dvb-library")
    args = ap.parse_args()
    LOG = os.path.join(args.log_dir, "titel_reparatur_%s.jsonl" % datetime.date.today().strftime("%Y%m%d"))
    if args.restore:
        run_restore(args)
        return
    E = load_enricher(args.enricher)
    if args.neu_tmdb:
        if not args.ordner:
            sys.exit("--neu-tmdb braucht --ordner")
        run_neu_tmdb(args, E)
    else:
        run_titel(args, E)


if __name__ == "__main__":
    main()
