"""Create a strong owner-only admin password hash without storing plaintext.

Run: python3 -m scripts.admin_password
Paste the printed *hash* into ATLAS_ADMIN_PASSWORD_HASH in your private .env.
Never commit .env, send passwords in chat, or pass passwords as CLI arguments.
"""
from getpass import getpass
from app.admin_security import password_hash


def main() -> int:
    password = getpass('New Atlas owner password (16+ characters): ')
    repeat = getpass('Repeat owner password: ')
    if password != repeat:
        raise SystemExit('Passwords did not match')
    try:
        encoded = password_hash(password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print('ATLAS_ADMIN_PASSWORD_HASH=' + encoded)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
