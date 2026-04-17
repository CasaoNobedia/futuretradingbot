from __future__ import annotations

from live.config import LiveTradingConfig
from live.runner import run_forever


def main() -> None:
    run_forever(LiveTradingConfig.from_environment())


if __name__ == "__main__":
    main()
