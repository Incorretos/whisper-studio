"""On-demand, per-user components. No network calls on import or at startup."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import urllib.request
import uuid
import zipfile
from pathlib import Path

from .library import DATA, RESOURCES, read, save
from .process import tool

UV_WHEEL = ("https://files.pythonhosted.org/packages/c6/3b/0c1e2fe29bb0d87f6ba80b278c70f1d6b773646b548c56e8c99c5e48ac4c/"
            "uv-0.13.15-py3-none-win_amd64.whl")
UV_SHA = "6183584b554ee33119f58fde4fb7b30bbabc31515a8b4f6bcc7933dc9810c97b"
FF_ARCHIVE = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
VOICE_LOCK = threading.Lock()


def worker_path():
    if getattr(sys, "frozen", False):
        return RESOURCES / "voice" / "speech_worker.py"
    return Path(__file__).with_name("speech_worker.py")


def progress(send, message, percent=-1):
    send("progress", (message, percent))


def fetch(control, send, title, url, dest, expected, limit):
    if not re.fullmatch("[a-f0-9]{64}", expected):
        raise ValueError("Código de verificação inválido.")
    progress(send, title)
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=35) as response, dest.open("wb") as out:
        if not response.url.startswith("https://"):
            raise ValueError("Endereço de instalação inválido.")
        total = int(response.getheader("Content-Length") or 0)
        received = 0
        last = -1
        while chunk := response.read(256 * 1024):
            control.check()
            received += len(chunk)
            if received > limit:
                raise ValueError("O pacote recebido excedeu o tamanho previsto.")
            digest.update(chunk)
            out.write(chunk)
            if total and (percent := min(100, received * 100 // total)) != last:
                progress(send, title, percent)
                last = percent
    control.check()
    if digest.hexdigest() != expected:
        raise ValueError("A verificação do pacote falhou. Nenhuma alteração foi aplicada.")


def extract_binary(archive, suffix, destination):
    members = [n for n in archive.namelist() if n.endswith(suffix)]
    if len(members) != 1:
        raise ValueError("O pacote de instalação não contém o componente esperado.")
    with archive.open(members[0]) as src, destination.open("wb") as out:
        shutil.copyfileobj(src, out)


def voice_info():
    base = DATA / "voz"
    meta = read(base / "ativo.json", {})
    name = meta.get("folder", "")
    if not re.fullmatch("motor-[a-f0-9]{32}", name):
        return {}
    python = base / name / "Scripts" / "python.exe"
    if not python.is_file():
        return {}
    return dict(meta, python=python)


def run_checked(control, args, env, message, send):
    last = []
    def line(text):
        if not text:
            return
        last.append(text)
        del last[:-8]
        if text.startswith(("Downloading ", "Installing ", "Building ", "Using CPython")):
            progress(send, text.replace("Downloading", "Baixando").replace("Installing", "Instalando")
                     .replace("Building", "Preparando").replace("Using CPython", "Python")[:110])
    if control.run(args, line, env=env):
        reason = " ".join(last[-3:])[-340:]
        raise RuntimeError(f"{message} {reason}".strip())
    return last


def ensure_voice(control, send, device="cpu", update=False):
    # A CUDA installation also runs CPU jobs. Download the larger build only if selected.
    backend = "cu126" if device.startswith("cuda") else "cpu"
    with VOICE_LOCK:
        current = voice_info()
        if current and current.get("backend") == "cu126":
            backend = "cu126"
        if current.get("backend") == backend and not update:
            return current["python"]
        base = DATA / "voz"
        base.mkdir(parents=True, exist_ok=True)
        label = "GPU NVIDIA" if backend == "cu126" else "CPU"
        folder = base / ("motor-" + uuid.uuid4().hex)
        python = folder / "Scripts" / "python.exe"
        control.check()
        # Build the new environment next to the previous one. An interrupted update keeps the old engine.
        with tempfile.TemporaryDirectory(dir=base, prefix="instalacao-") as temp:
            scratch = Path(temp)
            wheel = scratch / "instalador.whl"
            uv = scratch / "uv.exe"
            fetch(control, send, "Baixando o instalador de voz…", UV_WHEEL, wheel, UV_SHA, 32*1024*1024)
            with zipfile.ZipFile(wheel) as archive:
                extract_binary(archive, "/scripts/uv.exe", uv)
            env = {k: v for k, v in os.environ.items() if not k.startswith(("UV_", "PIP_", "PYTHON"))}
            env.update(UV_PYTHON_INSTALL_DIR=str(base / "python"), UV_PYTHON_BIN_DIR=str(base / "bin"),
                       UV_CACHE_DIR=str(scratch / "cache"), UV_NO_PROGRESS="1", UV_NO_CONFIG="1",
                       UV_LINK_MODE="copy", UV_HTTP_TIMEOUT="120", PYTHONUTF8="1")
            try:
                progress(send, "Preparando o ambiente de voz…")
                run_checked(control, [uv, "venv", "--python", "3.12", "--no-project", folder], env,
                            "Não foi possível preparar o Python para a transcrição.", send)
                progress(send, f"Instalando Whisper e PyTorch para {label}…")
                run_checked(control, [uv, "pip", "install", "--python", python, "--torch-backend", backend,
                                      "--default-index", "https://pypi.org/simple", "--upgrade",
                                      "torch>=2.9,<3", "openai-whisper>=20250625"], env,
                            "Não foi possível instalar o motor de voz.", send)
                progress(send, "Conferindo o motor de voz…")
                check = ("import json,torch,whisper; "
                         "print(json.dumps(dict(torch=torch.__version__,whisper=whisper.__version__,"
                         "cuda=torch.version.cuda)))")
                lines = run_checked(control, [python, "-I", "-c", check], env, "Falha ao validar o motor.", send)
                versions = json.loads(lines[-1])
                if backend != "cpu" and not versions["cuda"]:
                    raise RuntimeError("O pacote instalado não inclui suporte a CUDA.")
                control.check()
                save(base / "ativo.json", dict(versions, backend=backend, folder=folder.name))
            except Exception:
                if folder.is_dir():
                    shutil.rmtree(folder, ignore_errors=True)
                raise
        if current:
            previous = current["python"].parents[1]
            if previous.parent == base and previous != folder and not previous.is_symlink():
                shutil.rmtree(previous, ignore_errors=True)
        return python

def check_media(control, directory=None):
    result = {}
    for name in ("yt-dlp", "ffmpeg", "ffprobe"):
        if directory and name == "yt-dlp":
            continue
        try:
            binary = directory / (name + ".exe") if directory else tool(name)
            lines = []
            code = control.run([binary, "--version" if name == "yt-dlp" else "-version"], lines.append)
            if not code and lines:
                version = lines[0] if name == "yt-dlp" else lines[0].split()[2]
                result[name] = version.split("-git-")[0].split("-essentials_build")[0].split("-full_build")[0]
        except (OSError, IndexError):
            continue
    return result


def update_media(control, send):
    parent = DATA / "ferramentas"
    parent.mkdir(parents=True, exist_ok=True)
    progress(send, "Consultando a versão estável do FFmpeg…")
    with urllib.request.urlopen(FF_ARCHIVE + ".sha256", timeout=20) as response:
        expected = response.read(250).decode("ascii").split()[0].lower()
    with tempfile.TemporaryDirectory(dir=parent, prefix="ffmpeg-") as temp:
        folder = Path(temp)
        archive = folder / "media.zip"
        fetch(control, send, "Baixando FFmpeg e FFprobe…", FF_ARCHIVE, archive, expected, 300*1024*1024)
        progress(send, "Conferindo FFmpeg e FFprobe…")
        names = ("ffmpeg.exe", "ffprobe.exe")
        with zipfile.ZipFile(archive) as package:
            for name in names:
                control.check()
                extract_binary(package, "/bin/" + name, folder / name)
        versions = check_media(control, folder)
        if len(versions) != 2 or versions["ffmpeg"] != versions["ffprobe"]:
            raise RuntimeError("A nova versão não passou na verificação.")
        control.check()
        previous = []
        installed = []
        try:
            for name in names:
                path = parent / name
                if path.exists():
                    path.rename(folder / (name + ".old"))
                    previous.append(name)
                (folder / name).rename(path)
                installed.append(name)
        except OSError:
            for name in installed:
                (parent / name).unlink(missing_ok=True)
            for name in previous:
                (folder / (name + ".old")).replace(parent / name)
            raise
    return versions
