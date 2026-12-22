import io
from datetime import datetime, timezone

import pytest

from postrider import create_message


def message(**options):
    return create_message(
        "me@example.com", ["a@example.com", "b@example.com"],
        "Été", "Texte accentué", **options)


def test_text_only():
    msg = message()
    assert msg["From"] == "me@example.com"
    assert msg["To"] == "a@example.com, b@example.com"
    assert msg["Subject"] == "Été"
    assert msg.get_content_type() == "text/plain"
    assert msg.get_content() == "Texte accentué\n"


def test_single_recipient_as_string():
    msg = create_message("me@example.com", "a@example.com", "Hi", "Hello!")
    assert msg["To"] == "a@example.com"


def test_html_is_an_alternative_to_the_text():
    msg = message(html="<p>é</p>")
    assert msg.get_content_type() == "multipart/alternative"
    text, html = msg.iter_parts()
    assert text.get_content() == "Texte accentué\n"
    assert html.get_content_type() == "text/html"
    assert html.get_content() == "<p>é</p>\n"


@pytest.mark.parametrize("html", [None, "<p>é</p>"])
def test_attachments_are_not_alternatives(tmp_path, html):
    path = tmp_path / "source"
    path.write_bytes(b"\x00path")
    msg = message(html=html, files={
        "path.bin": path,
        "str.bin": str(path),
        "été.bin": io.BytesIO(b"\x00stream"),
    })
    assert msg.get_content_type() == "multipart/mixed"
    assert {
        part.get_filename(): part.get_content()
        for part in msg.iter_attachments()
    } == {
        "path.bin": b"\x00path",
        "str.bin": b"\x00path",
        "été.bin": b"\x00stream",
    }
    body = msg.get_body(("html", "plain"))
    assert body.get_content_subtype() == ("html" if html else "plain")


def test_message_is_plain_ascii_with_valid_encodings(tmp_path):
    msg = message(html="<p>é</p>", files={"a": io.BytesIO(b"\xff")})
    assert msg.as_bytes().isascii()
    for part in msg.walk():
        if part.is_multipart():
            assert part["Content-Transfer-Encoding"] is None


def test_header_injection_is_refused():
    with pytest.raises(ValueError):
        create_message(
            "me@example.com", ["a@example.com"],
            "Hi\nBcc: evil@example.com", "Hello!")


def test_date_and_message_id():
    before = datetime.now(timezone.utc).replace(microsecond=0)
    first, second = message(), message()
    assert before <= first["Date"].datetime <= datetime.now(timezone.utc)
    assert first["Message-ID"].endswith("@example.com>")
    assert first["Message-ID"] != second["Message-ID"]


@pytest.mark.parametrize("origin", ["me@été.example", "me", ""])
def test_message_id_without_usable_domain(origin):
    msg = create_message(origin, ["a@example.com"], "Hi", "Hello!")
    assert msg["Message-ID"].isascii()
    assert not msg["Message-ID"].endswith("@>")
