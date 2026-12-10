# Projekt: xoro-epg-enricher — Aktiver Stand

**Stand: 2026-12-10 | gepflegt vom Orchestrator (kein Planner-Spawn, Direktentscheidung) — Phasenstand #53/#65 und Einschränkung „ein Ordner = eine Serie“ neu; übrige Teile Stand 2026-11-29**

Diese Datei ist Zustandsbeschreibung, keine Historie. Für Entscheidungsverläufe: `CHANGELOG.md`, GitHub-Issues, `handover.md`. Für den WI-3-Plan im Detail: `wi3-plan-metadaten-luecke.md`.

---

## Ziel (PM, Bernd-Freigabe 2026-11-29, claude-system#116)

Filme, Serien, Fotos und Heimvideos landen von selbst mit deutschen Titeln und Beschreibungen in Jellyfin und laufen auf Fernseher und Handy ohne Ruckeln — auch beim Wechsel zwischen den Geräten (auf dem Handy anfangen, auf dem Fernseher weiterschauen). Fotos und Heimvideos kommen über Immich geordnet dazu.

**Zuführungswege (jeder mit eigenen Fehlerquellen, Probleme gehören in Issues, nicht hierher):**
1. **JDownloader auf dem Desktop-PC** → Eingangsordner auf der NAS (#53).
2. **JDownloader auf dem Laptop** → derselbe Eingangsordner wie beim Desktop (#63, noch nicht eingerichtet).
3. **Bestand auf dem Desktop-PC** (`windows-e`, nur E:; F: ist nicht eingebunden, #37) — der PC bleibt fest in der Kette (#45 gestrichen).
4. **Bestand auf der Buffalo-Festplatte** — weiter in Betrieb (#52).
5. **Fotos/Heimvideos über Immich** (#49–#51).

**Entfallen:** Aufnahmen vom Xoro. Der Xoro ist außer Betrieb; Aufnahmen macht künftig der Samsung-Fernseher auf USB-Stick. Der Aufnahme-Zweig (USB Copy → `aufnahmen/inbox` → `enricher.py`) wird nicht weiterentwickelt; was schon in Jellyfin liegt, bleibt.

**Vorläufig offen:** Ob die Samsung-Aufnahmen gerätegebunden verschlüsselt sind, ist nur aus Nutzerberichten bekannt, für Bernds Gerät ungeprüft (Prüfpunkt Bernd, claude-system#116). Bis dahin wird in dieser Sache nichts gebaut. Ist die Aufnahme verschlüsselt, wird *MediathekView* als Hauptweg für das öffentlich-rechtliche Angebot vorgeschlagen; ist sie es nicht, wird der Fernseher als neuer Zuführungsweg geprüft.

---

## Architektur (as-built)

**Aufnahme-Zweig stillgelegt (29.11.2026, #116):** Der Xoro ist außer Betrieb; der folgende Zweig wird nicht weiterentwickelt, vorhandene Aufnahmen bleiben in Jellyfin. Ob Samsung-TV-Aufnahmen als neuer Weg taugen, ist vorläufig offen (Verschlüsselung für Bernds Gerät ungeprüft, PM-Kommentar #116).

```
Xoro HRT 8772 (stillgelegt) → USB-Stick → Synology USB Copy → /volume1/aufnahmen/inbox/
       ↓ (DSM Task, alle 10 Min)
  enricher.py: RECInfo.txt → TMDb/TVDb API → NFO + Cover, verschiebt nach
  /volume1/1/Filme (Movies) bzw. .../Serien (Show/Season NN/SxxEyy.*)
       ↓
  Jellyfin (Docker auf Synology, 24/7) — Bibliotheken: Filme, Serien,
  Komo Filme/Fotos/Gifs (zweiter Nutzer, read-only Zusatz-Freigabe)
       ↓
  Wiedergabe: Chromecast with Google TV (Direct Play) + Jellyfin Android-App
```

**Eingangsordner (#53, live seit 2026-10-11, Filme 2026-10-21):**
```
JDownloader (lädt + entpackt selbst) → /volume1/1/Eingang/
       ↓ (DSM-Aufgabe `inbox_run.sh`, root, zur vollen Stunde — beobachtet 17:00 und 18:00, Zeitplan in DSM nicht nachgesehen; Sperrdatei /tmp/inbox_sort.lock)
  inbox.py: Name lesen (SxxExx → Serie, Titel+Jahr → Film; Release-Gruppe vor dem Namen wird ignoriert;
           Serie mit mehreren TVDb-Treffern nur mit Jahr im Namen/Paketordner; Film-Zweitstufe: genau ein
           TMDb-Treffer im Jahr, Zusatzwörter nur aus dem anderen Titel desselben Films, z. B. Reihenname)
  → TheTVDB (Serien) / TMDb (Filme) → Serie/Season NN/Serie - SxxEyy - Titel.ext bzw. Titel (Jahr)/
  + NFO (deutsch), Poster, Trailer (Serien, TVDb) → Reste nach Eingang/_Reste → Jellyfin: gezielt diese Serie auffrischen
```
Unsicheres bleibt im Eingang liegen und steht mit Grund in `Eingang/_Unklar.txt`. `unpack.py` (RAR-Notlösung, `--unpack`, AUS) packt nur Pakete, die ≥ 24 h komplett liegen, nie vor JDownloader; Archive wandern nach `_Reste/Archive-<Tag>/`, nie gelöscht. Code liegt auf der NAS unter `/volume1/dvb-library/` (inbox.py, enricher.py, unpack.py), Sicherung der Vorversion `*.bak-20261026`.

Windows-Desktop-PC bleibt fest in der Kette (#45 gestrichen, 29.11.): Bestand über CIFS-Mount `windows-e` (nur E:; F: nicht freigegeben/gemountet, #37 offen) und JDownloader, der lokal nach `F:\JD-Download` lädt und per Entpack-Erweiterung direkt nach `Y:\Eingang\<Paket>` (NAS) entpackt. Laptop-Nachbau: #63. Zusätzliche Quellen per CIFS-Bind-Mount: `buffalo-archiv` (alte Linkstation, Guest/SMBv1, unzuverlässig — siehe #52), `windows-e`.

Immich (separat, auf Rubens Windows-PC/WSL2) verwaltet Homevideos/Fotos ohne Filmtitel; per Brücke (`immich_jellyfin_bridge.py`) werden Alben als Jellyfin-Collections gespiegelt (täglich 18 Uhr Ortszeit).

## Phasenstand

| Bereich | Status |
|---|---|
| Kern-Pipeline (Aufnahme → NFO → Jellyfin) | **Stillgelegt** (Xoro außer Betrieb, 29.11.); Bestand bleibt, #59 repariert ihn |
| Wiedergabe ohne Transkodierung (ex-Phase VI) | Chromecast Direct Play funktioniert laut Feldbeobachtung 2026-05-30; kein VI-1/VI-3-Abschluss-Vermerk in der Historie — bei erneuten Transcoding-Problemen zuerst prüfen, ob das noch trägt, statt anzunehmen es sei formal abgeschlossen |
| Serien-Metadaten (Episode-TypeOptions, deutsche Beschreibungen) — jetzt Sammel-Issue #62 | **Geklärt (2026-09-27, Issue-Kommentare geprüft):** #29 hat einen fertigen Plan (WI-0-Spike + WI-1-Fix, Root Cause: leerer `<plot>`-Fallback auf Serien-Overview + vermutlich falsches TVDb-v4-ID-Format), aber **nie umgesetzt** — kein Kommentar nach der Planung. Hängt vermutlich weiterhin an WI-2 (Episode-TypeOptions, Stand 2026-06-17 unverändert: „Scan-Ansatz noch nicht getestet"). Nächster Schritt bei Wiederaufnahme: WI-2 abschließen, dann #29-WI-0/WI-1 |
| #53 Eingangsordner-Automatik | Serien + Filme live, Unklar-Liste + Trailer + Aufräumen (#57) live. 2026-12-10: Filme mit Reihenname vor dem deutschen Titel werden erkannt (Sherlock Holmes 1942). **Offen:** keine Zweitquelle (TVDb↔TMDb); Serien ohne Jahr bei mehreren TVDb-Treffern bleiben liegen (Idee: IMDb-Link aus Release-Info); Testfehler #61 |
| #65 Doppelte Serien-Einträge | **Nächste Aufgabe, vor #62 (Bernd 2026-12-10).** 8 Serien doppelt (6× Zweitordner auf Buffalo, Dalgliesh/Archie Zweitordner auf Synology). Barnaby zuerst: Buffalo-Kopie vs. Synology vergleichen, S1-Nummerierung (Folge 0) + gemischte Ordner (`7`/`Season 07`) korrigieren. Löschen nur mit Freigabe je Serie, Jellyfin nur diese Serie, tagsüber |
| #59 Titel am Umlaut abgeschnitten | **In Arbeit (Freigabe Bernd 29.11.):** Ursache `parse_recinfo`-Notweg (ASCII-Scan, 81/179 Aufnahmen) bricht am ersten Nicht-ASCII-Byte ab; `build_movie_nfo` übernimmt den EPG-Titel. Fix: Titel nur verlängern (Probelauf 17 verlängert, 162 unverändert). Bestand: 16 NFOs nur `<title>`, Ordner bleiben; „Die Sch“ = Die Schöne und das Biest (neu zuordnen, #47-Beleg); „Bares für Rares“ offen. |
| #62 (ex-#29) Bestandsserien (tinyMediaManager PRO/TVDB, `scripts/bestand_tmm.py`) | 3 von 46 Plänen angewendet (Wayward, Wednesday, Slow Horses); Rest erst nach Ende des Big-Bang-Downloads (NAS-Last). Von 11 „gesperrten" sind Columbo/Monk/Straßen von SF/Raumschiff Enterprise nur RAR-Reste neben fertigen Videos (freigebbar); echte Lücken: Bonanza, GoT, The Wire, Simpsons, Waltons, Parlament; Dalgliesh (andere TVDB-ID), Miss Marple (nicht erkannt). Nach jedem apply: Jellyfin braucht je nach Last 2–30 Min, Folgenzahl erst dann prüfen |
| #22 (HTTP 500 bei Playback-Ende) | **Geklärt (2026-09-27):** Kein offener Arbeitsposten mehr. Root Cause seit 28.08. bekannt (Android-TV-App sendet gelegentlich negative `PositionTicks`, Server fängt das nicht ab) — Ruben-Entscheidung 28.08.: bewusst kein Server-Patch, nur als Upstream-Bug dokumentiert. Wartet auf App-Update, kein Handlungsbedarf unsererseits. Issue könnte mit Verweis auf diesen Stand geschlossen werden (Ruben-Freigabe nötig) |
| #62 (ex-#32) Metadaten-Lücke (Filme ohne ProviderId) | WI-3.1 (Spike+Messskript) + WI-3.2 (URIInfo.bin-Ausschluss, Vollrollout 2026-09-27) fertig. **WI-3.3 (Branch-B-Write-Pfad) ist offen und der größte verbleibende Hebel** — siehe `wi3-plan-metadaten-luecke.md` |
| #52 Scan bricht bei Buffalo-Host-down ab | Nur einmalig workaround-behoben, strukturelle Lösung (eigene Library für Buffalo-Pfade) offen |
| Immich-Jellyfin-Brücke (#49-#51) | Fertig, alle drei geschlossen; Auslöser seit 29.11. täglich 18:00 Ortszeit (folgt Sommer-/Winterzeit), erster Lauf 30.11. |
| Zweiter Jellyfin-Nutzer „Komo" (#43) | Fertig, geschlossen 29.11. |

## Offene Architektur-Fragen (Ruben-Entscheidung)

- Nachtruhe-Wunsch (Router nachts aus) vs. nächtliche NAS-Tasks (Scan 01:00, Kapitelbilder 02:00, Trickplay 03:00) — noch nicht untersucht, ob ein abgeschalteter Router die NAS mit trifft

## Bekannte strukturelle Einschränkungen

- NAS: 1 GB RAM, kein Hardware-Transcoding, `admin`-SSH ohne passwortloses `sudo` (root-Aktionen brauchen Rubens eigenes Terminal)
- Jellyfin legt je Ordner eine eigene Serie an, auch bei gleicher TVDb-ID → dieselbe Serie in zwei Ordnern (z. B. Synology + Buffalo) erscheint doppelt (#65)
- Buffalo-Linkstation (2015, SMBv1/Guest) ist unzuverlässig und blockiert bei Ausfall die komplette Jellyfin-„Filme"-Bibliothek (#52)

---

*Frühere Planner/Controller-Diskussionsverläufe (Phase VI Transcoding-Analyse, Serien-Issues #21-#23 Ursachenanalyse) sind in der Git-Historie dieser Datei erhalten, hier aber nicht mehr abgebildet — nur das Ergebnis oben.*
