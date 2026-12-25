CHANGES
=======

0.5 (2026-12-25)
----------------

  * Added the `implicit_tls` SMTP option, for the servers that expect an
    encrypted connection from the start, usually on port 465.

  * The retries of a temporarily refused message are now spaced out: after 1
    minute, then 2, 4 and so on, up to 1 hour. This is configurable with the
    `retry_delay` and `max_retry_delay` worker options.

  * The worker refuses to start if the SMTP `user` is set without a `password`.
    It used to send "None" as the password.

  * Added the missing type annotations, and a `py.typed` file that makes them
    available to the projects using postrider.


0.4 (2026-12-22)
----------------

  * Python 3.11 or later is now required.

  * A refused message no longer blocks the mailbox. It is retried if the
    refusal is temporary, for up to `max_age` seconds, or moved to the
    `failed_folder` folder with the reason in its `X-Postrider-Error` header.
    A message moved back from this folder is retried as if it were new.

  * A message refused for only some of its recipients is no longer lost: a copy
    is kept in the `failed_folder` folder.

  * Added `LockableMaildir`: several workers can no longer send the same message
    twice.

  * The certificate of the SMTP server is now verified. Set `verify_tls` to
    false to accept a self-signed certificate.

  * The SMTP credentials are no longer sent over an unencrypted connection.

  * `create_message` now returns an `EmailMessage`. Attachments are no longer
    declared as alternatives to the text, and line breaks in the headers are
    refused.

  * SMTP options set by upper case environment variables are no longer ignored
    when they are missing from the configuration file.

  * Unknown SMTP options are reported in the logs.

  * The `logging` section of the configuration is now optional.

  * A server that stops answering no longer blocks a worker: see the `timeout`
    SMTP option.

  * `forever` is now an argument of `ProcessorThread`, no longer of its `run`
    method. The `--forever` option of `postrider sender`, which had no effect,
    is replaced by `--once`.

  * `postrider sender` finishes its current message before stopping, so that it
    is not sent again at the next start.

  * An unreadable file no longer blocks the mailbox.

  * The worker no longer connects to the server when the mailbox is empty.

  * The configuration errors are now explained.

  * The logs give the name of the box. An unreachable server takes a single line,
    or a full traceback with `--debug`.

  * The connection to the SMTP server is now closed with a `QUIT` command.

  * `postrider testmail` now takes the recipient as an argument.

  * `create_message` now sets the `Date` and `Message-ID` headers.


0.3 (2026-10-16)
----------------

  * Added `SMTPConfiguration.factory`, which ignores unknown options.


0.2.1 (2026-10-15)
------------------

  * Added `read_configuration`. Options can be set by environment variables with
    the `POSTRIDER_` prefix.


0.2 (2026-05-20)
----------------

  * The worker no longer stops when a delivery fails: it logs the error and
    retries.


0.1 (2026-02-23)
----------------

  * First release.
