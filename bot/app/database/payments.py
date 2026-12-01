import logging
from datetime import datetime

import pytz

from bot.app.database.connection import get_connection

logger = logging.getLogger(__name__)

local_tz = pytz.timezone("Asia/Yekaterinburg")


def now_local() -> datetime:
    return datetime.now(local_tz)


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    """Границы месяца [start, end) в локальной таймзоне."""
    start = local_tz.localize(datetime(year, month, 1))
    ny, nm = (year + 1, 1) if month == 12 else (year, month + 1)
    end = local_tz.localize(datetime(ny, nm, 1))
    return start, end


async def add_payment(telegram_id: int, amount: int, method: str) -> None:
    """Записывает платёж в историю (для финансовой статистики)."""
    try:
        async with get_connection() as conn:
            await conn.execute(
                "INSERT INTO payments (telegram_id, amount, method) VALUES ($1, $2, $3)",
                telegram_id, amount, method,
            )
    except Exception:
        logger.exception("Не удалось записать платёж user=%s amount=%s", telegram_id, amount)


async def get_finance_stats(year: int, month: int) -> dict:
    start, end = month_bounds(year, month)
    today_start = now_local().replace(hour=0, minute=0, second=0, microsecond=0)

    async with get_connection() as conn:
        row = await conn.fetchrow(
            """
            SELECT COALESCE(SUM(amount), 0)        AS month_sum,
                   COUNT(*)                        AS payments_count,
                   COUNT(DISTINCT telegram_id)     AS payers
            FROM payments
            WHERE created >= $1 AND created < $2
            """,
            start, end,
        )
        today_sum = await conn.fetchval(
            "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE created >= $1",
            today_start,
        )
    return {**dict(row), "today_sum": today_sum}


async def get_payments_page(year: int, month: int, page: int, page_size: int):
    """Возвращает (rows, total) — чеки за месяц, новые сверху."""
    start, end = month_bounds(year, month)
    async with get_connection() as conn:
        total = await conn.fetchval(
            "SELECT COUNT(*) FROM payments WHERE created >= $1 AND created < $2",
            start, end,
        )
        rows = await conn.fetch(
            """
            SELECT p.id, p.telegram_id, p.amount, p.method, p.created, u.username
            FROM payments p
            LEFT JOIN users u ON u.telegram_id = p.telegram_id
            WHERE p.created >= $1 AND p.created < $2
            ORDER BY p.created DESC
            LIMIT $3 OFFSET $4
            """,
            start, end, page_size, page * page_size,
        )
    return rows, total


async def get_payments_for_export(year: int, month: int):
    start, end = month_bounds(year, month)
    async with get_connection() as conn:
        return await conn.fetch(
            """
            SELECT p.id, p.created, p.telegram_id, u.username, u.name, p.amount, p.method
            FROM payments p
            LEFT JOIN users u ON u.telegram_id = p.telegram_id
            WHERE p.created >= $1 AND p.created < $2
            ORDER BY p.created
            """,
            start, end,
        )


async def get_all_payments_page(page: int, page_size: int):
    """Все чеки за всё время (новые сверху). Возвращает (rows, total)."""
    async with get_connection() as conn:
        total = await conn.fetchval("SELECT COUNT(*) FROM payments")
        rows = await conn.fetch(
            """
            SELECT id, amount, created
            FROM payments
            ORDER BY created DESC
            LIMIT $1 OFFSET $2
            """,
            page_size, page * page_size,
        )
    return rows, total


async def get_payment(payment_id: int):
    async with get_connection() as conn:
        return await conn.fetchrow(
            """
            SELECT p.id, p.telegram_id, p.amount, p.method, p.created,
                   u.username, u.name
            FROM payments p
            LEFT JOIN users u ON u.telegram_id = p.telegram_id
            WHERE p.id = $1
            """,
            payment_id,
        )


async def get_payment_month_number(payment_id: int, created: datetime) -> int:
    """Порядковый номер чека внутри его месяца (1, 2, 3...)."""
    created = created.astimezone(local_tz)
    start, end = month_bounds(created.year, created.month)
    async with get_connection() as conn:
        return await conn.fetchval(
            """
            SELECT COUNT(*)
            FROM payments
            WHERE created >= $1 AND created < $2 AND id <= $3
            """,
            start, end, payment_id,
        )