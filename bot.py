import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from config import BOT_TOKEN
from db import init_db
from middlewares.rate_limit import CBRateMiddleware
from handlers import user as user_handlers
from handlers import admin as admin_handlers
from handlers import payments as payment_handlers
from services.contests import auto_draw_loop, reminder_loop
from web.server import start_web


async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()

    dp.callback_query.middleware(CBRateMiddleware())
    dp.include_router(user_handlers.router)
    dp.include_router(admin_handlers.router)
    dp.include_router(payment_handlers.router)

    await init_db()
    asyncio.create_task(auto_draw_loop(bot))
    asyncio.create_task(reminder_loop(bot))
    asyncio.create_task(start_web())

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
