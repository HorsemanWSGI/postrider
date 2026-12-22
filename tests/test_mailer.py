from postrider.mailer import SMTPConfiguration, Courrier


def test_mailer(server, msg):
    config = SMTPConfiguration.factory()
    courrier = Courrier(config)

    with courrier.sender() as send:
        send(msg)

    server.send_message.assert_called_once_with(msg)
