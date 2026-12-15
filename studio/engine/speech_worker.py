"""Whisper runs in a separate process. Only UTF-8 JSON passes over stdout."""
import json
import os
import sys
from pathlib import Path


def emit(**message):
    print(json.dumps(message, ensure_ascii=True), flush=True)


def run():
    import torch
    import whisper

    source, model_name, task, device, tools, *language = sys.argv[1:]
    os.environ["PATH"] = tools + os.pathsep + os.environ.get("PATH", "")
    if device.startswith("cuda") and not torch.cuda.is_available():
        emit(status="GPU indisponível. Usando CPU…")
        device = "cpu"

    def process(target):
        emit(status=f"Carregando {model_name} em {target.upper()}…")
        model = whisper.load_model(model_name, device=target)
        emit(status=f"Transcrevendo em {target.upper()}…")
        return model.transcribe(str(Path(source)), task=task, language=language[0] if language else None, fp16=target != "cpu", verbose=None)

    try:
        data = process(device)
    except RuntimeError:
        if device == "cpu":
            raise
        emit(status="A GPU não processou este modelo. Tentando com a CPU…")
        data = None
    if data is None:
        torch.cuda.empty_cache()
        data = process("cpu")
    emit(text=data["text"].strip(), segments=[
        {k: seg[k] for k in ("start", "end", "text")} for seg in data["segments"]
    ])


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        emit(error=str(exc) or "Não foi possível carregar o modelo.")
        sys.exit(1)
