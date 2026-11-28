from datetime import datetime, timedelta
import aiosqlite

from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
)

from config import (
    DB_PATH, TICKET_REWARD_JOIN, TICKET_REWARD_BOOST
)
from db import (
    get_active_contest, ensure_entry, add_tickets, log_event
)
from services.subscriptions import check_all_subscriptions
from services.referrals import process_new_user
from services.achievements import (
    unlock, check_referral_milestones, check_top3, get_user_achievements,
    ACHIEVEMENTS
)
from services.ab import ab_assign, ab_track, AB_TEXTS


router = Router()


def sub_kb(missing):
    rows = [[InlineKeyboardButton(text=f"📢 {t}", url=u)] for t, u in missing]
    rows.append([InlineKeyboardButton(text="✅ Я подписался", callback_data="check_sub")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def main_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎟 Участвовать", callback_data="join")],
        [InlineKeyboardButton(text="🎁 Ежедневный бонус", callback_data="daily")],
        [InlineKeyboardButton(text="👥 Реферальная ссылка", callback_data="ref_link")],
        [InlineKeyboardButton(text="🚀 Я забустил", callback_data="boost")],
        [InlineKeyboardButton(text="🏆 Мои билеты", callback_data="my_tickets")],
        [InlineKeyboardButton(text="👤 Профиль", callback_data="profile")],
        [InlineKeyboardButton(text="⭐ Купить билеты", callback_data="buy_tickets")],
    ])


@router.message(CommandStart())
async def start(message: Message, bot):
    args = message.text.split()
    referrer_id = None
    if len(args) > 1 and args[1].startswith("ref_"):
        try:
            referrer_id = int(args[1].replace("ref_", ""))
        except ValueError:
            pass

    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT 1 FROM users WHERE user_id = ?", (message.from_user.id,))
        exists = await cur.fetchone()
        if not exists:
            await db.execute(
                "INSERT INTO users (user_id, username, referrer_id) VALUES (?, ?, ?)",
                (message.from_user.id, message.from_user.username, referrer_id)
            )
            await db.commit()
            await log_event(message.from_user.id, "register", f"ref={referrer_id}")
            contest = await get_active_contest()
            if referrer_id:
                await process_new_user(bot, message.from_user.id, referrer_id, contest)
                await check_referral_milestones(bot, referrer_id)

    ok, missing = await check_all_subscriptions(bot, message.from_user.id)
    if not ok:
        await message.answer("Чтобы участвовать, подпишись на каналы:", reply_markup=sub_kb(missing))
        return

    contest = await get_active_contest()
    if not contest:
        await message.answer("Сейчас нет активного конкурса. Загляни позже!")
        return

    variant = await ab_assign(message.from_user.id, "welcome")
    welcome = AB_TEXTS["welcome"][variant]

    await message.answer(
        f"{welcome}\n\n"
        f"🎉 <b>{contest[1]}</b>\n"
        f"Приз: {contest[2]}\n"
        f"Дедлайн: {contest[3]}\n\n"
        f"• За друга +2 билета\n"
        f"• За буст +5 билетов\n"
        f"• Чем больше билетов — тем выше шанс!",
        parse_mode="HTML",
        reply_markup=main_kb()
    )


@router.callback_query(F.data == "check_sub")
async def check_sub(call: CallbackQuery, bot):
    ok, missing = await check_all_subscriptions(bot, call.from_user.id)
    if ok:
        await call.message.edit_text("Подписка подтверждена! Жми /start.")
    else:
        await call.answer("Ты ещё не подписался на все каналы 😕", show_alert=True)


@router.callback_query(F.data == "join")
async def join(call: CallbackQuery, bot):
    ok, missing = await check_all_subscriptions(bot, call.from_user.id)
    if not ok:
        await call.answer("Сначала подпишись на каналы!", show_alert=True)
        return
    contest = await get_active_contest()
    if not contest:
        await call.answer("Активного конкурса нет.", show_alert=True)
        return
    await ensure_entry(contest[0], call.from_user.id)
    await add_tickets(contest[0], call.from_user.id, TICKET_REWARD_JOIN)
    await log_event(call.from_user.id, "join")
    await ab_track(call.from_user.id, "welcome", "join")
    await check_top3(bot, contest[0], call.from_user.id)
    await call.answer(f"Ты в игре! +{TICKET_REWARD_JOIN} билет 🎟", show_alert=True)


@router.callback_query(F.data == "daily")
async def daily(call: CallbackQuery):
    contest = await get_active_contest()
    if not contest:
        await call.answer("Активного конкурса нет.", show_alert=True)
        return
    now = datetime.utcnow()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT last_claim FROM daily_claims WHERE user_id = ?", (call.from_user.id,))
        row = await cur.fetchone()
        if row:
            last = datetime.fromisoformat(row[0])
            if (now - last) < timedelta(hours=24):
                left = timedelta(hours=24) - (now - last)
                hours = left.seconds // 3600
                minutes = (left.seconds % 3600) // 60
                await call.answer(f"Приходи через {hours}ч {minutes}м ⏳", show_alert=True)
                return
        await db.execute(
            "INSERT INTO daily_claims (user_id, last_claim) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET last_claim = excluded.last_claim",
            (call.from_user.id, now.isoformat())
        )
        await db.commit()
    await ensure_entry(contest[0], call.from_user.id)
    await add_tickets(contest[0], call.from_user.id, 1)
    await call.answer("+1 билет за ежедневный вход! 🎁", show_alert=True)


