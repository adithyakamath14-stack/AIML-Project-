"""
create_admin.py
---------------
Backup way to create an admin account. The normal way is the website's /setup page.
The password is typed privately and is never saved in a file or shown on screen.

Run from the project root:   python src/create_admin.py
"""

import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from app_store import Store  # noqa: E402

store = Store()
email = input("Admin email: ").strip()
password = getpass.getpass("Admin password (at least 8 characters, hidden as you type): ")
if password != getpass.getpass("Type the password again: "):
    sys.exit("The two passwords are different. Nothing was created.")
try:
    store.create_user(email, password, "Administrator", "admin")
except ValueError as error:
    sys.exit(str(error))
print(f"Admin account created for {email}. Log in on the website at /admin/login.")
