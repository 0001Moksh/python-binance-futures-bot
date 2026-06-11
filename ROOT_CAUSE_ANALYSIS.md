# Root Cause Analysis: APIError -2015 Authentication Failure

## Executive Summary

**Why healthcheck succeeds but authenticated order placement fails:**

The `healthcheck` command uses `futures_ping()`, which is an **unauthenticated endpoint**. It only verifies connectivity to the Binance Futures Testnet server and requires no API credentials.

The `place-order --execute` command uses `futures_create_order()`, which is an **authenticated endpoint**. It requires valid Binance Futures Testnet API credentials with Futures trading permissions.

The `-2015` error indicates that either:
1. The API key is not created for **Binance Futures Testnet** (e.g., Spot testnet keys used instead)
2. The API key lacks **Futures trading permissions**
3. The API key's **IP whitelist** blocks the client IP

## Detailed Analysis

### 1. Authentication vs. Unauthenticated Endpoints

#### Unauthenticated (works even without credentials):
- `futures_ping()` – confirms testnet is reachable
- `futures_exchange_info()` – fetches public market metadata
- `futures_time()` – retrieves server time

These endpoints do **NOT** require authentication. They succeed as long as the endpoint URL is correct and the network is reachable.

#### Authenticated (requires valid credentials):
- `futures_create_order()` – submits an order (requires signing)
- `futures_get_account()` – retrieves account details
- `futures_get_open_orders()` – lists user's orders

These endpoints **require** the request to be signed with the API key and secret. The Binance server validates:
1. API key exists and is valid
2. API key has the required permission for the operation
3. API key's IP whitelist includes the client IP
4. Request signature is cryptographically correct

### 2. The Python-Binance Library Behavior

In [bot/client.py](bot/client.py), the initialization is:

```python
self._client = Client(
    api_key=config.api_key,
    api_secret=config.api_secret,
    testnet=True,
    requests_params={"timeout": config.request_timeout_seconds},
)
self._client.FUTURES_URL = FUTURES_TESTNET_URL
```

**The `testnet=True` parameter only applies to Spot testnet**, not Futures testnet. The Futures endpoint URL is controlled by the `FUTURES_URL` attribute, which we explicitly set to `https://testnet.binancefuture.com/fapi`.

### 3. Code Path Comparison

#### Healthcheck path (unauthenticated):
```
healthcheck_command()
  ├─ BinanceFuturesClient(config)  [client created]
  └─ client.ping()
      └─ self._client.futures_ping()  [NO signature, NO auth check]
```

**Result:** Success (connectivity verified)

#### Place-order path (authenticated):
```
place_order_command(execute=True)
  ├─ BinanceFuturesClient(config)  [client created with API key/secret]
  ├─ service.place_order(request, dry_run=False)
  │   └─ self._client.raw_client.futures_create_order(**payload)
  │       ├─ _request_futures_api("post", "order", signed=True, ...)
  │       ├─ _request(method, uri, signed=True, ...)
  │       ├─ Sign request with HMAC-SHA256(api_secret, message)
  │       └─ Send POST request with X-MBX-APIKEY header
  │
  └─ Binance server validates:
      ├─ ✓ API key format is valid
      ├─ ✓ API key exists in database
      ├─ ✓ Request signature matches HMAC-SHA256(stored_secret, message)
      ├─ ? API key has Futures permission
      ├─ ? Client IP is in whitelist
      └─ → -2015 if any of the above fail
```

**Result:** Fails with `-2015` if credentials lack Futures permission or IP whitelist blocks client.

### 4. Why -2015 Occurs

**Binance API Error -2015** means:
> "Invalid API-key, IP, or permissions for action"

This is a catch-all for three distinct authentication/authorization failures:

| Condition | Cause |
|-----------|-------|
| `APIError(-2015)` | API key is for **Spot testnet**, not **Futures testnet** |
| `APIError(-2015)` | API key exists but **lacks Futures trading permission** |
| `APIError(-2015)` | API key has Futures permission but **client IP is not whitelisted** |

### 5. The Futures Testnet vs. Spot Testnet Distinction

