import sqlite3
from werkzeug.security import generate_password_hash

conn = sqlite3.connect("database/logiclens.db")
cursor = conn.cursor()

email = input("Enter your registered email: ")
new_password = input("Enter your new password: ")

hashed_password = generate_password_hash(new_password)

cursor.execute(
    "UPDATE users SET password_hash = ? WHERE email = ?",
    (hashed_password, email)
)

if cursor.rowcount == 1:
    conn.commit()
    print("Password reset successful!")
else:
    print("Email not found!")

conn.close()