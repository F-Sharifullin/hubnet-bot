import csv
import html
import io
import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from bot.app.database import (
    get_finance_stats,
    get_payments_for_export,
    get_payments_page,
)
from bot.app.database.payments import local_tz, now_local
from bot.app.handlers.admin.panel import is_admin
from bot.app.keyboards.admin import kb_finance, kb_receipts
from bot.app.keyboards.admin.finance import MONTHS_NOM

logger = logging.getLogger(__name__)
router = Router()

RECEIPTS_PAGE_SIZE = 10


def _money(value: int) -> str:
    return f"{int(value):,}".replace(",", " ") + " ₽"


def _clamp(year: int, month: int) -> tuple[int, int, bool]:
    """Не даём уйти в будущее. Возвращает (year, month, is_current)."""
    now = now_local()
    if (year, month) >= (now.year, now.month):
        return now.year, now.month, True
    return year, month, False


async def _render_finance(year: int, month: int):
    year, month, is_current = _clamp(year, month)
    s = await get_finance_stats(year, month)

    if is_current:
        revenue = (
            f"├ Сегодня: {_money(s['today_sum'])}\n"
            f"╰ За месяц: {_money(s['month_sum'])}"
        )
    else:
        revenue = f"╰ За месяц: {_money(s['month_sum'])}"

    text = (
        "<b>Финансовая статистика</b>\n\n"
        f"📅 Период: {MONTHS_NOM[month - 1]} {year}\n\n"
        "💰 <b>Выручка</b>\n"
        f"{revenue}\n\n"
        "💳 <b>Платежи</b>\n"
        f"├ Всего оплат: {s['payments_count']}\n"
        f"╰ Платящих пользователей: {s['payers']}"
    )
    return text, kb_finance(year, month, is_current)


async def _safe_edit(call: CallbackQuery, text: str, kb):
    try:
        await call.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e):
            raise


# ─── Вход: кнопка «💰 Финансы» ──────────────────────────────────────────────

@router.message(F.text == "💰 Финансы")
async def finance_open(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.delete()
    now = now_local()
    text, kb = await _render_finance(now.year, now.month)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


# ─── Переключение месяцев ───────────────────────────────────────────────────

@router.callback_query(F.data.regexp(r"^fin:\d{4}:\d{1,2}$"))
async def finance_month(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    _, y, m = call.data.split(":")
    text, kb = await _render_finance(int(y), int(m))
    await _safe_edit(call, text, kb)
    await call.answer()


@router.callback_query(F.data == "fin_exit")
async def finance_exit(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    await call.message.delete()
    await call.answer()


# ─── Чеки ───────────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("fin_rcp:"))
async def finance_receipts(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    _, y, m, p = call.data.split(":")
    year, month, page = int(y), int(m), int(p)

    rows, total = await get_payments_page(year, month, page, RECEIPTS_PAGE_SIZE)
    if not rows:
        await call.answer("⚠️ Платежей за этот период нет", show_alert=True)
        return

    lines = []
    for r in rows:
        dt = r["created"].astimezone(local_tz).strftime("%d.%m %H:%M")
        user = f"@{html.escape(r['username'])}" if r["username"] else f"<code>{r['telegram_id']}</code>"
        lines.append(f"▫️ {dt} — <b>{_money(r['amount'])}</b> — {user} — {html.escape(r['method'])}")

    shown_to = page * RECEIPTS_PAGE_SIZE + len(rows)
    text = (
        f"🧾 <b>Чеки — {MONTHS_NOM[month - 1]} {year}</b>\n"
        f"Показано {page * RECEIPTS_PAGE_SIZE + 1}–{shown_to} из {total}\n\n"
        + "\n".join(lines)
    )
    await _safe_edit(call, text, kb_receipts(year, month, page, shown_to < total))
    await call.answer()


# ─── Экспорт CSV ────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("fin_csv:"))
async def finance_csv(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    _, y, m = call.data.split(":")
    year, month = int(y), int(m)

    rows = await get_payments_for_export(year, month)
    if not rows:
        await call.answer("⚠️ Платежей за этот период нет", show_alert=True)
        return

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["id", "Дата", "Telegram ID", "Username", "Имя", "Сумма, ₽", "Способ"])
    for r in rows:
        writer.writerow([
            r["id"],
            r["created"].astimezone(local_tz).strftime("%d.%m.%Y %H:%M"),
            r["telegram_id"],
            r["username"] or "",
            r["name"] or "",
            r["amount"],
            r["method"],
        ])

    # utf-8-sig — чтобы Excel корректно открыл кириллицу
    data = buf.getvalue().encode("utf-8-sig")
    await call.answer()
    await call.message.answer_document(
        BufferedInputFile(data, filename=f"payments_{year}-{month:02d}.csv"),
        caption=f"📤 Платежи за {MONTHS_NOM[month - 1]} {year}: {len(rows)} шт.",
    )