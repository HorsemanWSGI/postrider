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
  verify_tls = true
  timeout = 600

  [box.mine]
  path = "/var/spool/postrider/mine"

  [worker.mine]
  interval = 5.0
  max_age = 432000
  failed_folder = "failed"

``verify_tls``
  Set it to ``false`` to accept a self-signed certificate.

``timeout``
  Seconds to wait for an answer of the server. A server may need up to 10
  minutes to accept a message: with a lower value, it could be sent twice.

``interval``
  Seconds between two deliveries.

``max_age``
  Seconds during which a temporarily refused message is retried.

``failed_folder``
  Maildir folder that receives the undelivered messages. Their
  ``X-Postrider-Error`` header gives the reason. To send them again, move them
  back to the box: they are then retried for ``max_age`` seconds, as if they
  were new::

    $ mv /var/spool/postrider/mine/.failed/new/* /var/spool/postrider/mine/new/

  If only some recipients were refused, all of them get the message again.

The connection is encrypted when the server supports STARTTLS. The user and the
password are never sent over an unencrypted connection.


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
