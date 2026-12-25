import logging
import smtplib
import threading
import time
from mailbox import ExternalClashError, Maildir, MaildirMessage

from .mailer import Courrier, Sender


logger = logging.getLogger(__name__)

# How long a temporarily refused message is retried, in seconds.
MAX_AGE = 5 * 24 * 3600
# Seconds before the first retry. The delay then doubles, up to a maximum.
RETRY_DELAY = 60
MAX_RETRY_DELAY = 3600
FAILED_FOLDER = "failed"
ERROR_HEADER = "X-Postrider-Error"


class ProcessorThread(threading.Thread):
    """Send the messages of a mailbox.

    Use a mailbox with a working `lock` method, such as `LockableMaildir`,
    if several workers can process it.
    """

    def __init__(self, mailer: Courrier, mailbox: Maildir, interval: float,
                 max_age: float = MAX_AGE,
                 failed_folder: str = FAILED_FOLDER,
                 forever: bool = True,
                 name: str = __name__,
                 retry_delay: float = RETRY_DELAY,
                 max_retry_delay: float = MAX_RETRY_DELAY) -> None:
        super().__init__(name=name)
        self.mailer = mailer
        self.mailbox = mailbox
        self.interval = interval
        self.max_age = max_age
        self.failed_folder = failed_folder
        self.forever = forever
        self.retry_delay = retry_delay
        self.max_retry_delay = max_retry_delay
        # Refused messages: key => (time of the next attempt, last delay).
        # Only kept in memory: a new worker tries every message at once.
        self.retries: dict[str, tuple[float, float]] = {}
        self.failed = False
        self.stopping = threading.Event()
        self.daemon = True

    def stop(self) -> None:
        """Stop the thread, once the current message is processed."""
        self.stopping.set()

    @staticmethod
    def reply_codes(error: Exception) -> list[int]:
        if isinstance(error, smtplib.SMTPRecipientsRefused):
            return [code for code, _ in error.recipients.values()]
        if isinstance(error, smtplib.SMTPResponseException):
            return [error.smtp_code]
        return []

    def is_temporary(self, error: Exception) -> bool:
        return any(400 <= code < 500 for code in self.reply_codes(error))

    def is_session_error(self, error: Exception) -> bool:
        """The connection is at fault, not the message."""
        # SMTPException is itself an OSError.
        if isinstance(error, smtplib.SMTPException):
            # 530: the server wants authentication or encryption first.
            return (isinstance(error, smtplib.SMTPServerDisconnected)
                    or 530 in self.reply_codes(error))
        return isinstance(error, OSError)

    def postpone(self, key: str) -> float:
        """Schedule the next attempt, and return the delay before it."""
        if key in self.retries:
            delay = self.retries[key][1] * 2
        else:
            delay = self.retry_delay
        delay = min(delay, self.max_retry_delay)
        self.retries[key] = (time.monotonic() + delay, delay)
        return delay

    def due_keys(self) -> list[str]:
        """List the messages to send now."""
        keys = self.mailbox.keys()
        # Forget the messages that left the mailbox.
        self.retries = {
            key: self.retries[key] for key in keys if key in self.retries}
        now = time.monotonic()
        return [key for key in keys
                if key not in self.retries or self.retries[key][0] <= now]

    def set_aside(self, key: str, msg: MaildirMessage, reason: str) -> None:
        """Move a message to the failed folder, with the reason."""
        logger.error(f'{key} moved to "{self.failed_folder}": {reason}')
        msg[ERROR_HEADER] = " ".join(reason.split())
        # Copy first: a crash here must not lose the message.
        self.mailbox.add_folder(self.failed_folder).add(msg)
        self.mailbox.discard(key)

    def process(self, sender: Sender, key: str, msg: MaildirMessage) -> None:
        if ERROR_HEADER in msg:
            # The message was put back from the failed folder: start afresh.
            del msg[ERROR_HEADER]
            msg.set_date(time.time())
            self.mailbox[key] = msg
        logger.info(f"Sending {key}: {msg['From']} => {msg['To']}.")
        try:
            refused = sender(msg)
        except Exception as error:
            if self.is_session_error(error):
                raise
            expired = time.time() - msg.get_date() > self.max_age
            if self.is_temporary(error) and not expired:
                delay = self.postpone(key)
                logger.warning(
                    f'{key} refused, will retry in {delay}s: {error}')
            else:
                self.set_aside(key, msg, repr(error))
            return

        if refused:
            # The other recipients got it: retrying would send it twice.
            self.set_aside(key, msg, f'Refused recipients: {refused}')
        else:
            logger.debug(f'Discarding {key}.')
            self.mailbox.discard(key)

    def salvo(self) -> None:
        try:
            self.mailbox.lock()
        except ExternalClashError:
            logger.debug('Mailbox in use by another worker.')
            return
        try:
            keys = self.due_keys()
            if not keys:
                return
            with self.mailer.sender() as sender:
                for key in keys:
                    if self.stopping.is_set():
                        logger.warning('Processor was stopped.')
                        return
                    try:
                        msg = self.mailbox[key]
                    except KeyError:
                        continue  # removed in the meantime
                    except OSError as error:
                        logger.error(f'Cannot read {key}: {error}')
                        continue
                    self.process(sender, key, msg)
        finally:
            self.mailbox.unlock()

    def run(self) -> None:
        while not self.stopping.is_set():
            try:
                self.salvo()
                self.failed = False
            except Exception as error:
                self.failed = True
                # OSError: network, SMTP or file error. Others are bugs.
                expected = isinstance(error, OSError)
                debug = logger.isEnabledFor(logging.DEBUG)
                logger.error(
                    f'Cannot process the mailbox: {error!r}',
                    exc_info=debug or not expected,
                )
            if not self.forever:
                break
            logger.debug(f'Sleeping for {self.interval}s.')
            self.stopping.wait(self.interval)