Binance maintains **separate** testnet environments:

#### Spot Testnet
- URL: `https://testnet.binance.vision` (API), `https://testnet.binance.vision/api`
- Keys created at: https://testnet.binance.vision/

#### Futures Testnet (USDT-M)
- URL: `https://testnet.binancefuture.com/fapi`
- Keys created at: https://testnet.binancefuture.com/

**API keys are not interchangeable.** A Spot testnet key will not work for Futures testnet operations, even if the request is sent to the correct endpoint.

### 6. Log Evidence

From [logs/trading.log](logs/trading.log):

```json
{
  "timestamp":"2026-06-11T19:22:30+0530",
  "level":"ERROR",
  "logger":"trading_bot",
  "message":"Failed to submit Binance Futures order",
  "exception":"binance.exceptions.BinanceAPIException: APIError(code=-2015): Invalid API-key, IP, or permissions for action"
}
```

This log entry confirms:
1. The request reached the Binance Futures testnet server
2. The request was signed (or Binance would reject it as unsigned)
3. The API key was rejected with `-2015`

### 7. Solution

To fix the `-2015` error:

1. **Create Futures Testnet API keys** (not Spot testnet keys):
   - Go to https://testnet.binancefuture.com/
   - Log in or create an account
   - Generate API key in the Futures Testnet dashboard
   - Ensure the key has **Futures Trading** permission

2. **Configure .env correctly:**
   ```bash
   BINANCE_API_KEY=<futures_testnet_api_key>
   BINANCE_API_SECRET=<futures_testnet_api_secret>
   BINANCE_FUTURES_TESTNET=true
   ```

3. **Verify with debug-config:**
   ```bash
   python cli.py debug-config
   ```
   Confirm:
   - `API Key Configured: True`
   - `Testnet Mode Enabled: True`
   - `Futures Base URL: https://testnet.binancefuture.com/fapi`

4. **Test the order:**
   ```bash
   python cli.py place-order --execute --symbol BTCUSDT --side BUY --order-type MARKET --quantity 0.001
   ```

## Code Changes Made

### 1. Added DiagnosticInfo and debug-config Command
- New class `DiagnosticInfo` in [bot/client.py](bot/client.py) to safely expose configuration
- New methods `get_diagnostics()` and `log_diagnostics()` on `BinanceFuturesClient`
- New CLI command `debug-config` to display configuration without exposing secrets

### 2. Improved Error Handling
- New exception class `AuthenticationError` in [bot/orders.py](bot/orders.py)
- Specific handling for `-2015` errors with user-friendly message
- Separate exception handling for network errors

### 3. Enhanced Logging
- `client.log_diagnostics()` logs auth mode, testnet flag, and endpoint on client init
- `place_order()` logs endpoint URL and authentication status without exposing secrets
- Error logs include HTTP status code and Binance error code for debugging

### 4. Documentation
- Added "Troubleshooting APIError -2015" section to [README.md](README.md)
- Comprehensive checklist covering all common causes
- Summary table of scenarios and solutions

## Testing Recommendations

1. **Test with invalid keys:**
   ```bash
   BINANCE_API_KEY=invalid BINANCE_API_SECRET=invalid python cli.py place-order --execute --symbol BTCUSDT --side BUY --order-type MARKET --quantity 0.001
   ```
   Expected: `-2015` error with friendly message

2. **Test healthcheck (should work even with invalid keys):**
   ```bash
   python cli.py healthcheck
   ```
   Expected: Success (unauthenticated endpoint)

3. **Test debug-config:**
   ```bash
   python cli.py debug-config
   ```
   Expected: Configuration display, no secrets

4. **Test dry-run (should work without valid keys):**
   ```bash
   python cli.py place-order --symbol BTCUSDT --side BUY --order-type MARKET --quantity 0.001
   ```
   Expected: Success (local validation only, no authentication)

## Conclusion

The application is designed correctly. The `-2015` error is expected when using incorrect Futures Testnet API credentials. The new diagnostic tools (`debug-config` command and troubleshooting guide) help users quickly identify and resolve credential mismatches.
