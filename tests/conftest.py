"""Test environment. Set before app imports, since settings validate on import."""

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://app:app@localhost:5432/rental_property_test"
)
os.environ["SECRET_KEY"] = "test-access-secret-0123456789abcdef0123456789"
os.environ["REFRESH_SECRET_KEY"] = "test-refresh-secret-0123456789abcdef0123456"
os.environ.pop("CORS_ORIGINS", None)
