import fcntl
import os
import typing as t
from collections.abc import Callable
from mailbox import ExternalClashError, Maildir, MaildirMessage
from pathlib import Path


class LockableMaildir(Maildir):
    """A Maildir that only one worker at a time can lock.

    The `lock` and `unlock` methods of the standard Maildir do nothing.
    Here, they use a lock file, that the system releases if the process dies.
    """

    def __init__(
        self,
        dirname: str | os.PathLike[str],
        factory: Callable[[t.Any], MaildirMessage] | None = None,
        create: bool = True,
    ) -> None:
        super().__init__(dirname, factory=factory, create=create)
        path = Path(dirname).expanduser().absolute()
        self.lock_path = path / ".postrider.lock"
        self.lock_file: t.TextIO | None = None

    def lock(self) -> None:
        if self.lock_file is not None:
            return
        lock_file = self.lock_path.open("w")
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock_file.close()
            raise ExternalClashError(
                f"{self.lock_path} is already locked") from None
        except Exception:
            lock_file.close()
            raise
        self.lock_file = lock_file

    def unlock(self) -> None:
        if self.lock_file is not None:
            self.lock_file.close()
            self.lock_file = None
