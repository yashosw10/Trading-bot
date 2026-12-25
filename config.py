"""Application configuration loaded before modules consume environment values."""
import os
from pathlib import Path

from dotenv import load_dotenv

# Load the project-local file regardless of the caller's working directory.
load_dotenv(Path(__file__).resolve().with_name(".env"))


def required_secret(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Required environment variable {name} is missing. "
            "Set it in the process environment or project .env file."
        )
    return value
