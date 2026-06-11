from __future__ import annotations

import io
import json
import logging
from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

import click
from click.testing import CliRunner

import cli as cli_module
from bot.client import TradingBotConfig
from bot.logging_config import JsonFormatter
from bot.orders import AuthenticationError, OrderRequest, OrderService
from bot.validators import SymbolRules


class FakeBinanceAPIException(Exception):
    def __init__(self, message: str = "APIError(code=-2015): Invalid API-key, IP, or permissions for action") -> None:
        super().__init__(message)
        self.status_code = 401
        self.code = -2015


class FakeRawClient:
    def futures_create_order(self, **payload: object) -> dict[str, object]:
        raise FakeBinanceAPIException()


class FakeBinanceFuturesClient:
    def __init__(self, config: TradingBotConfig) -> None:
        self._config = config
        self.raw_client = FakeRawClient()

    @property
    def recv_window_ms(self) -> int:
        return self._config.recv_window_ms

    def log_diagnostics(self) -> None:
        return None

    def get_symbol_rules(self, symbol: str) -> SymbolRules:
        return SymbolRules(symbol=symbol)

    def close(self) -> None:
        return None


class LoggingRegressionTests(TestCase):
    def _build_logger(self) -> tuple[logging.Logger, io.StringIO]:
        stream = io.StringIO()
        logger = logging.getLogger("test.logging.regression")
        logger.handlers.clear()
        logger.setLevel(logging.INFO)
        logger.propagate = False

        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        return logger, stream

    def test_authentication_error_logs_safely_without_reserved_message_field(self) -> None:
        logger, stream = self._build_logger()
        config = TradingBotConfig(api_key="key", api_secret="secret")
        client = FakeBinanceFuturesClient(config)
        service = OrderService(client, logger=logger)
        request = OrderRequest(
            symbol="BTCUSDT",
            side="BUY",
            order_type="MARKET",
            quantity=Decimal("0.001"),
        )

        with patch("bot.orders.BinanceAPIException", FakeBinanceAPIException):
            with self.assertRaises(AuthenticationError) as context:
                service.place_order(request, dry_run=False)

        self.assertIn("Authentication failed.", str(context.exception))
        log_lines = [line for line in stream.getvalue().splitlines() if line.strip()]
        self.assertTrue(log_lines)

        event = json.loads(log_lines[-1])
        self.assertEqual(event["message"], "Binance Futures authentication failed (code -2015)")
        self.assertEqual(
            event["error_message"],
            "APIError(code=-2015): Invalid API-key, IP, or permissions for action",
        )

    def test_cli_exits_cleanly_on_authentication_failure(self) -> None:
        runner = CliRunner()

        with patch.object(cli_module, "BinanceFuturesClient", FakeBinanceFuturesClient):
            with patch("bot.orders.BinanceAPIException", FakeBinanceAPIException):
                result = runner.invoke(
                    cli_module.cli,
                    [
                        "place-order",
                        "--symbol",
                        "BTCUSDT",
                        "--side",
                        "BUY",
                        "--order-type",
                        "MARKET",
                        "--quantity",
                        "0.001",
                        "--execute",
                    ],
                    env={
                        "BINANCE_FUTURES_TESTNET": "true",
                        "BINANCE_API_KEY": "placeholder",
                        "BINANCE_API_SECRET": "placeholder",
                    },
                )

        self.assertNotEqual(result.exit_code, 0)
                self.assertIsInstance(result.exception, SystemExit)
        self.assertNotIn("Traceback", result.output)
