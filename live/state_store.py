from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SymbolRuntimeState:
    """Pro-Symbol: Stundenwechsel-Tracking und letzte ClientOrderIds."""

    last_seen_current_open_ms: int | None = None
    last_signal_client_order_id: str | None = None
    last_tp_client_order_id: str | None = None


@dataclass
class BotState:
    symbols: dict[str, SymbolRuntimeState] = field(default_factory=dict)

    def get_symbol(self, symbol: str) -> SymbolRuntimeState:
        if symbol not in self.symbols:
            self.symbols[symbol] = SymbolRuntimeState()
        return self.symbols[symbol]

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> BotState:
        sym: dict[str, SymbolRuntimeState] = {}
        for k, v in (raw.get("symbols") or {}).items():
            sym[k] = SymbolRuntimeState(
                last_seen_current_open_ms=v.get("last_seen_current_open_ms"),
                last_signal_client_order_id=v.get("last_signal_client_order_id"),
                last_tp_client_order_id=v.get("last_tp_client_order_id"),
            )
        return cls(symbols=sym)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbols": {
                k: {kk: vv for kk, vv in asdict(v).items() if vv is not None}
                for k, v in self.symbols.items()
            }
        }

    @classmethod
    def load(cls, path: Path) -> BotState:
        if not path.exists():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls.from_dict(data)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
