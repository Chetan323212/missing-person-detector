import os
import smtplib
from dotenv import load_dotenv

load_dotenv()

GMAIL_USER = os.getenv('GMAIL_USER', '')
GMAIL_APP_PASSWORD = os.getenv('GMAIL_APP_PASSWORD', '')

print(f"Attempting to log into Google as: {GMAIL_USER}")
try:
    server = smtplib.SMTP('smtp.gmail.com', 587)
    server.set_debuglevel(1) # This will print out exactly what Google is saying
    server.starttls()
    server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
    print("\n✅ SUCCESS: Google accepted the password!")
    server.quit()
except Exception as e:
    print(f"\n❌ FAILED: Google rejected the password. Error: {e}")
    print("\nIf you see 'BadCredentials', it means 100% that Google does not recognize this email and password combination.")
