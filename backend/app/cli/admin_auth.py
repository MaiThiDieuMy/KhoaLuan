from __future__ import annotations

import argparse
import getpass

from app.core.admin_auth import hash_password


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate an admin password hash without printing the password.")
    parser.add_argument("command", choices=["hash-password"])
    args = parser.parse_args()
    if args.command == "hash-password":
        first = getpass.getpass("New admin password: ")
        second = getpass.getpass("Repeat admin password: ")
        if first != second:
            raise SystemExit("Passwords do not match.")
        try:
            print(f"ADMIN_PASSWORD_HASH={hash_password(first)}")
        except ValueError as error:
            raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
