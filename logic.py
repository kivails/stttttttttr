import random
from datetime import datetime


def weighted_choice(population):
    """Выбирает случайный элемент из списка с учётом повторов (весов)."""
    return random.choice(population)


def deadline_passed(deadline_iso: str) -> bool:
    """True, если дедлайн уже наступил (UTC)."""
    return datetime.utcnow() >= datetime.fromisoformat(deadline_iso)


async def has_referral_cycle_impl(db, new_user_id: int, referrer_id: int, depth: int = 10) -> bool:
    """
    Проверяет, образуется ли цикл в реферальной цепочке.
    Идём вверх от referrer_id по referrer_id. Если встретим new_user_id — цикл.
    db — открытое соединение aiosqlite.
    """
    current = referrer_id
    for _ in range(depth):
        if current == new_user_id:
            return True
        cur = await db.execute("SELECT referrer_id FROM users WHERE user_id = ?", (current,))
        row = await cur.fetchone()
        if not row or not row[0]:
            return False
        current = row[0]
    return False


def build_population(rows):
    """
    rows: [(user_id, username, tickets), ...]
    Возвращает список, где каждый участник повторён tickets раз.
    Используется для взвешенного random.choice.
    """
    pop = []
    for user_id, username, tickets in rows:
        pop.extend([(user_id, username)] * tickets)
    return pop
