import os
import shutil
import threading
import subprocess
from pathlib import Path

import psutil

from .library import ROOT, RESOURCES, DATA

HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def tool(name):
    exe = name + ".exe"
    directories = [RESOURCES, ROOT, ROOT / "Artefatos" / "ferramentas"]
    if name in ("yt-dlp", "ffmpeg", "ffprobe"):
        directories.insert(0, DATA / "ferramentas")
    for folder in directories:
        if (folder / exe).is_file():
            return str(folder / exe)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"{exe} não encontrado. Confira a pasta da instalação.")


class Cancelled(Exception):
    pass


class Control:
    def __init__(self):
        self.cancelled = threading.Event()
        self.paused = threading.Event()
        self.proc = None
        self._suspended = []

    def cancel(self):
        self.cancelled.set()
        self.paused.clear()

    def check(self):
        while self.paused.is_set():
            self.cancelled.wait(0.15)
        if self.cancelled.is_set():
            raise Cancelled()

    def _watch(self, proc, done):
        # Only touch the child tree created by this operation.
        while not done.wait(.12):
            try:
                if self.cancelled.is_set():
                    for child in reversed(proc.children(recursive=True)):
                        try:
                            child.kill()
                        except psutil.Error:
                            pass
                    proc.kill()
                    return
                if self.paused.is_set() and not self._suspended:
                    for item in [proc] + proc.children(recursive=True):
                        item.suspend()
                        self._suspended.append(item)
                elif not self.paused.is_set() and self._suspended:
                    for item in reversed(self._suspended):
                        try:
                            item.resume()
                        except psutil.Error:
                            pass
                    self._suspended.clear()
            except psutil.Error:
                if proc.poll() is not None:
                    return

    def run(self, args, consume, env=None):
        self.check()
        done = threading.Event()
        with psutil.Popen([str(a) for a in args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                          creationflags=HIDDEN, env=env) as proc:
            self.proc = proc
            watcher = threading.Thread(target=self._watch, args=(proc, done), daemon=True)
            watcher.start()
            try:
                for line in proc.stdout:
                    if not self.cancelled.is_set():
                        consume(line.strip())
                result = proc.wait()
            except Exception:
                self.cancel()
                proc.wait()
                raise
            finally:
                done.set()
                watcher.join()
                self._suspended.clear()
                self.proc = None
            self.check()
            return result
