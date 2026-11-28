from datetime import datetime
import aiosqlite

from aiogram import Router, F
from aiogram.types import (
    CallbackQuery, Message, LabeledPrice, PreCheckoutQuery,
    InlineKeyboardMarkup, InlineKeyboardButton
)

from config import DB_PATH
from db import get_active_contest, ensure_entry, add_tickets, log_event
from services.achievements import unlock


router = Router()

PACKS = {
    "pack_10": {"tickets": 10, "stars": 50},
    "pack_50": {"tickets": 50, "stars": 200},
}


@router.callback_query(F.data == "buy_tickets")
async def buy_menu(call: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="10 билетов — 50 ⭐", callback_data="buy_pack_10")],
        [InlineKeyboardButton(text="50 билетов — 200 ⭐", callback_data="buy_pack_50")],
    ])
    await call.message.answer("Выбери пакет:", reply_markup=kb)
    await call.answer()


@router.callback_query(F.data.startswith("buy_pack_"))
async def buy_pack(call: CallbackQuery, bot):
    key = call.data.replace("buy_", "")
    if key not in PACKS:
        return
    pack = PACKS[key]
    contest = await get_active_contest()
    if not contest:
        await call.answer("Нет активного конкурса.", show_alert=True)
        return
    payload = f"{call.from_user.id}:{key}:{contest[0]}:{int(datetime.utcnow().timestamp())}"
    await bot.send_invoice(
        chat_id=call.from_user.id,
        title=f"{pack['tickets']} билетов",
        description=f"Билеты в конкурс «{contest[1]}»",
        payload=payload,
        currency="XTR",
        prices=[LabeledPrice(label="Билеты", amount=pack["stars"])],
        provider_token="",
    )
    await call.answer()


@router.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    await q.answer(ok=True)


@router.message(F.successful_payment)
async def on_paid(message: Message, bot):
    payload = message.successful_payment.invoice_payload
    try:
        uid, key, cid, _ = payload.split(":")
        uid, cid = int(uid), int(cid)
        pack = PACKS[key]
    except Exception:
        return

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT 1 FROM purchases WHERE payload = ?", (payload,))
        if await cur.fetchone():
            return
        await db.execute(
            "INSERT INTO purchases (user_id, contest_id, tickets, stars, payload, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (uid, cid, pack["tickets"], pack["stars"], payload, datetime.utcnow().isoformat())
        )
        await db.commit()

    await ensure_entry(cid, uid)
    await add_tickets(cid, uid, pack["tickets"])
    await log_event(uid, "purchase", f"{pack['tickets']}t/{pack['stars']}stars")
    await unlock(bot, uid, "buyer")
    await message.answer(f"✅ Оплачено. +{pack['tickets']} билетов!")
