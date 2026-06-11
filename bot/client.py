"""Binance Futures Testnet client wrapper."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from pathlib import Path
from typing import Any

from binance.client import Client
from binance.exceptions import BinanceAPIException, BinanceRequestException
from dotenv import load_dotenv
from requests.exceptions import RequestException

from . import __version__
from .validators import SymbolRules, normalize_symbol, symbol_rules_from_exchange

FUTURES_TESTNET_URL = "https://testnet.binancefuture.com/fapi"


class ConfigurationError(RuntimeError):
    """Raised when the trading bot is not configured correctly."""


@dataclass(frozen=True)
class DiagnosticInfo:
    """Safe diagnostic info (no secrets exposed)."""

    version: str
    api_key_present: bool
    api_secret_present: bool
    testnet_enabled: bool
    futures_url: str
    log_level: str
    recv_window_ms: int


@dataclass(frozen=True)
class TradingBotConfig:
    """Resolved runtime configuration for the trading bot."""

    api_key: str | None
    api_secret: str | None
    testnet: bool = True
    request_timeout_seconds: int = 10
    recv_window_ms: int = 5000
    log_level: str = "INFO"
    log_file: Path = Path("logs/trading.log")


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    raise ConfigurationError(f"Invalid boolean value: {value!r}")


def _parse_int(value: str | None, field_name: str, default: int) -> int:
    if value is None or value.strip() == "":
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ConfigurationError(f"{field_name} must be an integer.") from exc
    if parsed <= 0:
        raise ConfigurationError(f"{field_name} must be greater than zero.")
    return parsed


def load_config_from_env(*, require_credentials: bool = False) -> TradingBotConfig:
    """Load runtime settings from environment variables and .env files."""

    load_dotenv(override=False)
    api_key = os.getenv("BINANCE_API_KEY", "").strip() or None
    api_secret = os.getenv("BINANCE_API_SECRET", "").strip() or None
    testnet = _parse_bool(os.getenv("BINANCE_FUTURES_TESTNET"), default=True)
    if not testnet:
        raise ConfigurationError(
            "This application is pinned to Binance Futures Testnet. Set BINANCE_FUTURES_TESTNET=true."
        )

    if require_credentials and (not api_key or not api_secret):
        raise ConfigurationError(
            "BINANCE_API_KEY and BINANCE_API_SECRET are required for live order execution."
        )

    log_level = os.getenv("BINANCE_LOG_LEVEL", "INFO").strip().upper() or "INFO"
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ConfigurationError(
            "BINANCE_LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL."
        )
    log_file = Path(os.getenv("BINANCE_LOG_FILE", "logs/trading.log")).expanduser()
    request_timeout_seconds = _parse_int(
        os.getenv("BINANCE_REQUEST_TIMEOUT_SECONDS"),
        "BINANCE_REQUEST_TIMEOUT_SECONDS",
        default=10,
    )
    recv_window_ms = _parse_int(
        os.getenv("BINANCE_RECV_WINDOW_MS"),
        "BINANCE_RECV_WINDOW_MS",
        default=5000,
    )

    return TradingBotConfig(
        api_key=api_key,
        api_secret=api_secret,
        testnet=testnet,
        request_timeout_seconds=request_timeout_seconds,
        recv_window_ms=recv_window_ms,
        log_level=log_level,
        log_file=log_file,
    )


class BinanceFuturesClient:
    """Thin wrapper around python-binance for USDT-M futures testnet."""

    def __init__(self, config: TradingBotConfig) -> None:
        if not config.api_key or not config.api_secret:
            raise ConfigurationError(
                "API credentials are required to create a Binance client."
            )
        self._config = config
        self._client = Client(
            api_key=config.api_key,
            api_secret=config.api_secret,
            testnet=True,
            requests_params={"timeout": config.request_timeout_seconds},
        )
        self._client.FUTURES_URL = FUTURES_TESTNET_URL
        self._symbol_rules_cache: dict[str, SymbolRules] = {}
        self._logger = logging.getLogger(__name__)

    @property
    def raw_client(self) -> Client:
        """Expose the underlying client for advanced use cases."""

        return self._client

    @property
    def recv_window_ms(self) -> int:
        """Expose the configured receive window in milliseconds."""

        return self._config.recv_window_ms

    def get_diagnostics(self) -> DiagnosticInfo:
        """Return safe diagnostic info without exposing secrets."""

        return DiagnosticInfo(
            version=__version__,
            api_key_present=bool(self._config.api_key),
            api_secret_present=bool(self._config.api_secret),
            testnet_enabled=self._config.testnet,
            futures_url=self._client.FUTURES_URL,
            log_level=self._config.log_level,
            recv_window_ms=self._config.recv_window_ms,
        )

    def log_diagnostics(self) -> None:
        """Log diagnostic info for debugging authentication issues."""

        info = self.get_diagnostics()
        self._logger.info(
            "Binance Futures client initialized",
            extra={
                "version": info.version,
                "api_key_present": info.api_key_present,
                "api_secret_present": info.api_secret_present,
                "testnet": info.testnet_enabled,
                "futures_url": info.futures_url,
                "log_level": info.log_level,
            },
        )

    def ping(self) -> dict[str, Any]:
        """Verify connectivity to the Binance Futures testnet."""

        try:
            return self._client.futures_ping()
        except (BinanceAPIException, BinanceRequestException, RequestException) as exc:
            self._logger.error(
                "Failed to ping Binance Futures testnet",
                extra={"error_message": str(exc)},
            )
            raise RuntimeError("Unable to reach Binance Futures Testnet.") from exc

    def get_symbol_rules(self, symbol: str) -> SymbolRules:
        """Fetch and cache exchange rules for a futures symbol."""

        normalized_symbol = normalize_symbol(symbol)
        if normalized_symbol in self._symbol_rules_cache:
            return self._symbol_rules_cache[normalized_symbol]

        try:
            exchange_info = self._client.futures_exchange_info()
        except (BinanceAPIException, BinanceRequestException, RequestException) as exc:
            self._logger.error(
                "Failed to fetch futures exchange info",
                extra={"error_message": str(exc)},
            )
            raise RuntimeError("Unable to fetch Binance Futures exchange rules.") from exc

        symbols = exchange_info.get("symbols", [])
        for symbol_info in symbols:
            if symbol_info.get("symbol") == normalized_symbol:
                rules = symbol_rules_from_exchange(symbol_info)
                self._symbol_rules_cache[normalized_symbol] = rules
                return rules

        raise RuntimeError(f"Symbol {normalized_symbol} is not available on Binance Futures Testnet.")

    def close(self) -> None:
        """Close the underlying HTTP session."""

        session = getattr(self._client, "session", None)
        if session is not None:
            session.close()
