"""Configuration and rotating logging for the Windows auto-login agent."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlparse

from agent import APP_NAME

DEFAULT_PORTAL_URL = "http://192.168.176.1:8090"


def default_data_dir() -> Path:
    """Return the per-user AppData Local directory for agent config and logs."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
    return base / APP_NAME


def normalize_portal_base_url(url: str) -> str:
    """Normalize a portal URL (including /httpclient.html) to scheme://host[:port]."""
    cleaned = url.strip()
    if not cleaned:
        return DEFAULT_PORTAL_URL
    if "://" not in cleaned:
        cleaned = f"http://{cleaned}"
    parsed = urlparse(cleaned)
    scheme = parsed.scheme or "http"
    netloc = parsed.netloc or parsed.path.split("/")[0]
    return f"{scheme}://{netloc}".rstrip("/")


def portal_host_port(base_url: str) -> tuple[str, int]:
    """Extract (host, port) from a portal URL."""
    normalized = normalize_portal_base_url(base_url)
    parsed = urlparse(normalized)
    host = parsed.hostname or "192.168.176.1"
    if parsed.port is not None:
        return host, parsed.port
    return host, 443 if parsed.scheme == "https" else 80


@dataclass
class AppConfig:
    """Non-secret configuration persisted in AppData Local."""

    portal_base_url: str = DEFAULT_PORTAL_URL
    target_ssids: list[str] = field(default_factory=list)
    check_interval_sec: int = 30
    keepalive_interval_sec: int = 120
    verify_tls: bool = True
    auto_login_enabled: bool = True
    product_type: str = "0"

    def normalized(self) -> AppConfig:
        """Return a copy with normalized URL and safe interval bounds."""
        return AppConfig(
            portal_base_url=normalize_portal_base_url(self.portal_base_url),
            target_ssids=[s.strip() for s in self.target_ssids if s.strip()],
            check_interval_sec=max(10, int(self.check_interval_sec)),
            keepalive_interval_sec=max(30, int(self.keepalive_interval_sec)),
            verify_tls=bool(self.verify_tls),
            auto_login_enabled=bool(self.auto_login_enabled),
            product_type=str(self.product_type or "0"),
        )


class ConfigStore:
    """Load and persist AppConfig JSON files safely."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or default_data_dir()
        self.config_path = self.data_dir / "config.json"
        self.log_dir = self.data_dir / "logs"

    def load(self) -> AppConfig:
        """Load config from disk, returning defaults if missing or malformed."""
        if not self.config_path.exists():
            return AppConfig().normalized()
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppConfig().normalized()
            cfg = AppConfig(
                portal_base_url=str(raw.get("portal_base_url", DEFAULT_PORTAL_URL)),
                target_ssids=list(raw.get("target_ssids", [])),
                check_interval_sec=int(raw.get("check_interval_sec", 30)),
                keepalive_interval_sec=int(raw.get("keepalive_interval_sec", 120)),
                verify_tls=bool(raw.get("verify_tls", True)),
                auto_login_enabled=bool(raw.get("auto_login_enabled", True)),
                product_type=str(raw.get("product_type", "0")),
            )
            return cfg.normalized()
        except (OSError, ValueError, TypeError):
            return AppConfig().normalized()

    def save(self, config: AppConfig) -> AppConfig:
        """Persist normalized config atomically to disk."""
        clean = config.normalized()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = self.config_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(asdict(clean), indent=2), encoding="utf-8")
        tmp_path.replace(self.config_path)
        return clean


def configure_logging(log_dir: Path | None = None, level: int = logging.INFO) -> logging.Logger:
    """Configure rotating file logging without duplicating handlers."""
    target_dir = log_dir or (default_data_dir() / "logs")
    target_dir.mkdir(parents=True, exist_ok=True)
    log_file = target_dir / "agent.log"

    logger = logging.getLogger(APP_NAME)
    logger.setLevel(level)
    if not logger.handlers:
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=512 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    return logger
