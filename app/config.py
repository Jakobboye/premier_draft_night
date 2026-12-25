from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_path: Path
    fpl_base_url: str
    fpl_timeout_seconds: float

    @classmethod
    def from_environment(cls) -> "Settings":
        project_dir = Path(__file__).resolve().parent.parent
        data_dir = Path(os.environ.get("PREMIER_DRAFT_DATA_DIR", project_dir / "data"))
        database_path = Path(
            os.environ.get("PREMIER_DRAFT_DB_PATH", data_dir / "premier_draft.db")
        )
        return cls(
            database_path=database_path,
            fpl_base_url=os.environ.get(
                "PREMIER_DRAFT_FPL_BASE_URL",
                "https://fantasy.premierleague.com",
            ).rstrip("/"),
            fpl_timeout_seconds=float(
                os.environ.get("PREMIER_DRAFT_FPL_TIMEOUT_SECONDS", "20")
            ),
        )

