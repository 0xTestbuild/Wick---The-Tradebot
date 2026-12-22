"""One writer per venue account. Kept in its own small database so that every process sees it before it opens a ledger.

A lease has an owner, an expiry and a fence number that grows with each new holder. The paper broker checks the fence
right before every order, so a process that slept through its lease cannot send anything after someone else took over.
"""
from __future__ import annotations

import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator


class LeaseHeld(RuntimeError):
    """Another process is already the writer for this account."""


class LeaseLost(RuntimeError):
    """This process is no longer the writer. It must stop and never send."""


class LeaseStore:
    def __init__(self, path: Path | str, clock: Callable[[], float] = time.time):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path, self.clock = str(path), clock
        with self._tx() as c:
            c.execute("CREATE TABLE IF NOT EXISTS leases(resource TEXT PRIMARY KEY, owner TEXT NOT NULL, fence INTEGER NOT NULL, expires REAL NOT NULL, info TEXT NOT NULL)")

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.execute("COMMIT")
        except BaseException:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise
        finally:
            c.close()

    def acquire(self, resource: str, ttl: float = 120, info: str = "") -> "Lease":
        owner, now = uuid.uuid4().hex, self.clock()
        with self._tx() as c:
            r = c.execute("SELECT owner, fence, expires, info FROM leases WHERE resource=?", (resource,)).fetchone()
            if r and r[2] > now:
                raise LeaseHeld(f"{resource} already has a writer ({r[3] or 'unknown process'}); its lease ends in {r[2] - now:.0f} s unless it is renewed")
            fence = (r[1] if r else 0) + 1
            c.execute("INSERT OR REPLACE INTO leases VALUES(?,?,?,?,?)", (resource, owner, fence, now + ttl, info or f"process {os.getpid()}"))
        return Lease(self, resource, owner, fence, ttl)


class Lease:
    def __init__(self, store: LeaseStore, resource: str, owner: str, fence: int, ttl: float):
        self.store, self.resource, self.owner, self.fence, self.ttl = store, resource, owner, fence, ttl

    def renew(self) -> None:
        """Extends the lease, or raises when it expired or belongs to someone else. An expired lease is never revived."""
        now = self.store.clock()
        with self.store._tx() as c:
            n = c.execute("UPDATE leases SET expires=? WHERE resource=? AND owner=? AND fence=? AND expires>?", (now + self.ttl, self.resource, self.owner, self.fence, now)).rowcount
        if n != 1:
            raise LeaseLost(f"the writer lease for {self.resource} was lost")

    check = renew

    def release(self) -> None:
        with self.store._tx() as c:
            c.execute("UPDATE leases SET expires=0 WHERE resource=? AND owner=? AND fence=?", (self.resource, self.owner, self.fence))
