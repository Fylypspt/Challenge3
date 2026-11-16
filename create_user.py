import getpass
import sqlite3

from core.auth import password_hash
from core.database import add_user, create_tables

ROLES = ("operator", "manager")
MIN_PASSWORD_LENGTH = 8


def main() -> None:
    create_tables()

    username = input("Username: ").strip()
    if not username:
        print("The username can't be empty")
        return

    role = input("Role (operator or manager): ").strip().lower()
    if role not in ROLES:
        print("The role must be operator or manager")
        return

    password = getpass.getpass("Password: ")
    if len(password) < MIN_PASSWORD_LENGTH:
        print(f"The password needs at least {MIN_PASSWORD_LENGTH} characters")
        return
    if getpass.getpass("Password again: ") != password:
        print("The passwords are not the same")
        return

    try:
        add_user(username, password_hash.hash(password), role)
    except sqlite3.IntegrityError:
        print(f"There is already a user called {username}")
        return
    print(f"Made {role} {username}")


if __name__ == "__main__":
    main()
