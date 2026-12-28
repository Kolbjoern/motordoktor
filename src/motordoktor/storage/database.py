"""The SQLite file: opening, checking, changing its layout, and saving all or nothing.

An older program version may open a file that a newer one has changed. Changes to the layout may
therefore only add tables, or columns that have a default value. `meta` says which version is the
oldest that can use the file.
"""

import contextlib
import os
import sqlite3
import threading
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

from motordoktor import __version__

FILE_NAME = "motordoktor.db"
# The first version with a database. Raising it means that the version before cannot be used after
# a roll back, so the backup from before the update must then be restored. See PLAN.md, 7.7.
OLDEST_PROGRAM = "0.6.0"
WAIT = 5.0  # seconds, if another window is saving

# Each entry changes the layout from one version to the next. Never change one that is released.
MIGRATIONS: tuple[tuple[str, ...], ...] = (
    (
        "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        """CREATE TABLE car (
            id TEXT PRIMARY KEY,
            created_utc TEXT NOT NULL,
            utc_offset INTEGER NOT NULL,
            name TEXT NOT NULL,
            vin TEXT UNIQUE,
            make TEXT NOT NULL,
            model TEXT NOT NULL,
            year INTEGER,
            engine TEXT NOT NULL,
            registration TEXT NOT NULL,
            notes TEXT NOT NULL,
            protocol TEXT NOT NULL
        )""",
        # One saved reading. `number` is the order they were saved in, since the clock may be wrong
        """CREATE TABLE session (
            number INTEGER PRIMARY KEY,
            id TEXT NOT NULL UNIQUE,
            car_id TEXT NOT NULL REFERENCES car (id),
            time_utc TEXT NOT NULL,
            utc_offset INTEGER NOT NULL,
            clock_wrong INTEGER NOT NULL,
            program TEXT NOT NULL,
            adapter TEXT NOT NULL,
            protocol TEXT NOT NULL,
            log_file TEXT NOT NULL,
            car_confirmed INTEGER NOT NULL,
            complete INTEGER NOT NULL,
            mileage INTEGER
        )""",
        "CREATE INDEX session_car ON session (car_id, number)",
        # What the car answered to each question, unchanged, so that it can be decoded again
        """CREATE TABLE reply (
            session_id TEXT NOT NULL REFERENCES session (id),
            kind TEXT NOT NULL,
            outcome TEXT NOT NULL,
            raw TEXT NOT NULL,
            PRIMARY KEY (session_id, kind)
        )""",
        """CREATE TABLE unit_reply (
            session_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            unit TEXT NOT NULL,
            outcome TEXT NOT NULL,
            PRIMARY KEY (session_id, kind, unit),
            FOREIGN KEY (session_id, kind) REFERENCES reply (session_id, kind)
        )""",
        """CREATE TABLE code (
            session_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            unit TEXT NOT NULL,
            position INTEGER NOT NULL,
            code TEXT NOT NULL,
            PRIMARY KEY (session_id, kind, unit, position),
            FOREIGN KEY (session_id, kind, unit) REFERENCES unit_reply (session_id, kind, unit)
        )""",
    ),
    # 0.7.0. New tables only. Nothing new may be put in `reply`: 0.6.0 takes every row there for a
    # kind of fault codes, and stops.
    (
        # The outcome of the further questions: "status" and "freeze_frame"
        """CREATE TABLE detail (
            session_id TEXT NOT NULL REFERENCES session (id),
            kind TEXT NOT NULL,
            outcome TEXT NOT NULL,
            PRIMARY KEY (session_id, kind)
        )""",
        # What the car answered, unchanged, so that it can be decoded again
        """CREATE TABLE raw_answer (
            session_id TEXT NOT NULL REFERENCES session (id),
            request TEXT NOT NULL,
            raw TEXT NOT NULL,
            PRIMARY KEY (session_id, request)
        )""",
        # The four bytes with the warning light and the self-tests, as hexadecimal digits
        """CREATE TABLE unit_status (
            session_id TEXT NOT NULL REFERENCES session (id),
            unit TEXT NOT NULL,
            outcome TEXT NOT NULL,
            data TEXT NOT NULL,
            PRIMARY KEY (session_id, unit)
        )""",
        # The code is empty when the control unit says that it has no freeze frame
        """CREATE TABLE freeze_frame (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES session (id),
            unit TEXT NOT NULL,
            outcome TEXT NOT NULL,
            code TEXT NOT NULL,
            UNIQUE (session_id, unit)
        )""",
        """CREATE TABLE freeze_value (
            frame_id TEXT NOT NULL REFERENCES freeze_frame (id),
            value INTEGER NOT NULL,
            outcome TEXT NOT NULL,
            data TEXT NOT NULL,
            PRIMARY KEY (frame_id, value)
        )""",
        # For one car only, since the same number may mean something else on another
        """CREATE TABLE own_description (
            id TEXT PRIMARY KEY,
            car_id TEXT NOT NULL REFERENCES car (id),
            code TEXT NOT NULL,
            text TEXT NOT NULL,
            changed_utc TEXT NOT NULL,
            utc_offset INTEGER NOT NULL,
            UNIQUE (car_id, code)
        )""",
    ),
)


class StorageError(Exception):
    """Nothing was saved. The key says which text to show. Never contains a VIN or a name."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(f"{key}: {detail}")
        self.key = key
        self.detail = detail


@contextlib.contextmanager
def _explained() -> Iterator[None]:
    try:
        yield
    # A full disk, no access, in use by another window, or a rule in the layout that was broken
    except (sqlite3.OperationalError, sqlite3.IntegrityError, OSError) as error:
        raise StorageError("failed", str(error)) from error
    except sqlite3.DatabaseError as error:
        raise StorageError("damaged", str(error)) from error


def _as_numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def check_file(connection: sqlite3.Connection) -> None:
    ((answer,), *_) = connection.execute("PRAGMA quick_check(1)").fetchall()
    if answer != "ok":
        raise StorageError("damaged", str(answer))


class Database:
    """Can be used from several threads. Nothing is changed outside a `transaction`."""

    def __init__(
        self,
        path: Path,
        program: str = __version__,
        before_migration: Callable[["Database"], object] = lambda _: None,
    ) -> None:
        self.path = path
        self._program = program
        self._lock = threading.RLock()
        with _explained():
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Contains VINs and registration numbers. SQLite gives its journal the same access
            os.close(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))
            path.chmod(0o600)
            self._connection = sqlite3.connect(
                path, timeout=WAIT, isolation_level=None, check_same_thread=False
            )
            try:
                self._open(before_migration)
            except BaseException:
                self._connection.close()
                raise

    def _open(self, before_migration: Callable[["Database"], object]) -> None:
        self._connection.execute("PRAGMA foreign_keys = ON")
        # What is saved must also survive a power cut right afterwards
        self._connection.execute("PRAGMA synchronous = EXTRA")
        check_file(self._connection)
        version = self._read_version()
        self._check_program()
        if version >= len(MIGRATIONS):
            return
        if version:
            before_migration(self)
        with self.transaction() as connection:
            # Read again, since another window may have been first
            for migration in MIGRATIONS[self._read_version() :]:
                for statement in migration:
                    connection.execute(statement)
            self.set_meta("version", str(len(MIGRATIONS)))
            self.set_meta("oldest_program", OLDEST_PROGRAM)
        folder = os.open(self.path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)  # so that a new file is still there after a power cut
        finally:
            os.close(folder)

    def _read_version(self) -> int:
        """Return 0 for a new file."""
        tables = {name for (name,) in self.rows("SELECT name FROM sqlite_master")}
        if not tables:
            return 0
        version = self.meta("version") if "meta" in tables else None
        if version is None or not version.isdecimal():
            raise StorageError("damaged", "no version number")
        return int(version)

    def _check_program(self) -> None:
        if not self.rows("SELECT 1 FROM sqlite_master WHERE name = 'meta'"):
            return
        oldest = self.meta("oldest_program") or "0"
        if _as_numbers(oldest) > _as_numbers(self._program):
            raise StorageError("too_new", oldest)

    def rows(self, query: str, values: Sequence[object] = ()) -> list[Any]:
        with self._lock, _explained():
            return self._connection.execute(query, values).fetchall()

    def meta(self, key: str) -> str | None:
        found = self.rows("SELECT value FROM meta WHERE key = ?", (key,))
        return found[0][0] if found else None

    def set_meta(self, key: str, value: str) -> None:
        """Only inside a transaction."""
        self._connection.execute(
            "INSERT INTO meta VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Everything inside is saved, or nothing if anything fails or the power is cut."""
        with self._lock, _explained():
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                self._check_program()  # a newer version may have changed the file since the start
                yield self._connection
                self._connection.execute("COMMIT")
            except BaseException:
                with contextlib.suppress(sqlite3.Error):  # the first error is the useful one
                    if self._connection.in_transaction:
                        self._connection.execute("ROLLBACK")
                raise

    def copy_to(self, path: Path) -> None:
        """Make a checked copy. Copying the file itself could catch it in the middle of a change."""
        with self._lock, _explained():
            copy = sqlite3.connect(path)
            try:
                self._connection.backup(copy)
                check_file(copy)
            finally:
                copy.close()

    def close(self) -> None:
        with self._lock:
            self._connection.close()
