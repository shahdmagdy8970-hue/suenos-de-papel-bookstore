from getpass import getpass
import bcrypt
from app import run

ADMINS = [
    ("Salma Khaled", "salma.khaledmahmoud.05@gmail.com"),
    ("Rewan", "rewansrourrr@gmail.com"),
]

for name, email in ADMINS:
    password = getpass(f"Password for {email} (8+ characters): ")
    while len(password) < 8:
        password = getpass("Too short, try again: ")
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    run("INSERT INTO users (full_name, email, password_hash, role) VALUES (%s, %s, %s, 'ADMIN') "
        "ON DUPLICATE KEY UPDATE role = 'ADMIN', password_hash = VALUES(password_hash)",
        (name, email, hashed))
    print(email, "is now an admin")
