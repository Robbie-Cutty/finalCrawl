#!/usr/bin/env python3
"""
Send a test email using settings from config.py to verify SMTP works.

Run:
  source .venv/bin/activate && python test_email.py
"""

import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
import ssl
import logging

from config import get_email_config


def send_test_email() -> bool:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    email_cfg = get_email_config()

    sender = email_cfg.get('sender_email')
    recipient = email_cfg.get('recipient_email')
    app_password = email_cfg.get('app_password')
    smtp_server = email_cfg.get('smtp_server', 'smtp.gmail.com')
    smtp_port = int(email_cfg.get('smtp_port', 587))

    msg = MIMEMultipart()
    msg['From'] = sender
    msg['To'] = recipient
    msg['Subject'] = 'Test: Indeed Scraper Email Delivery'

    body = f"""
    <html>
    <body>
      <h3>Indeed Scraper Email Test</h3>
      <p>This is a test email sent at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}.</p>
      <p>If you see this email, SMTP is configured correctly.</p>
    </body>
    </html>
    """
    msg.attach(MIMEText(body, 'html'))

    try:
        # Try STARTTLS first
        with smtplib.SMTP(smtp_server, smtp_port, timeout=30) as server:
            server.ehlo()
            server.starttls(context=ssl.create_default_context())
            server.login(sender, app_password)
            server.send_message(msg)
        logging.info('✅ Test email sent successfully via STARTTLS.')
        return True
    except Exception as e1:
        logging.warning(f"STARTTLS send failed: {e1}. Trying SMTP_SSL on 465...")
        try:
            # Fallback to SSL port
            with smtplib.SMTP_SSL(smtp_server, 465, context=ssl.create_default_context(), timeout=30) as server:
                server.login(sender, app_password)
                server.send_message(msg)
            logging.info('✅ Test email sent successfully via SMTP_SSL.')
            return True
        except Exception as e2:
            logging.error(f"❌ Failed to send test email: {e2}")
            return False


if __name__ == '__main__':
    ok = send_test_email()
    print('RESULT:', 'SUCCESS' if ok else 'FAIL')


