from pathlib import Path
import os


BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "patent_sar.sqlite3"
ARTIFACT_DIR = DATA_DIR / "artifacts"
MODEL_CHECKPOINT_DIR = DATA_DIR / "model_checkpoints"
DESIGN_ARTIFACT_DIR = DATA_DIR / "design_artifacts"
SYNTHEMOL_GENERATION_DIR = DATA_DIR / "synthemol_generations"
CYCLIZER_GENERATION_DIR = DATA_DIR / "cyclizer_generations"

ASKCOS_API_BASE_URL = os.getenv("ASKCOS_API_BASE_URL", "").rstrip("/")
ASKCOS_TREE_SEARCH_ENDPOINT = os.getenv("ASKCOS_TREE_SEARCH_ENDPOINT", "/api/tree-search/mcts/call-sync-without-token")
ASKCOS_TIMEOUT_SECONDS = float(os.getenv("ASKCOS_TIMEOUT_SECONDS", "25"))

SYNTHEMOL_MODE = os.getenv("SYNTHEMOL_MODE", "auto").strip().lower()
SYNTHEMOL_COMMAND = os.getenv("SYNTHEMOL_COMMAND", "synthemol")
SYNTHEMOL_SCORE_MODEL_PATHS = os.getenv("SYNTHEMOL_SCORE_MODEL_PATHS", "")
SYNTHEMOL_SCORE_TYPES = os.getenv("SYNTHEMOL_SCORE_TYPES", "chemprop")
SYNTHEMOL_CHEMICAL_SPACES = os.getenv("SYNTHEMOL_CHEMICAL_SPACES", "real wuxi")
SYNTHEMOL_BUILDING_BLOCKS_SCORE_COLUMNS = os.getenv("SYNTHEMOL_BUILDING_BLOCKS_SCORE_COLUMNS", "")
SYNTHEMOL_SEARCH_TYPE = os.getenv("SYNTHEMOL_SEARCH_TYPE", "rl")
SYNTHEMOL_RL_MODEL_TYPE = os.getenv("SYNTHEMOL_RL_MODEL_TYPE", "chemprop")
SYNTHEMOL_RL_MODEL_PATHS = os.getenv("SYNTHEMOL_RL_MODEL_PATHS", "")
SYNTHEMOL_RL_MODEL_FINGERPRINT_TYPE = os.getenv("SYNTHEMOL_RL_MODEL_FINGERPRINT_TYPE", "rdkit")
SYNTHEMOL_RL_PREDICTION_TYPES = os.getenv("SYNTHEMOL_RL_PREDICTION_TYPES", "regression")
SYNTHEMOL_N_ROLLOUT = int(os.getenv("SYNTHEMOL_N_ROLLOUT", "10000"))
SYNTHEMOL_TIMEOUT_SECONDS = float(os.getenv("SYNTHEMOL_TIMEOUT_SECONDS", "180"))

CYCLIZER_MODE = os.getenv("CYCLIZER_MODE", "auto").strip().lower()
CYCLIZER_COMMAND = os.getenv("CYCLIZER_COMMAND", "cyclizer")
CYCLIZER_EXTRA_ARGS = os.getenv("CYCLIZER_EXTRA_ARGS", "")
CYCLIZER_TIMEOUT_SECONDS = float(os.getenv("CYCLIZER_TIMEOUT_SECONDS", "180"))
CYCLIZER_PROJECT_DIR = Path(
    os.getenv(
        "CYCLIZER_PROJECT_DIR",
        str(Path.home() / "Documents" / "cyclizer"),
    )
)
CYCLIZER_SCRIPTS = os.getenv(
    "CYCLIZER_SCRIPTS",
    "cyclize.py bioisosteres.py fragment_replace.py rotatable_fragment_swap.py rotatable_middle_replace.py decorator.py",
)
CYCLIZER_MAX_SOURCE_MOLECULES = int(os.getenv("CYCLIZER_MAX_SOURCE_MOLECULES", "24"))


def ensure_runtime_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    DESIGN_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    SYNTHEMOL_GENERATION_DIR.mkdir(parents=True, exist_ok=True)
    CYCLIZER_GENERATION_DIR.mkdir(parents=True, exist_ok=True)
