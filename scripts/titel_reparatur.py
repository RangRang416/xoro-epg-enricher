#!/usr/bin/env python3
"""#59: Abgeschnittene Filmtitel (Umlaut-Fehler im RECInfo-Notweg) in movie.nfo und Jellyfin reparieren.

Laeuft auf der NAS. Standard = Probelauf (nur Liste alt -> neu, aendert nichts).
  K=<jellyfin-key> python3 titel_reparatur.py                      # Probelauf
  K=... python3 titel_reparatur.py --apply --limit 5 --backup-dir /volume1/dvb-library/titel-backup-<datum>
  K=... T=<tmdb-key> python3 titel_reparatur.py --neu-tmdb <id> --ordner "Die Sch (2018)" [--apply --backup-dir ...]
Nichts wird umbenannt oder geloescht. Nur Python-Standardbibliothek (3.8)."""
import argparse
import datetime
import importlib.util
import json
import os
import re
import shutil
import sys
import time
import urllib.request
from xml.sax.saxutils import escape, unescape

BASE = "http://192.168.2.9:8096"
FILME = "/volume1/1/Filme"
MAPS = {"/volume1/1/Filme": "/bestehende-filme"}
# Felder, die sich beim Refresh/Sperren legitim aendern (wie trailer_rollout.py) + Name/Sortierung.
SKIP = {"RemoteTrailers", "LockData", "Etag", "DateLastSaved", "DateLastRefreshed", "UserData",
        "Name", "SortName", "ForcedSortName"}
TITLE_RE = re.compile(rb"<title>([^<]*)</title>")
TRAILER_RE = re.compile(r"<trailer>([^<]*)</trailer>")
ENT = {"&quot;": '"', "&apos;": "'"}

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


def read_nfo_title(nfo_path):
    """Gibt (bytes, titel) zurueck; titel None, wenn nicht genau ein einfaches <title> vorhanden."""
    raw = open(nfo_path, "rb").read()
    m = TITLE_RE.findall(raw)
    if len(m) != 1:
        return raw, None
    return raw, unescape(m[0].decode("utf-8"), ENT)


def find_item(user, folder):
    """Jellyfin-Film zu einem NAS-Ordner (ueber Path)."""
    d = jf(folder)
    items = req(f"/Users/{user}/Items?Recursive=true&IncludeItemTypes=Movie&Fields=Path")["Items"]
    hit = [i for i in items if os.path.dirname(i.get("Path") or "") == d]
    return hit[0]["Id"] if len(hit) == 1 else None


