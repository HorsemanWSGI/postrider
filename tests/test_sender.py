from unittest.mock import patch

import pytest

from postrider import sender
from postrider.queue import FAILED_FOLDER, MAX_AGE


CONFIG = """
[smtp]
host = "127.0.0.1"

[box.mine]
path = "{path}"

[worker.mine]
{options}
"""


@pytest.mark.parametrize("options, expected", [
    ("", {
        "interval": 5.0,
        "max_age": MAX_AGE,
        "failed_folder": FAILED_FOLDER,
    }),
    ('interval = 0.1\nmax_age = 60\nfailed_folder = "rejected"', {
        "interval": 0.1,
        "max_age": 60,
        "failed_folder": "rejected",
    }),
])
def test_worker_options(tmp_path, options, expected):
    config = tmp_path / "post.toml"
    config.write_text(
        CONFIG.format(path=tmp_path / "box", options=options))
    with patch("postrider.ProcessorThread") as thread:
        sender(config, debug=True)
    assert thread.call_args.kwargs == expected
