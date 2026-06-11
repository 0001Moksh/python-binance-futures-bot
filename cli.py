"""Command-line interface for the Binance Futures Testnet Trading Bot."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import logging

import click

from bot.client import BinanceFuturesClient, ConfigurationError, load_config_from_env
from bot.logging_config import configure_logging
from bot.orders import OrderService, AuthenticationError
from bot.validators import ValidationError


def _format_amount(value: Decimal | None) -> str:
    if value is None:
        return "-"
    return format(value.normalize(), "f").rstrip("0").rstrip(".") or "0"


def _print_result(result: dict[str, object], dry_run: bool) -> None:
    if dry_run:
        click.secho("Dry run completed. No order was submitted.", fg="yellow", bold=True)
        click.echo(click.style("Payload:", fg="cyan") + f" {result['payload']}")
        return

    click.secho("Order submitted successfully.", fg="green", bold=True)
    click.echo(click.style("Response:", fg="cyan") + f" {result}")


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "--log-level",
    default=None,
    envvar="BINANCE_LOG_LEVEL",
    help="Logging level (DEBUG, INFO, WARNING, ERROR).",
)
@click.option(
    "--log-file",
    default=None,
    type=click.Path(path_type=Path),
    envvar="BINANCE_LOG_FILE",
    help="Path to the structured log file.",
)
@click.pass_context
def cli(ctx: click.Context, log_level: str | None, log_file: Path | None) -> None:
    """Binance Futures Testnet Trading Bot."""

    config = load_config_from_env(require_credentials=False)
    resolved_log_level = (log_level or config.log_level).upper()
    resolved_log_file = log_file or config.log_file
    logger = configure_logging(level=resolved_log_level, log_file=resolved_log_file)
    ctx.ensure_object(dict)
    ctx.obj["config"] = config
    ctx.obj["logger"] = logger


@cli.command("healthcheck")
@click.pass_context
def healthcheck_command(ctx: click.Context) -> None:
    """Verify connectivity to Binance Futures Testnet."""

    config = ctx.obj["config"]
    logger: logging.Logger = ctx.obj["logger"]
    client: BinanceFuturesClient | None = None
    try:
        client = BinanceFuturesClient(config)
        client.log_diagnostics()
        response = client.ping()
    except (ConfigurationError, RuntimeError) as exc:
        logger.error("Healthcheck failed", extra={"error_message": str(exc)})
        raise click.ClickException(str(exc)) from exc
    finally:
        if client is not None:
            client.close()

    click.secho("Binance Futures Testnet is reachable.", fg="green", bold=True)
    click.echo(click.style("Ping response:", fg="cyan") + f" {response}")


@cli.command("debug-config")
@click.pass_context
def debug_config_command(ctx: click.Context) -> None:
    """Display diagnostic configuration without exposing secrets."""

    config = ctx.obj["config"]
    logger: logging.Logger = ctx.obj["logger"]
    client: BinanceFuturesClient | None = None
    try:
        client = BinanceFuturesClient(config)
        info = client.get_diagnostics()
    except (ConfigurationError, RuntimeError) as exc:
        logger.error("Debug config failed", extra={"error_message": str(exc)})
        raise click.ClickException(str(exc)) from exc
    finally:
        if client is not None:
            client.close()

    click.secho("Binance Futures Bot Configuration", fg="blue", bold=True)
    click.echo(click.style("Version:", fg="cyan") + f" {info.version}")
    click.echo(click.style("API Key Configured:", fg="cyan") + f" {info.api_key_present}")
    click.echo(click.style("API Secret Configured:", fg="cyan") + f" {info.api_secret_present}")
    click.echo(click.style("Testnet Mode Enabled:", fg="cyan") + f" {info.testnet_enabled}")
    click.echo(click.style("Futures Base URL:", fg="cyan") + f" {info.futures_url}")
    click.echo(click.style("Log Level:", fg="cyan") + f" {info.log_level}")
    click.echo(click.style("Receive Window (ms):", fg="cyan") + f" {info.recv_window_ms}")


@cli.command("place-order")
@click.option("--symbol", required=True, help="Futures symbol, for example BTCUSDT.")
@click.option("--side", required=True, type=click.Choice(["BUY", "SELL"], case_sensitive=False))
@click.option(
    "--order-type",
    required=True,
    type=click.Choice(["MARKET", "LIMIT", "STOP_MARKET"], case_sensitive=False),
)
@click.option("--quantity", required=True, help="Order quantity as a positive decimal number.")
@click.option("--price", default=None, help="Limit price for LIMIT orders.")
@click.option("--stop-price", default=None, help="Stop price for STOP_MARKET orders.")
@click.option("--client-order-id", default=None, help="Optional client order ID.")
@click.option(
    "--execute/--dry-run",
    default=False,
    show_default=True,
    help="Submit the order to Binance when enabled; otherwise only validate and preview.",
)
@click.pass_context
def place_order_command(
    ctx: click.Context,
    symbol: str,
    side: str,
    order_type: str,
    quantity: str,
    price: str | None,
    stop_price: str | None,
    client_order_id: str | None,
    execute: bool,
) -> None:
    """Validate and optionally submit a futures order."""

    config = ctx.obj["config"]
    logger: logging.Logger = ctx.obj["logger"]
    client: BinanceFuturesClient | None = None
    try:
        if execute:
            client = BinanceFuturesClient(config)
            client.log_diagnostics()
        service = OrderService(client, logger=logger)
        request = service.normalize_request(
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            price=price,
            stop_price=stop_price,
            client_order_id=client_order_id,
        )
        result = service.place_order(request, dry_run=not execute)
    except (ValidationError, ConfigurationError, RuntimeError, AuthenticationError) as exc:
        logger.error("Order processing failed", extra={"error_message": str(exc)})
        raise click.ClickException(str(exc)) from exc
    finally:
        if client is not None:
            client.close()

    click.secho(
        f"Validated {request.order_type} {request.side} order for {request.symbol}",
        fg="green" if execute else "yellow",
        bold=True,
    )
    click.echo(
        click.style("Quantity:", fg="cyan")
        + f" {_format_amount(request.quantity)} | "
        + click.style("Price:", fg="cyan")
        + f" {_format_amount(request.price)} | "
        + click.style("Stop:", fg="cyan")
        + f" {_format_amount(request.stop_price)}"
    )
    _print_result(result, dry_run=not execute)


def main() -> None:
    """Entrypoint used by ``python cli.py``."""

    cli(obj={})


if __name__ == "__main__":
    main()
