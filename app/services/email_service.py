"""Отправка email-уведомлений: письмо владельцу + копия пользователю.

Использует stdlib smtplib. Письма — plain text (никакого HTML → нет риска
инъекции пользовательских данных в разметку). Если SMTP не настроен — тихо
пропускаем (сервис продолжает работать, email_sent=false).
"""
import smtplib
import ssl
import time
from email.message import EmailMessage

from app.core.logging import get_logger

log = get_logger()


class EmailService:
    def __init__(self, host, port, user, password, sender, owner, use_tls):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.sender = sender or user
        self.owner = owner
        self.use_tls = use_tls

    def is_configured(self) -> bool:
        return bool(self.host and self.sender)

    def send_notifications(self, data: dict, ai: dict) -> bool:
        """Отправляет оба письма (владельцу + пользователю). True, если оба ушли."""
        if not self.is_configured():
            log.info("SMTP не настроен — письма пропущены (email_sent=false)")
            return False
        owner_ok = self._send_with_retry(self._owner_message(data, ai), "владельцу")
        user_ok = self._send_with_retry(self._user_message(data, ai), f"пользователю {data['email']}")
        if owner_ok and user_ok:
            log.info("Email отправлен владельцу и пользователю %s", data["email"])
        return owner_ok and user_ok

    def _send_with_retry(self, msg: EmailMessage, who: str, attempts: int = 3, backoff: float = 2.5) -> bool:
        """Ретрай с паузой на временные ошибки SMTP.

        Бесплатные тарифы (напр. Mailtrap) периодически отвечают 550 "too many
        emails per second" — это временный троттлинг, а не отказ. Ретраим.
        ponytail: синхронно, до ~attempts*backoff на письмо; для демо-нагрузки ок,
        под высокий поток — вынести отправку в очередь/фоновую задачу.
        """
        for attempt in range(1, attempts + 1):
            try:
                self._send_one(msg)
                return True
            except smtplib.SMTPResponseException as e:
                retryable = e.smtp_code in (421, 450, 451, 452, 550)  # 550 у Mailtrap = троттлинг
                log.warning("Email %s: попытка %d/%d — %s", who, attempt, attempts, e)
                if retryable and attempt < attempts:
                    time.sleep(backoff)
                    continue
                return False
            except Exception as e:  # noqa: BLE001 — таймаут/сеть/auth не ретраим
                log.warning("Email %s: ошибка (без ретрая): %s", who, e)
                return False
        return False

    def _send_one(self, msg: EmailMessage) -> None:
        context = ssl.create_default_context()
        with smtplib.SMTP(self.host, self.port, timeout=15) as server:
            if self.use_tls:
                server.starttls(context=context)
            if self.user and self.password:
                server.login(self.user, self.password)
            server.send_message(msg)

    def _owner_message(self, data: dict, ai: dict) -> EmailMessage:
        msg = EmailMessage()
        msg["Subject"] = f"Новое обращение: {ai.get('category', '—')} / {ai.get('priority', '—')}"
        msg["From"] = self.sender
        msg["To"] = self.owner or self.sender
        msg.set_content(
            f"Имя: {data['name']}\n"
            f"Email: {data['email']}\n"
            f"Телефон: {data.get('phone') or '—'}\n\n"
            f"AI-анализ:\n"
            f"  Тональность: {ai.get('sentiment')}\n"
            f"  Категория:   {ai.get('category')}\n"
            f"  Приоритет:   {ai.get('priority')}\n\n"
            f"Комментарий:\n{data['comment']}\n"
        )
        return msg

    def _user_message(self, data: dict, ai: dict) -> EmailMessage:
        msg = EmailMessage()
        msg["Subject"] = "Мы получили ваше обращение"
        msg["From"] = self.sender
        msg["To"] = data["email"]
        msg.set_content(
            f"Здравствуйте, {data['name']}!\n\n"
            f"Мы получили ваше обращение и свяжемся с вами в ближайшее время.\n\n"
            f"AI определил тип обращения: {ai.get('category')}.\n\n"
            f"Предварительный ответ:\n{ai.get('reply')}\n\n"
            f"С уважением,\nКоманда поддержки"
        )
        return msg
