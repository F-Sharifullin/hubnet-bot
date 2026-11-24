from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

MONTHS_NOM = [
    "январь", "февраль", "март", "апрель", "май", "июнь",
    "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь",
]


def _shift(year: int, month: int, delta: int) -> tuple[int, int]:
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def kb_finance(year: int, month: int, is_current: bool) -> InlineKeyboardMarkup:
    py, pm = _shift(year, month, -1)
    nav = [InlineKeyboardButton(
        text=f"◀️ {MONTHS_NOM[pm - 1].capitalize()}",
        callback_data=f"fin:{py}:{pm}",
    )]
    if not is_current:
        ny, nm = _shift(year, month, 1)
        nav.append(InlineKeyboardButton(
            text=f"{MONTHS_NOM[nm - 1].capitalize()} ▶️",
            callback_data=f"fin:{ny}:{nm}",
        ))

    return InlineKeyboardMarkup(inline_keyboard=[
        nav,
        [
            InlineKeyboardButton(text="🧾 Чеки", callback_data="fin_rcp:0"),
            InlineKeyboardButton(text="📤 Экспорт CSV", callback_data=f"fin_csv:{year}:{month}")
        ],
        [InlineKeyboardButton(text="🚪 Выйти", callback_data="fin_exit")],
    ])


def kb_receipts(page: int, has_next: bool, items: list[tuple[int, str]]) -> InlineKeyboardMarkup:
    """items: список (payment_id, текст кнопки)."""
    rows = [
        [InlineKeyboardButton(text=label, callback_data=f"fin_one:{pid}:{page}")]
        for pid, label in items
    ]

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"fin_rcp:{page - 1}"))
    if has_next:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"fin_rcp:{page + 1}"))
    if nav:
        rows.append(nav)

    rows.append([InlineKeyboardButton(text="◀️ К статистике", callback_data="fin_back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kb_receipt_view(page: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ К чекам", callback_data=f"fin_rcp:{page}")]
    ])