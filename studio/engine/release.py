"""Release checks are confined to this repository. Never execute links from media metadata."""
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
import zipfile

from .components import fetch, progress
from .library import ROOT
from .process import HIDDEN

VERSION = "2.0.0"
REPO = "Incorretos/whisper-studio"
ASSET = "Whisper-Studio-win64.zip"
EXE = "Whisper Studio.exe"
MAX_BYTES = 1024 * 1024 * 1024


def release_asset(data):
    tag = data.get("tag_name", "")
    if data.get("prerelease") or data.get("draft") or not re.fullmatch(r"v?\d+\.\d+\.\d+", tag):
        return None
    ver = tag.removeprefix("v")
    if tuple(map(int, ver.split("."))) <= tuple(map(int, VERSION.split("."))):
        return None
    expected = f"https://github.com/{REPO}/releases/download/{tag}/{ASSET}"
    for asset in data.get("assets", []):
        if asset.get("name") != ASSET:
            continue
        digest = asset.get("digest") or ""
        if (asset.get("browser_download_url") == expected and 0 < asset.get("size", 0) <= MAX_BYTES
                and re.fullmatch("sha256:[0-9a-f]{64}", digest)):
            return dict(version=ver, url=expected, sha=digest[7:])
    raise ValueError("A versão publicada ainda não tem um pacote Windows verificável.")


def latest():
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
         headers={"User-Agent": "Whisper-Studio/" + VERSION, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            if not response.url.startswith(f"https://api.github.com/repos/{REPO}/"):
                raise ValueError("Fonte de atualização inesperada.")
            return release_asset(json.loads(response.read(1024 * 1024)))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def unpack(control, package, stage):
    required = {EXE, "_internal/icon.ico", "_internal/voice/speech_worker.py", "_internal/python312.dll"}
    total = 0
    seen = set()
    with zipfile.ZipFile(package) as archive:
        for info in archive.infolist():
            control.check()
            name = info.filename
            parts = PurePosixPath(name).parts
            if (not parts or parts[0] != "Whisper Studio" or "\\" in name or ":" in name
                    or any(p in (".", "..") or p.endswith((" ", ".")) for p in parts)):
                raise ValueError("Caminho inválido no pacote de atualização.")
            if info.is_dir():
                continue
            rel = "/".join(parts[1:])
            total += info.file_size
            if (not (rel == EXE or rel.startswith("_internal/")) or rel.casefold() in seen
                    or total > 2 * MAX_BYTES or len(seen) > 5000):
                raise ValueError("Conteúdo inesperado na atualização.")
            target = stage / rel
            if not target.resolve().is_relative_to(stage.resolve()) or target.is_reserved():
                raise ValueError("Nome de arquivo inválido.")
            target.parent.mkdir(parents=True, exist_ok=True)
            seen.add(rel.casefold())
            with archive.open(info) as src, target.open("xb") as out:
                while chunk := src.read(512 * 1024):
                    control.check()
                    out.write(chunk)
            required.discard(rel)
    with (stage / EXE).open("rb") as binary:
        valid = binary.read(2) == b"MZ"
    if required or not valid:
        raise ValueError("Pacote incompleto ou incompatível.")


def prepare(control, send, asset, root=ROOT):
    if root.name != "Whisper Studio" or root.is_symlink() or root.is_junction():
        raise OSError("Mantenha o aplicativo na pasta original Whisper Studio.")
    if set(p.name for p in root.iterdir()) != {EXE, "_internal"}:
        raise OSError("Guarde seus outros arquivos fora da pasta do programa antes de atualizar.")
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".ws-check-") as tmp:
        package = Path(tmp) / "release.zip"
        fetch(control, send, "Baixando Whisper Studio", asset["url"], package, asset["sha"], MAX_BYTES)
        progress(send, "Verificando os arquivos…")
        stage = Path(tmp) / "validated"
        unpack(control, package, stage)
        control.check()
        dest = root.parent / (".ws-ready-" + uuid.uuid4().hex)
        stage.rename(dest)
        return dest


# Paths are arguments in the environment, never interpolated in shell source.
INSTALL = r"""
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath($env:WS_ROOT)
$ready = [IO.Path]::GetFullPath($env:WS_READY)
$parent = Split-Path -Parent $root
$backup = Join-Path $parent ('Whisper Studio-backup-' + [guid]::NewGuid().ToString('N'))
if ((Split-Path -Leaf $root) -ne 'Whisper Studio' -or
    (Split-Path -Parent $ready) -ne $parent -or
    (Split-Path -Leaf $ready) -notmatch '^\.ws-ready-[a-f0-9]{32}$' -or
    (Split-Path -Parent $backup) -ne $parent) { throw 'Destino inválido' }
foreach ($dir in @($ready,$root)) {
    if ((Get-Item -LiteralPath $dir).Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Pasta redirecionada'}
    if (-not (Test-Path -LiteralPath (Join-Path $dir 'Whisper Studio.exe') -PathType Leaf)) {throw 'Pacote incompleto'}
}
$old = Get-Process -Id ([int]$env:WS_PID) -ErrorAction SilentlyContinue
if ($old -and -not $old.WaitForExit(90000)) { throw 'Aplicativo em uso' }
try {
    Move-Item -LiteralPath $root -Destination $backup
    try {
        Move-Item -LiteralPath $ready -Destination $root
    } catch {
        Move-Item -LiteralPath $backup -Destination $root
        throw
    }
} finally {
    Start-Process -FilePath (Join-Path $root 'Whisper Studio.exe') -WorkingDirectory $root -WindowStyle Normal
}
"""


def install(stage):
    if not getattr(sys, "frozen", False):
        raise ValueError("Instalação disponível na versão executável.")
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = dict(os.environ, WS_ROOT=str(ROOT), WS_READY=str(stage), WS_PID=str(os.getpid()),
               PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([powershell, "-NoProfile", "-NonInteractive", "-Command", INSTALL],
                     env=env, creationflags=HIDDEN, cwd=ROOT.parent, close_fds=True)
