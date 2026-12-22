from pathlib import Path
import os


BASE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BASE_DIR.parent
SAMPLE_DATA_DIR = REPO_ROOT / "sample_data"
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "patent_sar.sqlite3"
ARTIFACT_DIR = DATA_DIR / "artifacts"
MODEL_CHECKPOINT_DIR = DATA_DIR / "model_checkpoints"
DESIGN_ARTIFACT_DIR = DATA_DIR / "design_artifacts"

ASKCOS_API_BASE_URL = os.getenv("ASKCOS_API_BASE_URL", "").rstrip("/")
ASKCOS_TREE_SEARCH_ENDPOINT = os.getenv("ASKCOS_TREE_SEARCH_ENDPOINT", "/api/tree-search/mcts/call-sync-without-token")
ASKCOS_TIMEOUT_SECONDS = float(os.getenv("ASKCOS_TIMEOUT_SECONDS", "25"))


def ensure_runtime_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    DESIGN_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
