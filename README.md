# MusicHoarder

Musik-Ordner Checker für Windows 11.  
Scannt einen Ordner auf Duplikate, ähnliche Dateinamen, Benennungsfehler und Audio-Tag-Probleme.  
**Read-only – es wird nichts verändert oder gelöscht.**

---

## Voraussetzungen

- Python 3.11 oder neuer (getestet mit 3.13)
- Windows 10 / 11

## Installation

```powershell
# Im Projektordner öffnen
cd musichoarder

# Abhängigkeiten installieren
pip install -r requirements.txt
```

## Starten

```powershell
python main.py
```

---

## Funktionen

| Kategorie | Was wird geprüft |
|---|---|
| **Duplikate** | Dateien mit gleichem Namen aber verschiedenen Endungen (z.B. `.mp3` + `.aiff`) |
| **Ähnliche Namen** | Dateinamen mit >85 % Ähnlichkeit (mögliche Tippfehler) |
| **Benennung** | Einhaltung des Formats `Artist - Track (Mix)`, Leerzeichen am Anfang/Ende |
| **Tags** | Fehlende oder mit Leerzeichen gepolsterte `Title`/`Artist`-Tags |

### Naming Convention

```
Artist - Track (Original Mix)
Artist1, Artist2 - Track (Artist3 Remix)
Artist - Track (VIP)
Artist - Track (Artist2 VIP)
```

### Unterstützte Formate

`.mp3` · `.aiff` · `.aif` · `.wav` · `.flac` · `.ogg` · `.m4a` · `.alac`

---

## Bedienung

1. **Ordner auswählen** – Auf „Durchsuchen" klicken oder Pfad manuell eingeben.
2. **Scan starten** – Auf „▶ Scan starten" klicken.
3. **Ergebnisse filtern** – Links in der Sidebar eine Kategorie anklicken.
4. **Datei im Explorer anzeigen** – Rechtsklick auf eine Datei → „Im Explorer anzeigen".
5. **Pfad kopieren** – Rechtsklick → „Pfad kopieren".

---

## Optional: Als .exe bauen

```powershell
pip install pyinstaller
pyinstaller --onefile --windowed --name MusicHoarder main.py
# Die .exe liegt dann in dist/MusicHoarder.exe
```
