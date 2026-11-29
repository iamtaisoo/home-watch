"""Gmail SMTP delivery with a persistent ambiguity guard."""
import hashlib
import json
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate
from .core import atomic_json


def send_report(state, recipients, subject, body, report_key, dry_run=False):
    if not recipients or any('\n' in x or '\r' in x or '@' not in x for x in recipients):
        raise ValueError('Explicit valid recipients are required')
    identity = os.environ.get('GMAIL_ADDRESS', '')
    password = os.environ.get('GMAIL_APP_PASSWORD', '').replace(' ', '')
    if not identity or not password:
        raise RuntimeError('Gmail sender/app password is not configured')
    path = state / 'deliveries' / (report_key + '.json')
    if path.exists():
        previous = json.loads(path.read_text())
        if previous['state'] == 'accepted':
            return previous
        if previous['state'] == 'sending_or_ambiguous':
            raise RuntimeError('Previous SMTP delivery is ambiguous; check Sent before retrying')
    msg = EmailMessage()
    msg['From'] = identity
    msg['To'] = ', '.join(recipients)
    msg['Subject'] = subject
    msg['Date'] = formatdate(localtime=False)
    digest = hashlib.sha256(report_key.encode()).hexdigest()[:24]
    msg['Message-ID'] = f'<home-watch-{digest}@{identity.split("@")[1]}>'
    msg.set_content(body)
    if dry_run:
        return {'state': 'dry_run', 'message_id': msg['Message-ID']}
    record = {'state': 'sending_or_ambiguous', 'message_id': msg['Message-ID'],
              'subject': subject, 'recipients': recipients}
    with smtplib.SMTP_SSL('smtp.gmail.com', 465, context=ssl.create_default_context(), timeout=45) as smtp:
        smtp.login(identity, password)
        # Save before DATA. If process/network fails afterward, never silently resend.
        atomic_json(path, record)
        refused = smtp.send_message(msg)
        if refused:
            raise RuntimeError('SMTP rejected one or more recipients; inspect delivery before retry')
    record['state'] = 'accepted'
    record['note'] = 'Gmail SMTP accepted; recipient inbox delivery is not independently confirmed'
    atomic_json(path, record)
    return record
