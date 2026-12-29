"""Generate a bounded, reusable cover per file revision. No GUI objects here."""
import hashlib
import io
import json
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from PIL import Image, ImageFilter, ImageOps, ImageEnhance

from .process import tool, HIDDEN


def probe(path):
    response = subprocess.run([tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file,pipe", "-show_entries",
                               "format=duration:stream=width,height,codec_type", "-of", "json", str(path)],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=14, creationflags=HIDDEN)
    info = json.loads(response.stdout)
    video = next((v for v in info.get("streams", []) if v.get("width")), {})
    try:
        duration = float(info.get("format", {}).get("duration", 0))
    except (ValueError, TypeError):
        duration = 0
    return duration, video.get("width", 0), video.get("height", 0)


def framed(data):
    size = (640, 360)
    with Image.open(io.BytesIO(data)) as im:
        if im.width * im.height > 35_000_000:
            raise ValueError("Imagem muito grande.")
        im = ImageOps.exif_transpose(im).convert("RGB")
        if abs(im.width / im.height - 16 / 9) < .04:
            cover = ImageOps.fit(im, size, Image.Resampling.LANCZOS)
        else:
            back = ImageOps.fit(im, (160, 90)).filter(ImageFilter.GaussianBlur(9))
            cover = ImageEnhance.Brightness(back).enhance(.56).resize(size)
            im.thumbnail(size, Image.Resampling.LANCZOS)
            # Upscale only the foreground if the original frame was small.
            fit = ImageOps.contain(im, size, Image.Resampling.LANCZOS)
            cover.paste(fit, ((size[0] - fit.width) // 2, (size[1] - fit.height) // 2))
        out = io.BytesIO()
        cover.save(out, "JPEG", quality=89)
        return out.getvalue()


def preview_frame(url):
    """Try a bounded MP4/WebM sample when a direct link supplies no artwork."""
    ext = Path(urlsplit(url).path).suffix.lower()
    if ext not in (".mp4", ".webm", ".mov", ".m4v") or urlsplit(url).scheme not in ("http", "https"):
        return b""
    request = urllib.request.Request(url, headers={"Range": "bytes=0-3145727", "User-Agent": "Mozilla/5.0"})
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / ("preview" + ext)
        with urllib.request.urlopen(request, timeout=8) as response:
            sample = response.read(3145728)
        if sample[4:8] != b"ftyp" and not sample.startswith(bytes.fromhex("1a45dfa3")):
            return b""
        source.write_bytes(sample)
        item = SimpleNamespace(path=source, stamp=0, size=len(sample), audio=False)
        return local_cover(item, Path(temp) / "cache")[0]


def remote_cover(url):
    if urlsplit(url).scheme not in ("https", "http"):
        return b""
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=8) as response:
        raw = response.read(8 * 1024 * 1024)
    return framed(raw)


def local_cover(item, cache):
    key = hashlib.sha256(f"v2{item.path}/{item.stamp}/{item.size}".encode()).hexdigest()
    path = cache / (key + ".jpg")
    meta = cache / (key + ".json")
    if path.is_file() and meta.is_file():
        try:
            return path.read_bytes(), *json.loads(meta.read_text())
        except (OSError, ValueError):
            pass
    duration, width, height = probe(item.path)
    if not width:
        return b"", duration, 0, 0
    offset = 0 if item.audio else min(12, duration * .17)
    for seek in (offset, 0):
        result = subprocess.run([tool("ffmpeg"), "-v", "error", "-threads", "2", "-ss", str(seek), "-protocol_whitelist", "file,pipe", "-i",
                                 str(item.path), "-frames:v", "1", "-vf", "scale=640:640:force_original_aspect_ratio=decrease,setsar=1",
                                 "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "-"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=HIDDEN, timeout=15)
        if result.stdout:
            data = framed(result.stdout)
            try:
                cache.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                meta.write_text(json.dumps([duration, width, height]))
            except OSError:
                pass
            return data, duration, width, height
    return b"", duration, width, height


def motion_frames(control, item, duration):
    """Decode at most 12 small, silent frames after a deliberate hover."""
    control.check()
    offset = min(20, duration * .2)
    cmd = [tool("ffmpeg"), "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe",
           "-threads", "2", "-ss", str(offset), "-i", str(item.path), "-t", "3", "-an",
           "-vf", "fps=4,scale=288:162:force_original_aspect_ratio=decrease,pad=288:162:(ow-iw)/2:(oh-ih)/2",
           "-frames:v", "12", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=7, creationflags=HIDDEN).stdout


def prune(cache):
    if not cache.is_dir():
        return
    files = sorted(cache.glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    for file in files[1500:]:
        file.unlink(missing_ok=True)
        file.with_suffix(".json").unlink(missing_ok=True)
