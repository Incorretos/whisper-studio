"""Local media identity, names and on-demand library analysis."""
import hashlib
import re
import threading
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, urlencode

from .covers import probe

MOVE_LOCK = threading.Lock()


def host(url):
    try:
        return (urlsplit(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def platform(url):
    domain = host(url)
    for name, domains in (("YouTube", ("youtube.com", "youtu.be")), ("X", ("x.com", "twitter.com")),
                          ("Facebook", ("facebook.com", "fb.watch", "fb.com")),
                          ("Instagram", ("instagram.com",)), ("TikTok", ("tiktok.com",)),
                          ("Twitch", ("twitch.tv",)), ("Vimeo", ("vimeo.com",))):
        if any(domain == d or domain.endswith("." + d) for d in domains):
            return name
    return domain or "Local"


def identity(url):
    """Strip tracking only. Keep meaningful query parameters on unknown sites."""
    if not host(url):
        return ""
    u = urlsplit(url)
    path = u.path.rstrip("/")
    site = platform(url)
    pairs = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid")]
    if site == "YouTube":
        vid = dict(pairs).get("v")
        if host(url) == "youtu.be" or path.startswith(("/shorts/", "/live/", "/embed/")):
            vid = path.split("/")[-1]
        if vid:
            return "yt:" + vid
    if site == "X" and (m := re.search(r"/status/(\d+)(/video/\d+)?$", path)):
        return "x:" + m[1] + (m[2] or "")
    if site == "Instagram" and (m := re.search(r"/(?:reel|p)/([\w-]+)$", path)):
        return "ig:" + m[1]
    if site == "Facebook" and (post := dict(pairs).get("multi_permalinks")):
        return "fb:" + post
    return u._replace(netloc=u.netloc.lower(), path=path, query=urlencode(pairs), fragment="").geturl()


def private_url(url):
    if not isinstance(url, str) or not host(url):
        return True
    u = urlsplit(url)
    return (u.username is not None or host(url).endswith(".fbcdn.net") or
            any(re.search(r"token|signature|^sig$|^auth$|^key$|credential|session|^policy$|^expires$", k, re.I)
                for k, _ in parse_qsl(u.query)))


def safe_stem(text):
    value = unicodedata.normalize("NFC", text)
    value = re.sub(r'[\x00-\x1f<>:"/\\|?*\u200b\u202a-\u202e]', " ", value)
    value = " ".join(value.split()).strip(" .")[:140].rstrip(" .")
    if re.match(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", value, re.I):
        value = "_" + value
    return value or "Mídia"


def clean_stem(stem):
    # The last bracketed token is supplied by our yt-dlp output template.
    title = re.sub(r"\s+\[[^\[\]]+\]$", "", stem).strip()
    title = re.sub(r"^(?:\d[\d.,]*[KM]?\s+(?:views|visualizações|reactions|reações)\s*[·|•]\s*)+", "", title, flags=re.I)
    return safe_stem(title or stem)


def move_unique(source, folder, name):
    with MOVE_LOCK:
        target = folder / name
        index = 2
        while target.exists():
            target = folder / f"{Path(name).stem} ({index}){Path(name).suffix}"
            index += 1
        source.rename(target)
        return target


def rename_media(source, title):
    """Keep any associated SRT/VTT subtitles with a renamed video."""
    target = source.with_name(safe_stem(title) + source.suffix)
    if target.name == source.name:
        return source
    pairs = [(source, target)]
    for sub in source.parent.iterdir():
        if (sub.name.startswith(source.stem + ".") and sub.suffix.lower() in (".srt", ".vtt")
                and sub.name[len(source.stem):].count(".") <= 2 and sub.is_file()):
            pairs.append((sub, target.with_name(target.stem + sub.name[len(source.stem):])))
    with MOVE_LOCK:
        if any(a != b and b.exists() for a, b in pairs):
            raise FileExistsError("Esse nome já existe na pasta. Escolha outro nome.")
        done = []
        try:
            for old, new in pairs:
                old.rename(new)
                done.append((old, new))
        except OSError:
            for old, new in reversed(done):
                new.rename(old)
            raise
    return target


def analyze(control, items, previous, technical=False, duplicates=False):
    from collections import Counter
    counts = Counter(i.size for i in items if i.size)
    index, groups = {}, {}
    for i in items:
        control.check()
        if not i.size:
            continue
        key = f"{i.path}|{i.size}|{i.stamp}"
        meta = dict(previous.get(key, {}))
        try:
            if technical and "duration" not in meta:
                duration, width, height = probe(i.path)
                meta.update(duration=duration, resolution=min(width, height))
            if duplicates and counts[i.size] > 1:
                if not meta.get("digest"):
                    digest = hashlib.sha256()
                    with i.path.open("rb") as stream:
                        while chunk := stream.read(1024 * 1024):
                            control.check()
                            digest.update(chunk)
                    meta["digest"] = digest.hexdigest()
                groups.setdefault(meta["digest"], []).append(i.path)
        except (OSError, ValueError):
            pass
        if meta:
            index[key] = meta
    return index, {p: k for k, paths in groups.items() if len(paths) > 1 for p in paths}
