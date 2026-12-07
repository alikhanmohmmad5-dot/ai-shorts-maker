import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")
EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "500"))
MAX_DURATION_SEC = int(os.getenv("MAX_DURATION_SEC", "3600"))
MAX_QUEUE = int(os.getenv("MAX_QUEUE", "3"))
JOB_TTL_SEC = int(os.getenv("JOB_TTL_SEC", "21600"))

MIN_CLIP, TARGET_CLIP, MAX_CLIP = 30.0, 38.0, 45.0
ALLOWED_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
