"""plan1.1 S5.2: the Supabase connection pool in app/store.py, exercised offline with fake psycopg connections."""
import pytest
from app import store

psycopg = pytest.importorskip('psycopg')
IDLE, INTRANS = psycopg.pq.TransactionStatus.IDLE, psycopg.pq.TransactionStatus.INTRANS


class FakeCon:
    made = []

    def __init__(self, url):
        self.url, self.closed, self.broken, self.dead = url, False, False, False
        self.status, self.sql = IDLE, []
        self.description = [type('Col', (), {'name': 'x'})()]
        self.info = self
        FakeCon.made.append(self)

    @property
    def transaction_status(self):
        return self.status

    def execute(self, sql, *a, **k):
        if self.dead:
            raise psycopg.OperationalError('server closed the connection')
        self.sql.append(sql); self.status = INTRANS
        return self

    def fetchone(self):
        return (1,)

    def commit(self):
        self.status = IDLE

    def rollback(self):
        if self.dead:
            raise psycopg.OperationalError('gone')
        self.status = IDLE

    def close(self):
        self.closed = True


@pytest.fixture
def pool(monkeypatch):
    FakeCon.made.clear()
    monkeypatch.setattr(store, 'MODE', 'supabase')
    monkeypatch.setattr(store, 'DATABASE_URL', 'postgresql://fake-a')
    monkeypatch.setattr(store.psycopg, 'connect', lambda url, **kw: FakeCon(url))
    monkeypatch.delenv('SUPABASE_POOL_SIZE', raising=False)
    store.close_pool(); monkeypatch.setattr(store, '_pool_key', None)
    for k in store.POOL_STATS: store.POOL_STATS[k] = 0
    yield
    store.close_pool()


def read():
    with store.db() as con:
        return con.execute('SELECT 1').fetchone()[0]


def test_sequential_transactions_reuse_one_connection(pool):
    for _ in range(5):
        assert read() == 1
    assert len(FakeCon.made) == 1 and store.POOL_STATS['reused'] == 4
    assert all(s == 'SET search_path TO trialmatch_app' for s in FakeCon.made[0].sql[::2])   # set on every checkout


def test_dead_pooled_connection_is_replaced_transparently(pool):
    read(); FakeCon.made[0].dead = True
    assert read() == 1
    assert len(FakeCon.made) == 2 and FakeCon.made[0].closed and store.POOL_STATS['discarded'] >= 1


def test_failed_transaction_is_rolled_back_and_broken_connections_are_not_pooled(pool):
    with pytest.raises(RuntimeError):
        with store.db(True):
            raise RuntimeError('boom')
    assert len(store._pool) == 1 and store._pool[0].status == IDLE          # rolled back, healthy: reused
    with pytest.raises(RuntimeError):
        with store.db() as con:
            con.con.broken = True
            raise RuntimeError('boom')
    assert len(store._pool) == 0 and FakeCon.made[0].closed                 # broken: discarded


def test_url_change_empties_the_pool_and_size_is_capped(pool, monkeypatch):
    read()
    monkeypatch.setattr(store, 'DATABASE_URL', 'postgresql://fake-b')
    read()
    assert FakeCon.made[0].closed and FakeCon.made[1].url == 'postgresql://fake-b'
    monkeypatch.setenv('SUPABASE_POOL_SIZE', '1')
    with store.db():
        with store.db():                                                    # two at once: one extra connection
            pass
    assert len(store._pool) == 1 and sum(not c.closed for c in FakeCon.made) == 1
