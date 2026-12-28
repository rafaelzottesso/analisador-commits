"""Limites e parâmetros ajustáveis do analisador."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

CLONE_TIMEOUT_SECONDS = 60
PIPELINE_TIMEOUT_SECONDS = 90
MAX_REPO_SIZE_MB = 200
MAX_COMMITS = 5000
TOP_FILES = 15
SHORT_MESSAGE_CHARS = 10
HUGE_COMMIT_LINES = 500
REPEATED_MESSAGE_MIN = 3
# Fração da parte igualitária (100% / nº de autores) abaixo da qual há aviso.
PARTICIPATION_FAIR_SHARE_RATIO = 0.5
LAST_WINDOW_HOURS = 24
LAST_WINDOW_RUSH_THRESHOLD_PCT = 40.0
COMMIT_SIZE_BUCKET_EDGES = [10, 50, 200, 500]
GRID_MAX_AUTHORS = 15
GRID_MAX_COLUMNS = 62
RECENT_ACTIVITY_SHORT_DAYS = 7
RECENT_ACTIVITY_LONG_DAYS = 30
RECENT_ACTIVITY_MAX_MESSAGES = 5
RECENT_ACTIVITY_MAX_AUTHORS = 30

# gettempdir() em vez de /tmp fixo: os testes e o dev local no Windows
# precisam do diretório temporário do SO; no Cloud Run continua sendo /tmp.
TEMP_BASE_DIR = Path(
    os.environ.get("COMMIT_ANALYZER_TMP", Path(tempfile.gettempdir()) / "commit_analyzer")
)
GITHUB_API_TOKEN = os.environ.get("GITHUB_TOKEN")
GITHUB_API_TIMEOUT_SECONDS = 10


def participation_threshold_pct(n_authors: int) -> float:
    """Limiar de baixa participação: metade do que caberia a cada autor."""
    if n_authors <= 0:
        return 0.0
    return 100.0 / n_authors * PARTICIPATION_FAIR_SHARE_RATIO
