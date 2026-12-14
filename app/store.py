"""本地配置存储：activationKey 只落在 var/config.json（0600），API 只回掩码。"""

from __future__ import annotations

import json
import os
import stat
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
VAR = ROOT / "var"
CONFIG_PATH = VAR / "config.json"
DEFAULT_HOST = "s1.diancha.vip"
DEFAULT_PORT = 17010
DEFAULT_SYMBOLS = ["600519", "300750", "000001"]


@dataclass
class LabConfig:
    activation_key: str = ""
    device_id: str = "alphaio-quote-lab"  # 仅示例，请勿用于正式生产环境
    symbols: list[str] = field(default_factory=lambda: list(DEFAULT_SYMBOLS))
    features: list[str] = field(default_factory=lambda: [
        "l2", "trans", "order", "fenshi", "fenshi_vol", "mf_range",
    ])
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT

    @classmethod
    def from_mapping(cls, raw: dict[str, Any]) -> "LabConfig":
        return cls(
            activation_key=str(raw.get("activation_key") or ""),
            device_id=str(raw.get("device_id") or "alphaio-quote-lab"),
            symbols=[str(s) for s in (raw.get("symbols") or DEFAULT_SYMBOLS)],
            features=[str(f) for f in (raw.get("features") or [])],
            host=str(raw.get("host") or DEFAULT_HOST),
            port=int(raw.get("port") or DEFAULT_PORT),
        )

    def masked(self) -> dict[str, Any]:
        key = self.activation_key
        return {
            "has_key": bool(key),
            "key_hint": f"****{key[-4:]}" if len(key) >= 4 else ("****" if key else ""),
            "device_id": self.device_id,
            "symbols": self.symbols,
            "features": self.features,
            "host": self.host,
            "port": self.port,
        }


def load_config(path: Path = CONFIG_PATH) -> LabConfig:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return LabConfig()
    return LabConfig.from_mapping(raw if isinstance(raw, dict) else {})


def save_config(config: LabConfig, path: Path = CONFIG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(asdict(config), ensure_ascii=False, indent=2).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".config-", dir=path.parent)
    try:
        os.write(fd, payload)
        os.fsync(fd)
        os.close(fd)
        os.chmod(tmp_name, stat.S_IRUSR | stat.S_IWUSR)
        os.replace(tmp_name, path)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
