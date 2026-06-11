"""Validation helpers for Binance Futures orders."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Mapping

ALLOWED_SIDES = {"BUY", "SELL"}
ALLOWED_ORDER_TYPES = {"MARKET", "LIMIT", "STOP_MARKET"}
CLIENT_ORDER_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,36}$")
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{1,20}$")


class ValidationError(ValueError):
    """Raised when a user-provided trading parameter is invalid."""


@dataclass(frozen=True)
class SymbolRules:
    """Exchange rules used to validate order sizing and pricing."""

    symbol: str
    quantity_step: Decimal | None = None
    min_quantity: Decimal | None = None
    max_quantity: Decimal | None = None
    price_tick: Decimal | None = None
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    min_notional: Decimal | None = None


def normalize_symbol(symbol: str) -> str:
    """Normalize and validate a futures symbol."""

    normalized = symbol.strip().upper()
    if not normalized:
        raise ValidationError("Symbol is required.")
    if not SYMBOL_PATTERN.fullmatch(normalized):
        raise ValidationError(
            "Symbol must contain only uppercase letters and digits, for example BTCUSDT."
        )
    return normalized


def normalize_side(side: str) -> str:
    """Normalize and validate an order side."""

    normalized = side.strip().upper()
    if normalized not in ALLOWED_SIDES:
        raise ValidationError("Side must be BUY or SELL.")
    return normalized


def normalize_order_type(order_type: str) -> str:
    """Normalize and validate an order type."""

    normalized = order_type.strip().upper()
    if normalized not in ALLOWED_ORDER_TYPES:
        raise ValidationError(
            "Order type must be MARKET, LIMIT, or STOP_MARKET."
        )
    return normalized


def parse_decimal(value: Any, field_name: str) -> Decimal:
    """Parse a decimal from user input with explicit error messages."""

    try:
        decimal_value = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError) as exc:
        raise ValidationError(f"{field_name} must be a valid number.") from exc

    if not decimal_value.is_finite():
        raise ValidationError(f"{field_name} must be a finite number.")
    return decimal_value


def validate_positive_decimal(value: Decimal, field_name: str) -> Decimal:
    """Ensure a decimal is strictly positive."""

    if value <= 0:
        raise ValidationError(f"{field_name} must be greater than 0.")
    return value


def validate_client_order_id(client_order_id: str | None) -> str | None:
    """Validate an optional client order ID."""

    if client_order_id is None:
        return None
    normalized = client_order_id.strip()
    if not CLIENT_ORDER_ID_PATTERN.fullmatch(normalized):
        raise ValidationError(
            "Client order ID must be 1 to 36 characters and use letters, digits, ., _, :, or -."
        )
    return normalized


def validate_limit_requirements(order_type: str, price: Decimal | None) -> None:
    """Validate order-type-specific required fields."""

    if order_type == "LIMIT" and price is None:
        raise ValidationError("LIMIT orders require a price.")
    if order_type == "STOP_MARKET" and price is not None:
        raise ValidationError("STOP_MARKET orders do not use a limit price.")
    if order_type == "MARKET" and price is not None:
        raise ValidationError("MARKET orders do not use a price.")


def _extract_filter(symbol_info: Mapping[str, Any], filter_type: str) -> Mapping[str, Any] | None:
    filters = symbol_info.get("filters", [])
    for filter_data in filters:
        if filter_data.get("filterType") == filter_type:
            return filter_data
    return None


def symbol_rules_from_exchange(symbol_info: Mapping[str, Any]) -> SymbolRules:
    """Build symbol rules from Binance futures exchange metadata."""

    symbol = normalize_symbol(str(symbol_info.get("symbol", "")))
    lot_size = _extract_filter(symbol_info, "LOT_SIZE") or {}
    price_filter = _extract_filter(symbol_info, "PRICE_FILTER") or {}
    min_notional_filter = _extract_filter(symbol_info, "MIN_NOTIONAL") or _extract_filter(
        symbol_info, "NOTIONAL"
    ) or {}

    return SymbolRules(
        symbol=symbol,
        quantity_step=_to_optional_decimal(lot_size.get("stepSize")),
        min_quantity=_to_optional_decimal(lot_size.get("minQty")),
        max_quantity=_to_optional_decimal(lot_size.get("maxQty")),
        price_tick=_to_optional_decimal(price_filter.get("tickSize")),
        min_price=_to_optional_decimal(price_filter.get("minPrice")),
        max_price=_to_optional_decimal(price_filter.get("maxPrice")),
        min_notional=_to_optional_decimal(
            min_notional_filter.get("notional")
            or min_notional_filter.get("minNotional")
        ),
    )


def _to_optional_decimal(value: Any) -> Decimal | None:
    if value in (None, "", 0, "0"):
        return None
    try:
        decimal_value = Decimal(str(value))
    except (InvalidOperation, AttributeError):
        return None
    return decimal_value if decimal_value.is_finite() else None


def _is_multiple_of(value: Decimal, step: Decimal) -> bool:
    if step <= 0:
        return False
    ratio = value / step
    return ratio == ratio.to_integral_value()


def validate_against_symbol_rules(
    *,
    quantity: Decimal,
    price: Decimal | None,
    stop_price: Decimal | None,
    order_type: str,
    rules: SymbolRules,
) -> None:
    """Validate an order against Binance exchange rules."""

    if rules.quantity_step is not None and not _is_multiple_of(quantity, rules.quantity_step):
        raise ValidationError(
            f"Quantity must be a multiple of {rules.quantity_step} for {rules.symbol}."
        )
    if rules.min_quantity is not None and quantity < rules.min_quantity:
        raise ValidationError(
            f"Quantity must be at least {rules.min_quantity} for {rules.symbol}."
        )
    if rules.max_quantity is not None and quantity > rules.max_quantity:
        raise ValidationError(
            f"Quantity must be at most {rules.max_quantity} for {rules.symbol}."
        )

    relevant_price = price if price is not None else stop_price
    if relevant_price is not None:
        if rules.price_tick is not None and not _is_multiple_of(relevant_price, rules.price_tick):
            raise ValidationError(
                f"Price must be a multiple of {rules.price_tick} for {rules.symbol}."
            )
        if rules.min_price is not None and relevant_price < rules.min_price:
            raise ValidationError(
                f"Price must be at least {rules.min_price} for {rules.symbol}."
            )
        if rules.max_price is not None and relevant_price > rules.max_price:
            raise ValidationError(
                f"Price must be at most {rules.max_price} for {rules.symbol}."
            )

    if rules.min_notional is not None and relevant_price is not None:
        notional = quantity * relevant_price
        if notional < rules.min_notional:
            raise ValidationError(
                f"Order notional must be at least {rules.min_notional} for {rules.symbol}."
            )

    if order_type == "STOP_MARKET" and stop_price is None:
        raise ValidationError("STOP_MARKET orders require a stop price.")
