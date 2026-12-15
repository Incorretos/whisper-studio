import json
import subprocess
import shutil
from pathlib import Path
from .process import tool, HIDDEN
from .components import ensure_voice, worker_path
from .subtitles import ms_to_timestamp


def gpus():
    if not shutil.which("nvidia-smi"):
        return []
    p = subprocess.run(["nvidia-smi", "--query-gpu=index,name", "--format=csv,noheader"],
                       capture_output=True, text=True, creationflags=HIDDEN, timeout=8)
    return [s.replace(", ", ": ", 1) for s in p.stdout.splitlines() if ", " in s]


def transcribe(control, publish, source, model, task, device, language=""):
    python = ensure_voice(control, publish, device)
    publish("progress", ("Abrindo o Whisper…", -1))
    result = {}
    last = []

    def parse(line):
        try:
            data = json.loads(line)
        except ValueError:
            last[:] = [line[-200:]]
            return
        if not isinstance(data, dict):
            return
        if "status" in data:
            publish("progress", (data["status"], -1))
        else:
            result.update(data)

    code = control.run([python, "-I", "-u", worker_path(), source, model, task, device, Path(tool("ffmpeg")).parent] + ([language] if language else []), parse)
    if code or "text" not in result:
        raise RuntimeError(result.get("error") or "".join(last) or "O motor de voz parou. Tente um modelo menor.")
    return result


def export_text(path, text, segments):
    suffix = path.suffix.lower()
    if suffix in (".srt", ".vtt"):
        if not segments:
            raise ValueError("Não há marcações de tempo nesta transcrição.")
        vtt = suffix == ".vtt"
        parts = ["WEBVTT\n"] if vtt else []
        for i, seg in enumerate(segments, 1):
            span = " --> ".join(ms_to_timestamp(round(seg[key] * 1000)) for key in ("start", "end"))
            prefix = "" if vtt else f"{i}\n"
            parts.append(prefix + (span.replace(",", ".") if vtt else span) + "\n" + seg["text"].strip() + "\n")
        text = "\n".join(parts)
    path.write_text(text, encoding="utf-8")
