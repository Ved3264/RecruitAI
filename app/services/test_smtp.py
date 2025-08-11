import smtplib
import socket
from email.message import EmailMessage
import os
from dotenv import load_dotenv

load_dotenv()
EMAIL_HOST = os.getenv("EMAIL_HOST")
EMAIL_PORT = int(os.getenv("EMAIL_PORT"))
EMAIL_USERNAME = os.getenv("EMAIL_USERNAME")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")

print(f"EMAIL_HOST: {EMAIL_HOST}")
print(f"EMAIL_PORT: {EMAIL_PORT}")
print(f"EMAIL_USERNAME: {EMAIL_USERNAME}")

msg = EmailMessage()
msg["Subject"] = "Test Email"
msg["From"] = EMAIL_USERNAME
msg["To"] = "pved81034@gmail.com"
msg.set_content("This is a test email.")

try:
    print(f"Resolving {EMAIL_HOST} to IPv4 address")
    ip_address = socket.getaddrinfo(EMAIL_HOST, EMAIL_PORT, socket.AF_INET)[0][4][0]
    print(f"Resolved {EMAIL_HOST} to {ip_address}")
    print(f"Connecting to {ip_address}:{EMAIL_PORT}")
    with smtplib.SMTP(ip_address, EMAIL_PORT) as smtp:
        print("Starting TLS")
        smtp.starttls()
        print(f"Logging in as {EMAIL_USERNAME}")
        smtp.login(EMAIL_USERNAME, EMAIL_PASSWORD)
        print("Sending email")
        smtp.send_message(msg)
    print("Email sent successfully")
except Exception as e:
    print(f"Failed to send email: {str(e)}")
    raise