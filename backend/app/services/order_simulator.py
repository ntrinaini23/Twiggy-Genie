from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.models.enums import NEXT_SIMULATED_STATUS, OrderStatus
from app.models.order import Order
from app.services.orders import as_utc

logger = logging.getLogger(__name__)


def process_due_orders(
    db: Session,
    *,
    interval_seconds: float,
    now: datetime | None = None,
) -> int:
    """Advance all active orders whose elapsed time exceeds interval_seconds.

    Uses an atomic conditional UPDATE (WHERE id = :id AND status = :expected)
    to prevent duplicate or racing status transitions.
    """
    current_time = now or datetime.now(timezone.utc)
    active_statuses = [s.value for s in NEXT_SIMULATED_STATUS.keys()]

    orders = db.scalars(select(Order).where(Order.status.in_(active_statuses))).all()
    transitioned = 0

    for order in orders:
        elapsed = (current_time - as_utc(order.updated_at)).total_seconds()
        if elapsed < interval_seconds:
            continue
        current_status = OrderStatus(order.status)
        next_status = NEXT_SIMULATED_STATUS.get(current_status)
        if next_status is None:
            continue

        result = db.execute(
            update(Order)
            .where(Order.id == order.id, Order.status == current_status.value)
            .values(status=next_status.value, updated_at=current_time)
        )
        if result.rowcount == 1:
            transitioned += 1

    if transitioned:
        db.commit()
        db.expire_all()
    return transitioned


async def run_order_simulator_loop(
    session_factory: sessionmaker[Session],
    *,
    interval_seconds: float,
    poll_seconds: float | None = None,
) -> None:
    """Background asyncio task progressing orders through their lifecycle."""
    sleep_for = poll_seconds if poll_seconds is not None else max(0.5, min(2.0, interval_seconds / 2.0))
    logger.info(
        "Order status simulator started (interval=%ss, poll=%ss).",
        interval_seconds,
        sleep_for,
    )
    try:
        while True:
            try:
                with session_factory() as db:
                    moved = process_due_orders(db, interval_seconds=interval_seconds)
                    if moved:
                        logger.debug("Order simulator advanced %d order(s).", moved)
            except Exception:
                logger.exception("Error in order status simulator tick.")
            await asyncio.sleep(sleep_for)
    except asyncio.CancelledError:
        logger.info("Order status simulator stopped.")
        raise