@router.callback_query(F.data == "ref_link")
async def ref_link(call: CallbackQuery, bot):
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{call.from_user.id}"
    await call.message.answer(
        f"Твоя ссылка:\n<code>{link}</code>\n\nЗа каждого друга +2 билета.",
        parse_mode="HTML"
    )
    await call.answer()


@router.callback_query(F.data == "boost")
async def boost(call: CallbackQuery, bot):
    contest = await get_active_contest()
    if not contest:
        await call.answer("Активного конкурса нет.", show_alert=True)
        return
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT boosted FROM entries WHERE contest_id = ? AND user_id = ?",
            (contest[0], call.from_user.id)
        )
        row = await cur.fetchone()
        if row and row[0] == 1:
            await call.answer("Ты уже получал билеты за буст.", show_alert=True)
            return
        await db.execute(
            "INSERT INTO entries (contest_id, user_id, tickets, boosted) VALUES (?, ?, ?, 1) "
            "ON CONFLICT(contest_id, user_id) DO UPDATE SET tickets = tickets + ?, boosted = 1",
            (contest[0], call.from_user.id, TICKET_REWARD_BOOST, TICKET_REWARD_BOOST)
        )
        await db.commit()
    await log_event(call.from_user.id, "boost")
    await unlock(bot, call.from_user.id, "booster")
    await call.message.answer(f"Спасибо за буст! +{TICKET_REWARD_BOOST} билетов 🚀")
    await call.answer()


@router.callback_query(F.data == "my_tickets")
async def my_tickets(call: CallbackQuery):
    contest = await get_active_contest()
    if not contest:
        await call.answer("Активного конкурса нет.", show_alert=True)
        return
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT tickets FROM entries WHERE contest_id = ? AND user_id = ?",
            (contest[0], call.from_user.id)
        )
        row = await cur.fetchone()
        tickets = row[0] if row else 0
    await call.message.answer(f"У тебя {tickets} билет(ов) в конкурсе «{contest[1]}».")
    await call.answer()


@router.callback_query(F.data == "profile")
async def profile(call: CallbackQuery):
    contest = await get_active_contest()
    if not contest:
        await call.answer("Активного конкурса нет.", show_alert=True)
        return
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT tickets, boosted FROM entries WHERE contest_id = ? AND user_id = ?",
            (contest[0], call.from_user.id)
        )
        row = await cur.fetchone()
        tickets = row[0] if row else 0
        boosted = row[1] if row else 0

        cur = await db.execute("SELECT COUNT(*) FROM users WHERE referrer_id = ?", (call.from_user.id,))
        refs = (await cur.fetchone())[0]

        cur = await db.execute(
            "SELECT COUNT(*) FROM entries WHERE contest_id = ? AND tickets > ?",
            (contest[0], tickets)
        )
        above = (await cur.fetchone())[0]
        place = above + 1

    codes = await get_user_achievements(call.from_user.id)
    ach = "\n".join(f"• {ACHIEVEMENTS[c]}" for c in codes) or "пока нет"

    await call.message.answer(
        f"👤 <b>Профиль</b>\n"
        f"Билетов: <b>{tickets}</b>\n"
        f"Рефералов: <b>{refs}</b>\n"
        f"Буст: {'✅' if boosted else '❌'}\n"
        f"Место: <b>#{place}</b>\n\n"
        f"🏅 Достижения:\n{ach}",
        parse_mode="HTML"
    )
    await call.answer()


@router.message(Command("me"))
async def me(message: Message):
    # то же, что профиль, но командой
    contest = await get_active_contest()
    if not contest:
        await message.answer("Активного конкурса нет.")
        return
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT tickets, boosted FROM entries WHERE contest_id = ? AND user_id = ?",
            (contest[0], message.from_user.id)
        )
        row = await cur.fetchone()
        tickets = row[0] if row else 0
        boosted = row[1] if row else 0

        cur = await db.execute("SELECT COUNT(*) FROM users WHERE referrer_id = ?", (message.from_user.id,))
        refs = (await cur.fetchone())[0]

    codes = await get_user_achievements(message.from_user.id)
    ach = "\n".join(f"• {ACHIEVEMENTS[c]}" for c in codes) or "пока нет"

    await message.answer(
        f"👤 <b>Профиль</b>\n"
        f"Билетов: <b>{tickets}</b>\n"
        f"Рефералов: <b>{refs}</b>\n"
        f"Буст: {'✅' if boosted else '❌'}\n\n"
        f"🏅 Достижения:\n{ach}",
        parse_mode="HTML"
    )


@router.message(Command("contest"))
async def contest_info(message: Message):
    contest = await get_active_contest()
    if not contest:
        await message.answer("Активного конкурса нет.")
        return
    await message.answer(
        f"🎉 <b>{contest[1]}</b>\nПриз: {contest[2]}\nДедлайн: {contest[3]}",
        parse_mode="HTML",
        reply_markup=main_kb()
    )
