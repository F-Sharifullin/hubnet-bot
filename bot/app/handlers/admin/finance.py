import csv
import html
import io
import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from bot.app.database import (
    get_all_payments_page,
    get_finance_stats,
    get_payment,
    get_payments_for_export,
    get_payment_month_number
)
from bot.app.database.payments import local_tz, now_local
from bot.app.handlers.admin.panel import is_admin
from bot.app.keyboards.admin import kb_finance, kb_receipt_view, kb_receipts
from bot.app.keyboards.admin.finance import MONTHS_NOM

logger = logging.getLogger(__name__)
router = Router()

RECEIPTS_PAGE_SIZE = 8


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


@router.callback_query(F.data == "fin_back")
async def finance_back(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    now = now_local()
    text, kb = await _render_finance(now.year, now.month)
    await _safe_edit(call, text, kb)
    await call.answer()


@router.callback_query(F.data == "fin_exit")
async def finance_exit(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    await call.message.delete()
    await call.answer()


# ─── Чеки (за всё время) ────────────────────────────────────────────────────

@router.callback_query(F.data.regexp(r"^fin_rcp:\d+$"))
async def finance_receipts(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    page = int(call.data.split(":")[1])

    rows, total = await get_all_payments_page(page, RECEIPTS_PAGE_SIZE)
    if total == 0:
        await call.answer("⚠️ Чеков пока нет", show_alert=True)
        return

    text = (
        "🧾 <b>Чеки</b>\n\n"
        "Здесь находятся ваши чеки, внизу их можно посмотреть.\n\n"
        f"📊 Количество чеков: <b>{total}</b>"
    )

    items = []
    for r in rows:
        dt = r["created"].astimezone(local_tz).strftime("%d.%m %H:%M")
        items.append((r["id"], f"💰 {r['amount']} ₽ · {dt}"))

    has_next = (page + 1) * RECEIPTS_PAGE_SIZE < total
    await _safe_edit(call, text, kb_receipts(page, has_next, items))
    await call.answer()


@router.callback_query(F.data.startswith("fin_one:"))
async def finance_receipt_view(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    _, pid, p = call.data.split(":")

    r = await get_payment(int(pid))
    if not r:
        await call.answer("⚠️ Чек не найден", show_alert=True)
        return

    user_display = f"@{html.escape(r['username'])}" if r["username"] else "без username"
    name_display = html.escape(r["name"]) if r["name"] else "Без имени"
    dt = r["created"].astimezone(local_tz).strftime("%d.%m.%Y %H:%M")
    month_no = await get_payment_month_number(r["id"], r["created"])

    text = (
        f"🧾 <b>Чек №{month_no}</b>\n"
        "▫️▫️▫️▫️▫️▫️▫️▫️▫️▫️\n"
        f"💰  <b>{r['amount']} ₽</b>\n"
        f"🏦  {html.escape(r['method'])}\n\n"
        f"👤  {name_display}\n"
        f"🔗  {user_display}\n"
        f"🆔  <code>{r['telegram_id']}</code>\n"
        "▫️▫️▫️▫️▫️▫️▫️▫️▫️▫️\n"
        f"🕒  {dt}"
    )
    await _safe_edit(call, text, kb_receipt_view(int(p)))
    await call.answer()


# ─── Экспорт CSV (за выбранный месяц) ───────────────────────────────────────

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

    # utf-8-sig, чтобы Excel корректно открыл кириллицу
    data = buf.getvalue().encode("utf-8-sig")
    await call.answer()
    await call.message.answer_document(
        BufferedInputFile(data, filename=f"payments_{year}-{month:02d}.csv"),
        caption=f"📤 Платежи за {MONTHS_NOM[month - 1]} {year}: {len(rows)} шт.",
    )