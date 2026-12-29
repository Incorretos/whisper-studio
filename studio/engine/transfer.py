"""Queue persistence and private per-download staging for resumable transfers."""
import re
import shutil
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

from .catalog import private_url, identity
from .library import read, save, FORMATS, QUALITIES

FIELDS = ("download_path", "download_format", "video_quality", "playlist", "items",
          "dl_subs", "dl_auto_subs", "clean_names", "speed_limit", "retries")


def task(url, opts):
    return dict(uid=uuid.uuid4().hex, url=url, opts=dict(opts))


def fingerprint(job):
    opts = job["opts"]
    return (identity(job["url"]), opts["download_format"], opts.get("video_quality"),
            opts.get("playlist"), opts.get("items"), opts.get("dl_subs"), opts.get("dl_auto_subs"),
            Path(opts["download_path"]))


def restore_queue(path, cfg):
    pending, failed, seen = [], [], set()
    for entry in read(path, []):
        if not isinstance(entry, dict) or private_url(entry.get("url")):
            continue
        opts = entry.get("opts", {})
        if not isinstance(opts, dict) or not isinstance(opts.get("download_path"), str):
            continue
        if opts.get("download_format") not in FORMATS or opts.get("video_quality") not in QUALITIES:
            continue
        job = task(entry["url"], {k: opts[k] for k in FIELDS if k in opts})
        if re.fullmatch("[0-9a-f]{32}", str(entry.get("uid", ""))):
            job["uid"] = entry["uid"]
        if job["uid"] in seen:
            continue
        seen.add(job["uid"])
        job["opts"]["browser_login"] = cfg.get("browser_login", "")
        if entry.get("error"):
            job["error"] = str(entry["error"])[:350]
            failed.append(job)
        else:
            job["interrupted"] = bool(entry.get("interrupted"))
            pending.append(job)
    return pending, failed


def persist(path, running, pending, failed):
    rows = []
    for job in [*running, *pending, *failed]:
        url = job["url"]
        if not isinstance(url, str) or not url.startswith(("http://", "https://")) or private_url(url):
            continue
        rows.append(dict(uid=job["uid"], url=url, opts={k: v for k, v in job["opts"].items() if k in FIELDS},
                         interrupted=bool(job.get("control") or job.get("interrupted")),
                         error=job.get("error", "")))
    save(path, rows)


def partial_dir(opts):
    uid = opts.get("resume_id")
    if not isinstance(uid, str) or not re.fullmatch("[0-9a-f]{32}", uid):
        return None
    base = Path(opts["download_path"])
    path = base / (".whisper-" + uid)
    if path.is_symlink() or path.is_junction():
        raise ValueError("A pasta de download temporário foi redirecionada.")
    return path


def discard(opts):
    path = partial_dir(opts)
    if path and path.is_dir() and (path / ".whisper-part").is_file():
        shutil.rmtree(path)


@contextmanager
def workspace(opts):
    path = partial_dir(opts)
    if not path:
        with tempfile.TemporaryDirectory(dir=opts["download_path"], prefix=".whisper-") as temp:
            yield Path(temp)
        return
    marker = path / ".whisper-part"
    if not path.exists():
        path.mkdir()
        marker.touch()
    elif not marker.is_file():
        raise OSError("A pasta temporária já existe e não pertence ao download.")
    # Only a successful job reaches discard. An interrupted job can reuse its parts.
    yield path
    discard(opts)
