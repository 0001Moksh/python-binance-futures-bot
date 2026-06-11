"""Order creation and submission helpers."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import logging
from typing import Any

from binance.exceptions import BinanceAPIException, BinanceRequestException
from requests.exceptions import RequestException

from .client import BinanceFuturesClient
from .validators import (
    ValidationError,
    validate_against_symbol_rules,
    validate_client_order_id,
    validate_limit_requirements,
    validate_positive_decimal,
    normalize_order_type,
    normalize_side,
    normalize_symbol,
    parse_decimal,
)


class AuthenticationError(RuntimeError):
    """Raised when Binance API authentication fails."""


@dataclass(frozen=True)
class OrderRequest:
    """A normalized order request accepted by the order service."""

    symbol: str
    side: str
    order_type: str
    quantity: Decimal
    price: Decimal | None = None
    stop_price: Decimal | None = None
    time_in_force: str = "GTC"
    client_order_id: str | None = None


class OrderService:
    """Encapsulates validation, logging, and Binance order submission."""

    def __init__(self, client: BinanceFuturesClient | None, logger: logging.Logger | None = None) -> None:
        self._client = client
        self._logger = logger or logging.getLogger(__name__)

    def normalize_request(
        self,
        *,
        symbol: str,
        side: str,
        order_type: str,
        quantity: str,
        price: str | None = None,
        stop_price: str | None = None,
        time_in_force: str = "GTC",
        client_order_id: str | None = None,
    ) -> OrderRequest:
        """Convert raw CLI input into a validated order request."""

        normalized_symbol = normalize_symbol(symbol)
        normalized_side = normalize_side(side)
        normalized_order_type = normalize_order_type(order_type)
        normalized_quantity = validate_positive_decimal(
            parse_decimal(quantity, "quantity"),
            "quantity",
        )
        normalized_price = None if price is None else validate_positive_decimal(
            parse_decimal(price, "price"),
            "price",
        )
        normalized_stop_price = None if stop_price is None else validate_positive_decimal(
            parse_decimal(stop_price, "stop_price"),
            "stop_price",
        )

        validate_limit_requirements(normalized_order_type, normalized_price)
        normalized_client_order_id = validate_client_order_id(client_order_id)

        normalized_time_in_force = time_in_force.strip().upper() or "GTC"
        if normalized_order_type == "LIMIT" and normalized_time_in_force != "GTC":
            raise ValidationError("LIMIT orders default to GTC time-in-force.")

        return OrderRequest(
            symbol=normalized_symbol,
            side=normalized_side,
            order_type=normalized_order_type,
            quantity=normalized_quantity,
            price=normalized_price,
            stop_price=normalized_stop_price,
            time_in_force=normalized_time_in_force,
            client_order_id=normalized_client_order_id,
        )

    def _validate_against_exchange(self, request: OrderRequest) -> None:
        if self._client is None:
            raise ValidationError("A Binance client is required for live order execution.")
        rules = self._client.get_symbol_rules(request.symbol)
        validate_against_symbol_rules(
            quantity=request.quantity,
            price=request.price,
            stop_price=request.stop_price,
            order_type=request.order_type,
            rules=rules,
        )

    def _build_payload(self, request: OrderRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "symbol": request.symbol,
            "side": request.side,
            "type": request.order_type,
            "quantity": f"{request.quantity:f}",
            "recvWindow": self._client.recv_window_ms if self._client else 5000,
        }
        if request.price is not None:
            payload["price"] = f"{request.price:f}"
        if request.stop_price is not None:
            payload["stopPrice"] = f"{request.stop_price:f}"
        if request.order_type == "LIMIT":
            payload["timeInForce"] = request.time_in_force
        if request.client_order_id is not None:
            payload["newClientOrderId"] = request.client_order_id
        if request.order_type == "STOP_MARKET":
            payload["workingType"] = "CONTRACT_PRICE"
        return payload

    def place_order(self, request: OrderRequest, *, dry_run: bool = False) -> dict[str, Any]:
        """Place an order or return the payload when dry-running."""

        self._logger.info(
            "Order request validated",
            extra={
                "symbol": request.symbol,
                "side": request.side,
                "order_type": request.order_type,
                "quantity": str(request.quantity),
                "price": str(request.price) if request.price is not None else None,
                "stop_price": str(request.stop_price) if request.stop_price is not None else None,
                "dry_run": dry_run,
            },
        )

        if dry_run:
            payload = self._build_payload(request)
            self._logger.info(
                "Dry-run order payload prepared",
                extra={"symbol": request.symbol, "order_type": request.order_type, "dry_run": True},
            )
            return {"dry_run": True, "payload": payload}

        self._validate_against_exchange(request)
        payload = self._build_payload(request)

        try:
            assert self._client is not None
            response = self._client.raw_client.futures_create_order(**payload)
        except BinanceAPIException as exc:
            if exc.status_code == 401 or exc.code == -2015:
                self._logger.error(
                    "Binance Futures authentication failed (code -2015)",
                    extra={
                        "symbol": request.symbol,
                        "side": request.side,
                        "order_type": request.order_type,
                        "status_code": exc.status_code,
                        "error_code": exc.code,
                        "error_message": str(exc),
                    },
                )
                raise AuthenticationError(
                    "Authentication failed. Check Futures Testnet API key, API secret, permissions, and endpoint configuration."
                ) from exc
            self._logger.error(
                "Failed to submit Binance Futures order",
                extra={
                    "symbol": request.symbol,
                    "side": request.side,
                    "order_type": request.order_type,
                    "error_message": str(exc),
                },
            )
            raise RuntimeError("Binance rejected the futures order request.") from exc
        except (BinanceRequestException, RequestException) as exc:
            self._logger.error(
                "Network error during Binance Futures order submission",
                extra={
                    "symbol": request.symbol,
                    "side": request.side,
                    "order_type": request.order_type,
                    "error_message": str(exc),
                },
            )
            raise RuntimeError("Network error. Check your connection and Binance Futures Testnet availability.") from exc

        self._logger.info(
            "Order submitted successfully",
            extra={
                "symbol": request.symbol,
                "side": request.side,
                "order_type": request.order_type,
                "order_id": response.get("orderId"),
                "client_order_id": response.get("clientOrderId"),
            },
        )
        return response
