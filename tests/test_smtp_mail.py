from unittest.mock import Mock

import pytest

from backend import smtp_mail
from backend.checkout.email_otp import EmailOTP


@pytest.fixture
def smtp_connection(monkeypatch):
    for key, value in {
        "FRAUDOPS_SMTP_HOST": "smtp.example.test",
        "FRAUDOPS_SMTP_FROM": "sender@example.test",
        "FRAUDOPS_SMTP_USER": "smtp-user",
        "FRAUDOPS_SMTP_PASSWORD": "fixture-password",
        "FRAUDOPS_SMTP_CA_FILE": "/test/smtp.pem",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("FRAUDOPS_SMTP_PORT", raising=False)
    create_context = Mock()
    connect = Mock()
    monkeypatch.setattr(smtp_mail.ssl, "create_default_context", create_context)
    monkeypatch.setattr(smtp_mail.smtplib, "SMTP_SSL", connect)
    return connect, create_context


def test_send_mail_delivers_recipient_subject_and_body(smtp_connection):
    connect, create_context = smtp_connection
    smtp_mail.send_mail(to="operators@example.test", subject="재학습 실패", body="Run ID demo-1")
    create_context.assert_called_once_with(cafile="/test/smtp.pem")
    connect.assert_called_once_with("smtp.example.test", 465, timeout=5, context=create_context.return_value)
    smtp = connect.return_value
    smtp.login.assert_called_once_with("smtp-user", "fixture-password")
    message = smtp.send_message.call_args.args[0]
    assert message["From"] == "sender@example.test"
    assert message["To"] == "operators@example.test"
    assert message["Subject"] == "재학습 실패"
    assert message.get_content() == "Run ID demo-1\n"
    smtp.close.assert_called_once_with()


def test_send_mail_propagates_smtp_connection_errors(smtp_connection):
    connect, _ = smtp_connection
    connect.side_effect = TimeoutError("Timed out")
    with pytest.raises(OSError, match="Timed out"):
        smtp_mail.send_mail(to="operators@example.test", subject="Failure", body="Run ID demo-1")


def test_send_mail_rejects_missing_configuration_before_connecting(monkeypatch, smtp_connection):
    connect, _ = smtp_connection
    monkeypatch.delenv("FRAUDOPS_SMTP_PASSWORD")
    with pytest.raises(OSError, match="Missing SMTP setting: FRAUDOPS_SMTP_PASSWORD"):
        smtp_mail.send_mail(to="operators@example.test", subject="Failure", body="Run ID demo-1")
    connect.assert_not_called()


def test_checkout_deliver_keeps_otp_message(monkeypatch):
    from backend.checkout import email_otp

    monkeypatch.setenv("FRAUDOPS_EMAIL_DEMO_TOKEN", "t" * 32)
    monkeypatch.setenv("FRAUDOPS_EMAIL_DEMO_ADDRESS", "checkout@example.test")
    send = Mock()
    monkeypatch.setattr(email_otp, "send_mail", send)
    EmailOTP(store=None)._deliver(42, "123456")
    send.assert_called_once_with(
        to="checkout@example.test", subject="FraudOps 결제 인증번호",
        body="거래 42의 인증번호는 123456입니다. 결제 화면의 남은 시간 안에 입력하세요.",
    )
