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
            InlineKeyboardButton(text="🧾 Чеки", callback_data=f"fin_rcp:{year}:{month}:0"),
            InlineKeyboardButton(text="📤 Экспорт CSV", callback_data=f"fin_csv:{year}:{month}")
        ],
        [InlineKeyboardButton(text="🚪 Выйти", callback_data="fin_exit")],
    ])


def kb_receipts(year: int, month: int, page: int, has_next: bool) -> InlineKeyboardMarkup:
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"fin_rcp:{year}:{month}:{page - 1}"))
    if has_next:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"fin_rcp:{year}:{month}:{page + 1}"))

    rows = []
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="◀️ К статистике", callback_data=f"fin:{year}:{month}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)