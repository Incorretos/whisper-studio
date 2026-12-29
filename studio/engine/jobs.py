"""Downloads and conversions. Each job owns a temporary directory and a frozen options snapshot."""
import json
import re
import time
import shutil
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from http.client import IncompleteRead

from .catalog import clean_stem, move_unique, private_url
from .transfer import workspace
from .process import tool
from .covers import probe
from .library import MEDIA, FORMATS, AUDIO_FORMATS, DATA
from .facebook_source import FacebookMediaRedirects, extract_facebook_video
from .quality import build_video_format_selector
from .subtitles import fix_youtube_rolling_subtitles


def is_url(text):
    try:
        u = urlsplit(text)
        return u.scheme in ("http", "https") and bool(u.hostname) and not re.search(r"\s", text)
    except ValueError:
        return False


def is_source(text):
    return text.lstrip("\ufeff \t\r\n").lower().startswith(("<!doctype", "<html", "<script"))


def convert_file(control, publish, source, fmt, folder, prefix="", stem=None):
    ext, args = FORMATS[fmt]
    folder.mkdir(parents=True, exist_ok=True)
    duration, width, _ = probe(source)
    if not width and fmt not in AUDIO_FORMATS:
        raise ValueError("Este arquivo só tem áudio. Escolha um formato de áudio.")
    errors = []
    publish("progress", (prefix + "Convertendo…", -1))

    def parse(line):
        if line.startswith("out_time_us=") and duration and line[12:].isdigit():
            percent = min(99, int(float(line[12:]) / 10000 / duration))
            publish("progress", (prefix + "Convertendo", percent))
        elif "=" not in line:
            errors.append(line)

    with tempfile.TemporaryDirectory(dir=folder, prefix=".converter-") as tmp:
        output = Path(tmp) / ("saida." + ext)
        command = [tool("ffmpeg"), "-nostdin", "-loglevel", "error", "-i", source, "-progress", "pipe:1",
                   "-nostats", *args.split(), "-threads", "4", output]
        if control.run(command, parse) or not output.is_file():
            raise RuntimeError(" ".join(errors[:3]) or "Não foi possível converter o arquivo.")
        return move_unique(output, folder, (stem or source.stem) + "." + ext)


def convert_many(control, publish, files, fmt, folder):
    errors = []
    for i, source in enumerate(files, 1):
        control.check()
        try:
            path = convert_file(control, publish, source, fmt, folder, f"{i} de {len(files)}  ·  ")
            publish("saved", (path, ""))
        except (OSError, ValueError, RuntimeError) as error:
            errors.append(f"{source.name} — {error}")
    if errors:
        raise RuntimeError("\n".join(errors))


def base_args(options):
    args = [tool("yt-dlp"), "--ignore-config", "--no-warnings", "--no-colors", "--encoding", "utf-8",
            "--socket-timeout", "18", "--retries", str(options.get("retries", 3)), "--ffmpeg-location", str(Path(tool("ffmpeg")).parent)]
    if options.get("speed_limit"):
        args += ["--limit-rate", str(int(options["speed_limit"])) + "K"]
    login = options.get("browser_login", "")
    if login in ("firefox", "chrome", "edge", "brave", "opera"):
        args.extend(["--cookies-from-browser", login])
    elif login.startswith("Arquivo:"):
        path = Path(login.partition(":")[2].strip())
        if not path.is_file():
            raise ValueError("O arquivo de cookies não foi encontrado. Confira as preferências.")
        args.extend(["--cookies", str(path)])
    return args


def helpful(message):
    low = message.lower()
    if "cookie" in low or "sign in" in low or "login" in low:
        return "Confira a sessão em Preferências. Para o Facebook, você também pode colar o código da publicação."
    if "facebook" in low:
        return "Não consegui ler essa publicação. Use a seção Facebook e cole o código-fonte atualizado."
    return re.sub(r"https?://\S+", "link", message.removeprefix("ERROR: ")).strip()[:380] or "Confira o endereço e tente novamente."


def preview(control, url, options):
    if not is_url(url):
        raise ValueError("Informe um link de vídeo ou áudio.")
    result = []
    cmd = base_args(options) + ["--dump-single-json", "--flat-playlist", "--skip-download", "--", url]
    if control.run(cmd, result.append) or not result:
        raise RuntimeError(helpful(result[-1] if result else ""))
    info = json.loads(result[-1])
    entries = info.get("entries") or []
    first = next((e for e in entries if e), info)
    images = first.get("thumbnails") or [{}]
    return dict(title=info.get("title") or first.get("title") or urlsplit(url).hostname,
                thumb=info.get("thumbnail") or first.get("thumbnail") or images[-1].get("url"),
                duration=info.get("duration"), entries=[(i, e.get("title") or str(i))
                    for i, e in enumerate(entries, 1) if e])


