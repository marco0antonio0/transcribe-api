from fastapi import FastAPI, UploadFile, File, HTTPException, Security
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security.api_key import APIKeyHeader
from pydantic import BaseModel
import tempfile
import os
import uvicorn
import base64
import binascii
import re
import json
from model import model
import logging
import traceback

MIME_SUFFIX = {
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/flac": ".flac",
    "audio/ogg": ".ogg",
    "audio/webm": ".webm",
    "audio/mp4": ".m4a",
}
TRANSCRIBE_KWARGS = {
    "language": "pt",
    "task": "transcribe",
    "temperature": 0,
    "condition_on_previous_text": False,
}


class AudioBase64Request(BaseModel):
    audio_base64: str
    mime_type: str | None = None
    filename: str | None = None


def _write_temp_audio(data: bytes, filename: str | None, mime_type: str | None) -> str:
    _, ext = os.path.splitext(filename or "")
    base_mime = (mime_type or "").split(";", 1)[0].strip()
    suffix = ext if ext else MIME_SUFFIX.get(base_mime, ".audio")
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp:
        temp.write(data)
        return temp.name

API_KEY = os.getenv("API_KEY", "").strip()
API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)


def _require_api_key(api_key: str | None = Security(API_KEY_HEADER)) -> str:
    if not API_KEY:
        return ""
    if not api_key or api_key != API_KEY:
        raise HTTPException(status_code=401, detail="API key inválida")
    return api_key


app = FastAPI(
    title="Minha API de Transcrição Local",
    description="API local para transcrição de áudio.",
)

cors_origins_env = os.getenv("CORS_ALLOW_ORIGINS", "*").strip()
cors_origins = [origin.strip() for origin in cors_origins_env.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
async def health():
    return {"status": "ok"}

@app.post("/transcrever", dependencies=[Security(_require_api_key)])
async def transcrever_audio(file: UploadFile = File(...)):
    if not file.content_type.startswith("audio/"):
        raise HTTPException(status_code=400, detail="Arquivo inválido")

    try:
        # Salva o áudio temporariamente
        temp_path = _write_temp_audio(
            await file.read(),
            file.filename,
            file.content_type,
        )

        # Transcreve localmente
        resultado = model.transcribe(temp_path, **TRANSCRIBE_KWARGS)

        # Remove o arquivo
        os.remove(temp_path)

        return {
            "texto": resultado["text"]
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/transcrever_base64", dependencies=[Security(_require_api_key)])
async def transcrever_audio_base64(payload: AudioBase64Request):
    try:
        audio_b64 = payload.audio_base64.strip()
        # Handle cases where a JSON string was sent inside audio_base64 by mistake.
        if audio_b64.startswith("{"):
            try:
                inner = json.loads(audio_b64)
                audio_b64 = str(inner.get("audio_base64", "")).strip()
                payload.mime_type = inner.get("mime_type", payload.mime_type)
                payload.filename = inner.get("filename", payload.filename)
            except json.JSONDecodeError:
                pass
        if audio_b64.startswith("data:"):
            _, audio_b64 = audio_b64.split(",", 1)

        try:
            # Accept base64 with whitespace/newlines or missing padding.
            audio_b64 = re.sub(r"\s+", "", audio_b64)
            audio_b64 += "=" * (-len(audio_b64) % 4)
            audio_bytes = base64.b64decode(audio_b64)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Base64 inválido") from exc

        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Áudio vazio")

        temp_path = _write_temp_audio(
            audio_bytes,
            payload.filename,
            payload.mime_type,
        )

        try:
            resultado = model.transcribe(temp_path, **TRANSCRIBE_KWARGS)
            return {"texto": resultado["text"]}
        finally:
            os.remove(temp_path)
    except HTTPException:
        raise
    except Exception as e:
        logging.error("Erro ao transcrever base64: %s", e)
        logging.debug(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    reload_env = os.getenv("UVICORN_RELOAD", "").strip().lower()
    reload_enabled = reload_env in {"1", "true", "yes"}
    uvicorn.run("main:app", host="0.0.0.0", port=8022, reload=reload_enabled)
