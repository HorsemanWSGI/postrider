postrider
*********

Mailbox-based e-mail delivery/queuing system.

Applications drop their messages in a Maildir. A worker sends them through an
SMTP server, and retries or sets aside the messages that are refused.

postrider needs Python 3.11 or later, on a POSIX system.


Quick start
-----------

Run a fake SMTP server, that prints the messages it receives::

  $ pip install aiosmtpd
  $ python -m aiosmtpd -n -l localhost:2525

Start the worker, with the example configuration::

  $ export POSTRIDER_SMTP__PORT=2525
  $ postrider sender post.toml

Add a test message to the box named ``mine``::

  $ postrider testmail post.toml mine you@example.com

To process each box once and exit, for example from cron::

  $ postrider sender post.toml --once

The exit code is 1 if a box could not be processed, for example because the
server is unreachable.

To stop the worker, press Ctrl-C or send it a SIGTERM: it first finishes the
message it is sending. A second signal stops it at once.


Configuration
-------------

Each ``box`` needs a ``worker`` of the same name, even if it is empty::

  [logging]
  level = "INFO"

  [smtp]
  host = "smtp.example.com"
  port = 25
  user = "me"
  implicit_tls = false
  verify_tls = true
  timeout = 600

  [box.mine]
  path = "/var/spool/postrider/mine"

  [worker.mine]
  interval = 5.0
  max_age = 432000
  retry_delay = 60
  max_retry_delay = 3600
  failed_folder = "failed"

``user``, ``password``
  Leave both out if the server does not ask for authentication, for example a
  relay that trusts your IP address. A ``user`` needs a ``password``: the
  supported methods (CRAM-MD5, PLAIN and LOGIN) all use one, and the worker
  refuses to start without it. If the password really is empty, set it to
  ``""``. Client certificates, Kerberos and OAuth2 are not supported.

  To keep the password out of this file, see `Environment variables`_.

``implicit_tls``
  Set it to ``true`` if the server expects an encrypted connection from the
  start, usually on port 465. Leave it to ``false`` on ports 25 and 587.

``verify_tls``
  Set it to ``false`` to accept a self-signed certificate.

``timeout``
  Seconds to wait for an answer of the server. A server may need up to 10
  minutes to accept a message: with a lower value, it could be sent twice.

``interval``
  Seconds between two deliveries.

``max_age``
  Seconds during which a temporarily refused message is retried.

``retry_delay``, ``max_retry_delay``
  Seconds before a temporarily refused message is retried. The delay starts at
  ``retry_delay`` and doubles after each refusal, up to ``max_retry_delay``.
  The delays are not kept when the worker stops: after a restart, or with
  ``--once``, every message is tried at once.

``failed_folder``
  Maildir folder that receives the undelivered messages. Their
  ``X-Postrider-Error`` header gives the reason. To send them again, move them
  back to the box: they are then retried for ``max_age`` seconds, as if they
  were new::

    $ mv /var/spool/postrider/mine/.failed/new/* /var/spool/postrider/mine/new/

  If only some recipients were refused, all of them get the message again.

The connection is encrypted with ``implicit_tls``, or when the server supports
STARTTLS. The user and the password are never sent over an unencrypted
connection.


Environment variables
---------------------

Any option can be set by an environment variable, which keeps the password out
of the configuration file::

  $ export POSTRIDER_SMTP__PASSWORD=secret

Values that look like numbers are converted. Quote them to keep them as text::

  $ export POSTRIDER_SMTP__PASSWORD="'123456'"


Using postrider from Python
---------------------------

::

  from mailbox import Maildir
  from postrider import create_message

  message = create_message(
      "me@example.com",
      ["you@example.com"],
      "Subject",
      "Text of the message",
      html="<p>Text of the message</p>",
      files={"report.pdf": "/path/to/report.pdf"},
  )
  Maildir("/var/spool/postrider/mine").add(message)