def facebook(control, publish, source, tmp):
    if isinstance(source, Path):
        source = source.read_text(encoding="utf-8-sig")
    video = extract_facebook_video(source)
    target = tmp / f"Facebook [{video.video_id}].mp4"
    for url, quality in video.sources:
        control.check()
        request = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0", "Accept": "video/mp4,*/*", "Referer": "https://www.facebook.com/"})
        try:
            with urllib.request.build_opener(FacebookMediaRedirects()).open(request, timeout=22) as response:
                total = int(response.getheader("Content-Length") or 0)
                if response.status != 200 or response.headers.get_content_type() not in ("video/mp4", "application/octet-stream"):
                    continue
                count = 0
                with target.open("wb") as out:
                    while chunk := response.read(256 * 1024):
                        control.check()
                        if not count and chunk[4:8] != b"ftyp":
                            raise OSError("MP4 inválido")
                        out.write(chunk)
                        count += len(chunk)
                        publish("progress", (f"Facebook  ·  {quality}", count * 100 // total if total else -1))
                if count >= 1024 and (not total or count == total):
                    return target, video.post_url
        except PermissionError:
            raise
        except (OSError, IncompleteRead):
            continue
    raise RuntimeError("O link do vídeo expirou ou está incompleto. Recarregue a publicação e copie o código novamente.")


def download(control, publish, source, options):
    folder = Path(options["download_path"])
    folder.mkdir(parents=True, exist_ok=True)
    fmt = options["download_format"]
    publish("progress", ("Conectando…", -1))
    code, errors = 0, []
    with workspace(options) as tmp:
        if isinstance(source, Path) or is_source(source):
            file, url = facebook(control, publish, source, tmp)
            files = [file]
        else:
            if not is_url(source):
                raise ValueError("Use um endereço que comece com http ou https.")
            files = []
            url = "" if private_url(source) else source
            args = base_args(options) + [
                "--newline", "--continue", "--progress", "--windows-filenames", "--no-simulate",
                "--output-na-placeholder", "null", "--print", "before_dl:INFO:%(title)j|%(thumbnail)j",
                "--print", "after_move:FILE:%(filepath)j",
                "--progress-template", "download:PROG:%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
                "-P", str(tmp), "-o", "%(title).95B [%(id).40B].%(ext)s",
                "-f", "bestaudio/best" if fmt in AUDIO_FORMATS else build_video_format_selector(options["video_quality"])]
            if options.get("items"):
                args += ["--playlist-items", options["items"]]
            elif not options.get("playlist"):
                args.append("--no-playlist")
            if options.get("dl_subs") or options.get("dl_auto_subs"):
                args += ["--sub-langs", "pt,pt-BR,en", "--convert-subs", "srt"]
                if options.get("dl_subs"):
                    args.append("--write-subs")
                if options.get("dl_auto_subs"):
                    args.append("--write-auto-subs")

            def parse(line):
                if line.startswith("FILE:"):
                    saved = Path(json.loads(line[5:])).resolve()
                    if saved.is_relative_to(tmp.resolve()) and saved.suffix[1:].lower() in MEDIA:
                        files.append(saved)
                elif line.startswith("PROG:"):
                    pct, speed, eta = (s.strip() for s in line[5:].split("|", 2))
                    num = re.search(r"[\d.]+", pct)
                    text = "Baixando"
                    if "/s" in speed:
                        text += "  ·  " + speed
                    if ":" in eta:
                        text += "  ·  " + eta + " restantes"
                    publish("progress", (text, int(float(num[0])) if num else -1))
                elif line.startswith("INFO:"):
                    try:
                        title, thumb = line[5:].rsplit("|", 1)
                        publish("meta", (json.loads(title), json.loads(thumb)))
                    except ValueError:
                        pass
                elif line.startswith("ERROR"):
                    errors.append(line)
            code = control.run(args + ["--", source], parse)
            if not files:
                raise RuntimeError(helpful(errors[-1] if errors else "Nenhum arquivo de mídia encontrado."))
        for file in dict.fromkeys(files):
            control.check()
            stem = file.stem
            if options.get("clean_names", True):
                if isinstance(source, Path) or is_source(source):
                    stem = time.strftime("Facebook %Y-%m-%d %H-%M-%S")
                else:
                    stem = clean_stem(stem)
            if fmt == "Original":
                final = move_unique(file, folder, stem + file.suffix)
            else:
                final = convert_file(control, publish, file, fmt, folder, stem=stem)
            publish("saved", (final, url))
            for sub in tmp.glob("*.srt"):
                if sub.name.startswith(file.stem + "."):
                    fix_youtube_rolling_subtitles(sub)
                    move_unique(sub, folder, final.stem + sub.name[len(file.stem):])
        if code:
            raise RuntimeError(helpful(errors[-1] if errors else "Parte da lista não pôde ser baixada."))


def update_downloader(control, publish):
    folder = DATA / "ferramentas"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "yt-dlp.exe"
    if not path.exists():
        shutil.copy2(tool("yt-dlp"), path)
    lines = []
    if control.run([path, "--ignore-config", "-U"], lines.append):
        raise RuntimeError(helpful(lines[-1] if lines else "Falha na atualização."))
    return lines[-1] if lines else "yt-dlp atualizado."
