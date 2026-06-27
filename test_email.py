import socket

print("Testing port 587...")
try:
    s = socket.create_connection(('smtp.gmail.com', 587), timeout=5)
    s.close()
    print("Port 587: OPEN ✓")
except Exception as e:
    print("Port 587: BLOCKED —", e)

print("Testing port 465...")
try:
    s = socket.create_connection(('smtp.gmail.com', 465), timeout=5)
    s.close()
    print("Port 465: OPEN ✓")
except Exception as e:
    print("Port 465: BLOCKED —", e)

print("\nTesting email send...")
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'landslide_project.settings')
django.setup()
from django.core.mail import send_mail
try:
    r = send_mail('LandslideAI Test', 'Test email working!', None, ['aleenaachuthan47@gmail.com'])
    print("Email SUCCESS:", r)
except Exception as e:
    print("Email ERROR:", type(e).__name__, "—", e)