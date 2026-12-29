"""Local library, previous release import and atomic configuration writes."""
from __future__ import annotations
import json
import os
import re
import sys
import time
from pathlib import Path
from dataclasses import dataclass

ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
RESOURCES = Path(getattr(sys, "_MEIPASS", ROOT))
DATA = Path(os.getenv("LOCALAPPDATA", Path.home())) / "Whisper Studio"
VIDEO = set("mp4 webm mkv mov m4v flv avi mts mpeg mpg ts m2ts ogv 3gp wmv".split())
AUDIO = set("mp3 m4a aac wav ogg opus flac wma aiff oga mka alac".split())
MEDIA = VIDEO | AUDIO
FORMATS = {
    "Original": None,
    "MP4 · H.264": ("mp4", "-c:v libx264 -preset fast -crf 21 -pix_fmt yuv420p -c:a aac -movflags +faststart"),
    "MP4 · H.265": ("mp4", "-c:v libx265 -preset fast -crf 24 -tag:v hvc1 -c:a aac"),
    "WebM · VP9": ("webm", "-c:v libvpx-vp9 -b:v 0 -crf 30 -row-mt 1 -c:a libopus"),
    "MP4 · AV1": ("mp4", "-c:v libaom-av1 -cpu-used 6 -crf 29 -b:v 0 -c:a aac"),
    "MP3 · 192 kbps": ("mp3", "-vn -c:a libmp3lame -b:a 192k"),
    "MP3 · 320 kbps": ("mp3", "-vn -c:a libmp3lame -b:a 320k"),
    "AAC · 192 kbps": ("m4a", "-vn -c:a aac -b:a 192k"),
    "OGG · Vorbis": ("ogg", "-vn -c:a libvorbis -q:a 5"),
    "FLAC": ("flac", "-vn -c:a flac"),
    "WAV": ("wav", "-vn -c:a pcm_s16le"),
}
VIDEO_FORMATS = list(FORMATS)[:5]
AUDIO_FORMATS = list(FORMATS)[5:]
QUALITIES = ["Melhor disponível", "4K (2160p)", "Full HD (1080p)", "HD (720p)", "SD (480p)"]


def read(file, fallback):
    try:
        loaded = json.loads(file.read_text(encoding="utf-8-sig"))
        return loaded if type(loaded) is type(fallback) else fallback
    except (OSError, ValueError):
        return fallback


def save(file, obj):
    file.parent.mkdir(parents=True, exist_ok=True)
    temp = file.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(file)


class Store:
    def __init__(self, home=DATA, legacy=ROOT):
        self.home = home
        self.file = home / "preferencias.json"
        self.log = home / "historico.json"
        self.queue = home / "fila.json"
        self.cache = home / "capas"
        self.cfg = read(self.file, read(legacy / "whisper_studio_config.json", {}))
        self.entries = read(self.log, read(legacy / "downloads_log.json", []))
        self.cfg.setdefault("download_path", str(Path.home() / "Downloads" / "Whisper Vídeos"))
        for key in ("download_format", "convert_format"):
            val = self.cfg.get(key, "")
            if val not in FORMATS:
                legacy_formats = {"H.264": VIDEO_FORMATS[1], "H.265": VIDEO_FORMATS[2], "VP9": VIDEO_FORMATS[3],
                                  "AV1": VIDEO_FORMATS[4], "MP3 192": AUDIO_FORMATS[0], "MP3 320": AUDIO_FORMATS[1],
                                  "AAC": AUDIO_FORMATS[2], "OGG": AUDIO_FORMATS[3], "FLAC": "FLAC", "WAV": "WAV"}
                self.cfg[key] = next((v for k, v in legacy_formats.items() if val.startswith(k)),
                                     "Original" if key == "download_format" else VIDEO_FORMATS[1])
        if self.cfg.get("video_quality") not in QUALITIES:
            self.cfg["video_quality"] = QUALITIES[0]

    def commit(self):
        save(self.file, self.cfg)

    def add(self, path, url=""):
        p = Path(path)
        self.entries = [e for e in self.entries if Path(e.get("filepath", "")) != p]
        if str(p) in self.cfg.get("hidden", []):
            self.cfg["hidden"].remove(str(p))
            self.commit()
        self.entries.insert(0, dict(filepath=str(p), filename=p.name, type=p.suffix[1:].upper(),
                                    status="Sucesso", date=time.strftime("%Y-%m-%d %H:%M:%S"), url=url))
        save(self.log, self.entries)

    def renamed(self, old, new):
        for e in self.entries:
            if Path(e.get("filepath", "")) == old:
                e.update(filepath=str(new), filename=new.name)
        save(self.log, self.entries)
        for values in [self.cfg.get("favorites", []), *self.cfg.get("collections", {}).values()]:
            values[:] = [str(new) if Path(v) == old else v for v in values]
        self.commit()

    def forget(self, paths):
        for values in [self.cfg.get("favorites", []), *self.cfg.get("collections", {}).values()]:
            values[:] = [v for v in values if Path(v) not in paths]
        self.entries = [e for e in self.entries if Path(e.get("filepath", "")) not in paths]
        save(self.log, self.entries)
        self.cfg["hidden"] = list(set(self.cfg.get("hidden", [])) | {str(p) for p in paths})
        self.commit()


@dataclass(frozen=True)
class Item:
    path: Path
    size: int
    stamp: int
    url: str = ""
    date: str = ""

    @property
    def audio(self):
        return self.path.suffix[1:].lower() in AUDIO

    @property
    def title(self):
        return re.sub(r" \[[\w-]{6,}\]$", "", self.path.stem).strip() or self.path.stem

    @property
    def detail(self):
        amount = f"{self.size / 1048576:.1f} MB" if self.size >= 1048576 else f"{self.size / 1024:.0f} KB"
        return f"{self.path.suffix[1:].upper()}  ·  {amount.replace('.', ',')}" if self.size else "Arquivo ausente"


def last_saved_in(folder, entries):
    """Store.add keeps the most recent saves first, across all destinations."""
    for entry in entries:
        if entry.get("status") != "Sucesso" or not entry.get("filepath"):
            continue
        path = Path(entry["filepath"])
        if path.parent == folder and path.suffix[1:].lower() in MEDIA and path.is_file():
            return path
    return None


def scan(folder, entries, hidden):
    records = {Path(e["filepath"]): e for e in reversed(entries)
               if e.get("filepath") and e.get("status") == "Sucesso"}
    exclude = set(map(Path, hidden))
    try:
        for p in Path(folder).iterdir():
            if p not in exclude:
                records.setdefault(p, {})
    except OSError:
        pass
    found = []
    for p, e in records.items():
        if p.suffix[1:].lower() not in MEDIA:
            continue
        try:
            st = p.stat()
            if not p.is_file():
                continue
            size, stamp = st.st_size, st.st_mtime_ns
        except OSError:
            if not e:
                continue
            size, stamp = 0, 0
        date = e.get("date", "")
        if not date and stamp:
            date = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stamp / 1e9))
        found.append(Item(p, size, stamp, e.get("url", ""), date))
    return sorted(found, key=lambda item: (bool(item.size), item.date, item.stamp), reverse=True)
