# Binance Futures Testnet Trading Bot

Production-ready Python CLI for placing Binance USDT-M Futures Testnet orders with strict validation, structured logging, and safe dry-run behavior.

## Features

- MARKET orders
- LIMIT orders
- BUY and SELL support
- Input validation
- Environment variable support
- Structured logging
- Binance API exception handling
- Network error handling
- Colored CLI output
- STOP_MARKET order support

## Project Structure

```text
trading_bot/
├── bot/
│   ├── __init__.py
│   ├── client.py
│   ├── orders.py
│   ├── validators.py
│   └── logging_config.py
├── logs/
│   └── trading.log
├── cli.py
├── .env.example
├── requirements.txt
├── README.md
└── .gitignore
```

## Requirements

- Python 3.11+
- Binance Futures Testnet API key and secret

## Setup

1. Create and activate a virtual environment.
2. Install dependencies.
3. Copy `.env.example` to `.env` and fill in your testnet credentials.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Environment Variables

The application reads the following variables:

- `BINANCE_API_KEY`
- `BINANCE_API_SECRET`
- `BINANCE_FUTURES_TESTNET` defaults to `true`
- `BINANCE_LOG_LEVEL`
- `BINANCE_LOG_FILE`
- `BINANCE_REQUEST_TIMEOUT_SECONDS`
- `BINANCE_RECV_WINDOW_MS`

## Usage

Show help:

```bash
python cli.py --help
```

Check connectivity:

```bash
python cli.py healthcheck
```

Preview an order without sending it:

```bash
python cli.py place-order --symbol BTCUSDT --side BUY --order-type MARKET --quantity 0.001
```

Submit a live testnet order:

```bash
python cli.py place-order --execute --symbol BTCUSDT --side SELL --order-type LIMIT --quantity 0.001 --price 90000
```

Submit a stop market order:

```bash
python cli.py place-order --execute --symbol BTCUSDT --side BUY --order-type STOP_MARKET --quantity 0.001 --stop-price 85000
```

## Logging

The bot writes structured JSON logs to `logs/trading.log` and human-readable output to the console.

Sample log lines are included in `logs/trading.log` to show the expected format.

## Safety Notes

- The application is pinned to Binance Futures Testnet.
- Live order submission requires `--execute`.
- Local validation runs before any live submission.

## Notes on Binance Testnet

This project uses the USDT-M Futures Testnet endpoint and validates symbols against exchange metadata before live execution.

## Troubleshooting APIError -2015

If you encounter `APIError(code=-2015): Invalid API-key, IP, or permissions for action`, follow this checklist:

### 1. Verify Your API Key

- Ensure you have **Binance Futures Testnet** API credentials, not Spot testnet keys.
- Go to [Binance Futures Testnet Manager](https://testnet.binancefuture.com/) to create or verify keys.
- Keys must be created specifically for **Futures Testnet**, not the Spot testnet.

### 2. Check .env Configuration

```bash
# Incorrect: Spot testnet keys
BINANCE_API_KEY=your_spot_testnet_key
BINANCE_API_SECRET=your_spot_testnet_secret

# Correct: Futures testnet keys
BINANCE_API_KEY=your_futures_testnet_key
BINANCE_API_SECRET=your_futures_testnet_secret
```

- Copy `.env.example` to `.env`.
- Replace placeholders with **Futures Testnet** credentials, not Spot testnet.

### 3. Verify API Permissions

- Log in to [Binance Futures Testnet Manager](https://testnet.binancefuture.com/).
- Ensure the API key has **Futures permission** enabled.
- Verify **IP whitelist** does not block your current IP, or set it to 0.0.0.0/0 for testing.

### 4. Verify Endpoint Configuration

```bash
# Display the endpoint configuration:
python cli.py debug-config

# You should see:
# Futures Base URL: https://testnet.binancefuture.com/fapi
# Testnet Mode Enabled: True
```

- If `Futures Base URL` is incorrect, the credentials are valid but the endpoint is wrong.
- This should **always** be `https://testnet.binancefuture.com/fapi`.

### 5. Test Connectivity First

```bash
# Verify connectivity to the Binance Futures Testnet:
python cli.py healthcheck
```

- If healthcheck succeeds but orders fail, your credentials are not Futures-enabled.
- Healthcheck does **not** require authentication; it only verifies the testnet endpoint is reachable.

### 6. Verify .env is Being Loaded

```bash
# Copy .env.example to .env:
copy .env.example .env

# Edit .env with your credentials:
# BINANCE_API_KEY=your_futures_testnet_api_key
# BINANCE_API_SECRET=your_futures_testnet_api_secret

# Verify the application sees your credentials:
python cli.py debug-config
```

- `API Key Configured: True` means the key is loaded from the environment.
- `API Key Configured: False` means the key is missing or empty; check `.env` for typos.

### Summary

| Scenario | Root Cause | Solution |
|----------|-----------|----------|
| `-2015` error on order placement | Spot testnet keys used for Futures | Create Futures Testnet API keys at Binance Futures Testnet Manager |
| Healthcheck succeeds, order fails | API key lacks Futures permission | Enable Futures permission for the API key in Binance settings |
| IP whitelist error | IP blocked by API key settings | Set IP whitelist to 0.0.0.0/0 or add your IP |
| Connection refused | Testnet endpoint misconfigured | Verify with `debug-config`; should be `https://testnet.binancefuture.com/fapi` |
| Keys not found | `.env` not configured | Create `.env` from `.env.example` and add your credentials |
