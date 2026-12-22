from mailbox import ExternalClashError

import pytest

from postrider.maildir import LockableMaildir


def test_lock_is_exclusive(tmp_path):
    first = LockableMaildir(tmp_path / "box")
    second = LockableMaildir(tmp_path / "box")

    first.lock()
    first.lock()  # already ours: does nothing
    with pytest.raises(ExternalClashError):
        second.lock()

    second.unlock()  # not the owner: does nothing
    with pytest.raises(ExternalClashError):
        second.lock()

    first.unlock()
    second.lock()
    second.unlock()