def wait_name(user, iid, name, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(5)
        if req(f"/Users/{user}/Items/{iid}").get("Name") == name:
            return True
    return False


def backup(backup_dir, files):
    """Sicherung der Originaldateien + index.jsonl. files: Liste Pfade. Gibt Zielordner zurueck."""
    os.makedirs(backup_dir, exist_ok=True)
    idx = os.path.join(backup_dir, "index.jsonl")
    n = sum(1 for _ in open(idx, encoding="utf-8")) if os.path.exists(idx) else 0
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
    tmp = path + ".tmp59"
    with open(tmp, "wb") as f:
        f.write(data)
    shutil.copymode(path, tmp)
    os.replace(tmp, path)


def candidates(E, filme):
    cands, skipped = [], []
    for name in sorted(os.listdir(filme)):
        folder = os.path.join(filme, name)
        rec, nfo = os.path.join(folder, "RECInfo.txt"), os.path.join(folder, "movie.nfo")
        if not (os.path.isfile(rec) and os.path.isfile(nfo)):
            continue
        if name.startswith("Bares f"):
            skipped.append(name)
            continue
        new = (E.parse_recinfo(__import__("pathlib").Path(rec)) or {}).get("title", "")
        try:
            raw, old = read_nfo_title(nfo)
        except (OSError, UnicodeDecodeError):
            continue
        if old and new and old.isascii() and len(new) > len(old) and new.startswith(old):
            cands.append({"ordner": folder, "nfo": nfo, "alt": old, "neu": new})
    return cands, skipped


def run_titel(args, E):
    cands, skipped = candidates(E, args.filme)
    print("Kandidaten: %d (uebersprungen: %s)" % (len(cands), ", ".join(skipped) or "-"))
    for c in cands:
        print("  %s -> %s   [%s]" % (c["alt"], c["neu"], os.path.basename(c["ordner"])))
    if not args.apply:
        print("Probelauf - nichts geaendert.")
        return
    if not args.backup_dir:
        sys.exit("--backup-dir ist bei --apply Pflicht")
    if not k:
        sys.exit("Umgebungsvariable K (Jellyfin-Key) fehlt")
    user = [x for x in req("/Users") if x.get("Policy", {}).get("IsAdministrator")][0]["Id"]
    done = set()
    import glob
    for lf in glob.glob(os.path.join(args.log_dir, "titel_reparatur_*.jsonl")):
        for l in open(lf, encoding="utf-8"):
            d = json.loads(l)
            if "ordner" in d and "id" in d:
                done.add(d["ordner"])
    todo = [c for c in cands if c["ordner"] not in done]
    log({"start": len(todo), "uebersprungen_ausnahme": skipped})
    for n_i, c in enumerate(todo):
        if n_i >= args.limit:
            log({"pause": "Stichprobe nach %d" % args.limit})
            break
        if datetime.datetime.now().hour >= 19:
            log({"abbruch": "19 Uhr"})
            break
        iid = find_item(user, c["ordner"])
        if not iid:
            log({"ordner": c["ordner"], "fehler": "Jellyfin-Eintrag nicht eindeutig gefunden"})
            continue
        a = req(f"/Users/{user}/Items/{iid}")
        s_vor = snap(a)
        backup(args.backup_dir, [c["nfo"]])
        raw = open(c["nfo"], "rb").read()
        new_raw = TITLE_RE.sub(lambda m: b"<title>" + escape(c["neu"]).encode("utf-8") + b"</title>", raw, count=1)
        write_bytes_keep_mode(c["nfo"], new_raw)
        a["LockData"] = False
        req(f"/Items/{iid}", "POST", a)
        req(f"/Items/{iid}/Refresh?Recursive=false&MetadataRefreshMode=FullRefresh&ImageRefreshMode=None"
            f"&ReplaceAllMetadata=false&ReplaceAllImages=false", "POST")
        fertig = wait_name(user, iid, c["neu"])
        b = req(f"/Users/{user}/Items/{iid}")
        b["LockData"] = True
        req(f"/Items/{iid}", "POST", b)
        cc = req(f"/Users/{user}/Items/{iid}")
        s_nach = snap(cc)
        diff = sorted(kk for kk in set(s_vor) | set(s_nach) if s_vor.get(kk) != s_nach.get(kk))
        ok = fertig and cc.get("Name") == c["neu"] and not diff and cc.get("LockData") is True
        log({"id": iid, "ordner": c["ordner"], "alt": c["alt"], "neu": c["neu"], "name_jetzt": cc.get("Name"),
             "ok": ok, "gesperrt": cc.get("LockData"), **({} if ok else {"geaenderte_felder": diff})})
        print(("OK   " if ok else "FEHLER ") + c["ordner"])
        if not ok:
            log({"abbruch": "Name falsch, andere Felder geaendert oder Sperre fehlt", "id": iid})
            break
    log({"fertig": True})


def run_neu_tmdb(args, E):
    folder = os.path.join(args.filme, args.ordner)
    nfo = os.path.join(folder, "movie.nfo")
    poster = os.path.join(folder, "poster.jpg")
    if not os.path.isdir(folder):
        sys.exit("Ordner nicht gefunden: " + folder)
    rec = E.parse_recinfo(__import__("pathlib").Path(os.path.join(folder, "RECInfo.txt"))) or {}
    channel, title = rec.get("channel", ""), rec.get("title", "")
    trailer = ""
    if os.path.exists(nfo):
        m = TRAILER_RE.search(open(nfo, encoding="utf-8").read())
        if m:
            trailer = unescape(m.group(1), ENT)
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
    user = [x for x in req("/Users") if x.get("Policy", {}).get("IsAdministrator")][0]["Id"]
    iid = find_item(user, folder)
    if not iid:
        sys.exit("Jellyfin-Eintrag nicht eindeutig gefunden")
    backup(args.backup_dir, [nfo, poster])
    xml = E.build_movie_nfo(d, channel, epg_title=title, trailer=trailer)
    with open(nfo, "w", encoding="utf-8") as f:
        f.write(xml)
    url = tmdb.poster_url(d)
    if url:
        with open(poster, "wb") as f:
            f.write(E.http_get_bytes(url))
    a = req(f"/Users/{user}/Items/{iid}")
    a["LockData"] = False
    req(f"/Items/{iid}", "POST", a)
    req(f"/Items/{iid}/Refresh?Recursive=false&MetadataRefreshMode=FullRefresh&ImageRefreshMode=FullRefresh"
        f"&ReplaceAllMetadata=true&ReplaceAllImages=true", "POST")
    fertig = wait_name(user, iid, title)
    time.sleep(15)  # Bilder nachladen lassen
    b = req(f"/Users/{user}/Items/{iid}")
    b["LockData"] = True
    req(f"/Items/{iid}", "POST", b)
    c = req(f"/Users/{user}/Items/{iid}")
    ok = fertig and c.get("Name") == title and c.get("LockData") is True
    log({"id": iid, "ordner": folder, "neu_tmdb": args.neu_tmdb, "name_jetzt": c.get("Name"),
         "jahr": c.get("ProductionYear"), "ok": ok, "gesperrt": c.get("LockData")})
    print("OK" if ok else "FEHLER - siehe Log " + LOG)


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
    ap.add_argument("--log-dir", default="/volume1/dvb-library")
    args = ap.parse_args()
    LOG = os.path.join(args.log_dir, "titel_reparatur_%s.jsonl" % datetime.date.today().strftime("%Y%m%d"))
    E = load_enricher(args.enricher)
    if args.neu_tmdb:
        if not args.ordner:
            sys.exit("--neu-tmdb braucht --ordner")
        run_neu_tmdb(args, E)
    else:
        run_titel(args, E)


if __name__ == "__main__":
    main()
