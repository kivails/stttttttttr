import pytest
import aiosqlite
from datetime import datetime, timedelta

from logic import has_referral_cycle_impl, weighted_choice, deadline_passed, build_population


@pytest.mark.asyncio
async def test_no_cycle(tmp_path):
    db_path = tmp_path / "t.db"
    async with aiosqlite.connect(db_path) as db:
        await db.execute("CREATE TABLE users (user_id INTEGER PRIMARY KEY, referrer_id INTEGER)")
        await db.execute("INSERT INTO users VALUES (1, NULL)")
        await db.execute("INSERT INTO users VALUES (2, 1)")
        await db.commit()
        assert not await has_referral_cycle_impl(db, new_user_id=3, referrer_id=2)


@pytest.mark.asyncio
async def test_cycle_detected(tmp_path):
    db_path = tmp_path / "t.db"
    async with aiosqlite.connect(db_path) as db:
        await db.execute("CREATE TABLE users (user_id INTEGER PRIMARY KEY, referrer_id INTEGER)")
        await db.execute("INSERT INTO users VALUES (1, 3)")
        await db.execute("INSERT INTO users VALUES (2, 1)")
        await db.execute("INSERT INTO users VALUES (3, 2)")
        await db.commit()
        assert await has_referral_cycle_impl(db, new_user_id=3, referrer_id=2)


def test_weighted_choice():
    pop = [(1, "a")] * 3 + [(2, "b")] * 1
    picks = [weighted_choice(pop)[0] for _ in range(2000)]
    assert picks.count(1) > picks.count(2)


def test_deadline_passed():
    past = (datetime.utcnow() - timedelta(minutes=1)).isoformat()
    future = (datetime.utcnow() + timedelta(minutes=1)).isoformat()
    assert deadline_passed(past)
    assert not deadline_passed(future)


def test_build_population():
    rows = [(1, "a", 3), (2, "b", 2)]
    pop = build_population(rows)
    assert len(pop) == 5
    assert pop.count((1, "a")) == 3
