# Test 2 live: Binance USDT-M Futures (Demo)

Dieses Modul führt die **1h-Dip-Long-Strategie** aus dem Backtest (`test2_1h_dipminus6_buy`) auf der **Binance Futures Demo-REST-Instanz** aus. Symbolauswahl: **Top N nach `total_net_pnl_usdt`** aus `runs/test2_1h_dipminus6_buy/latest/symbol_stats.csv`, gefiltert auf der Ziel-Börse handelbare USDT-Perpetuals.

## Voraussetzungen

- Python 3.11+ empfohlen
- `pip install -r requirements.txt`
- API-Keys aus dem **Binance Demo Trading** / Futures-Demo (siehe [Binance USD-M Futures General Info](https://developers.binance.com/docs/derivatives/usds-margined-futures/general-info), REST-Testnet-Base-URL dort dokumentiert)

Beim Start lädt `LiveTradingConfig.from_environment()` automatisch eine Datei **`.env` im Projektroot** (falls `python-dotenv` installiert ist). Vorlage: [`.env.example`](.env.example).

**Schnelltest (ohne Endlos-Loop):** im Projektroot `python -m live.smoke_demo` — prüft Ping und ob die Keys für die Demo-REST signiert erreichbar sind.

## Umgebungsvariablen

| Variable | Beschreibung |
|----------|----------------|
| `BINANCE_FUTURES_BASE_URL` | Standard: `https://demo-fapi.binance.com` |
| `BINANCE_FUTURES_TESTNET_API_KEY` | API-Key |
| `BINANCE_FUTURES_TESTNET_API_SECRET` | Secret |
| `LIVE_DRY_RUN` | `1` = nur Signale loggen, keine Orders (Default `1`) |
| `LIVE_SYMBOL_STATS_PATH` | Optional: Pfad zu `symbol_stats.csv` |
| `LIVE_TOP_N` | Anzahl Symbole (Default `5`) |
| `LIVE_POLL_INTERVAL_SEC` | Poll-Intervall (Default `20`) |
| `LIVE_STATE_PATH` | JSON-State (Default `live/state.json`) |
| `LIVE_LEVERAGE`, `LIVE_INITIAL_MARGIN_USDT`, `LIVE_DIP_THRESHOLD`, `LIVE_TARGET_PRICE_CHANGE_PCT` | Strategie-/Risiko-Parameter |

Lege Secrets in `.env` ab (Datei ist in `.gitignore`) oder exportiere sie in der Shell. Ohne `pip install` von `python-dotenv` wird `.env` nicht geladen.

## Start

Im Projektroot:

```bash
python -m live.run_testnet
```

Zum echten Order-Routing auf der Demo-Instanz:

```bash
set LIVE_DRY_RUN=0
python -m live.run_testnet
```

(PowerShell: `$env:LIVE_DRY_RUN="0"`)

## Hinweise

- Demo/Testnet-Märkte können von Mainnet abweichen; nicht jedes Backtest-Symbol ist dort gelistet — der Code nimmt die **nächstplatzierten** Symbole aus der CSV, die auf der gewählten Base-URL handelbar sind.
- Take-Profit: `TAKE_PROFIT_MARKET` mit `closePosition`, Auslösung über **Mark Price** (`workingType=MARK_PRICE`).
- Liquidation läuft über die Börse; optionaler Hard-Stop nach Backtest-Formel ist **nicht** implementiert.
