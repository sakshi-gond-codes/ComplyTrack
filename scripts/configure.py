"""
Interactive MySQL configuration for ComplyTrack (called by setup.bat).

  1. Ask for MySQL host, port, username, password and database name
  2. Test the connection and check the MySQL version
  3. Create the database if it does not exist (utf8mb4)
  4. Save the settings to .env (never committed - listed in .gitignore)

Re-running keeps the existing .env unless you choose to change it.
It never drops or empties a database.

Non-interactive use:
  python scripts/configure.py --host 127.0.0.1 --port 3306 --user root --password secret --database complytrack --yes
"""

import argparse
import getpass
import os
import re
import secrets
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

# configure.py talks to MySQL directly with PyMySQL (no Django needed here).
try:
    import pymysql as MySQLdb  # noqa: N813
except Exception as _error:  # show the REAL reason instead of hiding it
    print("\n  ERROR: Could not load the PyMySQL driver:", repr(_error))
    print("  Activate the venv (venv\\Scripts\\activate) and run: pip install -r requirements.txt")
    sys.exit(2)

ENV_FILE = BASE_DIR / ".env"
DB_NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def read_env():
    values = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def ask(prompt, default=""):
    suffix = f" [{default}]" if default else ""
    value = input(f"  {prompt}{suffix}: ").strip()
    return value or default


def ask_yes_no(prompt, default=True):
    hint = "Y/n" if default else "y/N"
    value = input(f"  {prompt} ({hint}): ").strip().lower()
    if not value:
        return default
    return value in ("y", "yes")


def connect(host, port, user, password, database=None):
    kwargs = {"host": host, "port": int(port), "user": user, "password": password, "charset": "utf8mb4",
              "connect_timeout": 8}
    if database:
        kwargs["database"] = database
    return MySQLdb.connect(**kwargs)


def explain_error(error):
    code = error.args[0] if error.args else None
    hints = {
        1045: "Access denied - the username or password is wrong.",
        2003: "Cannot reach MySQL - is the MySQL server running? Check host and port.",
        2005: "Unknown MySQL host - check the host name.",
        1044: "This user cannot create databases. Create it manually or use the root user.",
    }
    return hints.get(code, str(error))


def test_and_create(cfg):
    try:
        conn = connect(cfg["DB_HOST"], cfg["DB_PORT"], cfg["DB_USER"], cfg["DB_PASSWORD"])
    except MySQLdb.Error as error:
        return False, explain_error(error)

    cursor = conn.cursor()
    cursor.execute("SELECT VERSION()")
    version = cursor.fetchone()[0]
    numbers = [int(n) for n in re.findall(r"\d+", version)[:3]]
    if "mariadb" in version.lower():
        print(f"  Connected to MariaDB {version}. ComplyTrack is built for MySQL 8; MariaDB 10.5+ usually works.")
    elif numbers < [8, 0, 11]:
        conn.close()
        return False, f"MySQL {version} is too old. Please install MySQL 8.0.11 or newer."
    else:
        print(f"  Connected to MySQL {version}.")

    name = cfg["DB_NAME"]
    try:
        cursor.execute(
            f"CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        print(f"  Database '{name}' is ready (created if it did not exist - existing data is kept).")
    except MySQLdb.Error as error:
        conn.close()
        return False, explain_error(error)
    conn.close()
    return True, ""


def write_env(cfg):
    lines = [
        "# ComplyTrack local settings - created by setup.bat / scripts/configure.py",
        "# Keep this file private. It is listed in .gitignore and must not be committed.",
        "DB_ENGINE=mysql",
        f"DB_HOST={cfg['DB_HOST']}",
        f"DB_PORT={cfg['DB_PORT']}",
        f"DB_NAME={cfg['DB_NAME']}",
        f"DB_USER={cfg['DB_USER']}",
        f"DB_PASSWORD={cfg['DB_PASSWORD']}",
        f"DJANGO_SECRET_KEY={cfg['DJANGO_SECRET_KEY']}",
        f"DJANGO_DEBUG={cfg.get('DJANGO_DEBUG', 'True')}",
        "",
    ]
    ENV_FILE.write_text("\n".join(lines), encoding="utf-8")
    try:
        os.chmod(ENV_FILE, 0o600)  # owner-only on Linux/macOS; ignored on Windows
    except OSError:
        pass
    print(f"  Saved settings to {ENV_FILE.name}")


def main():
    parser = argparse.ArgumentParser(description="Configure the ComplyTrack MySQL connection.")
    parser.add_argument("--host")
    parser.add_argument("--port")
    parser.add_argument("--user")
    parser.add_argument("--password")
    parser.add_argument("--database")
    parser.add_argument("--yes", action="store_true", help="Do not ask questions; use arguments/defaults.")
    args = parser.parse_args()

    existing = read_env()
    print("\n  ---- MySQL configuration ----")

    if existing.get("DB_NAME") and not any([args.host, args.port, args.user, args.password, args.database]):
        print(f"  Existing settings found: {existing.get('DB_USER')}@{existing.get('DB_HOST')}:"
              f"{existing.get('DB_PORT')} / database '{existing.get('DB_NAME')}'")
        if args.yes or ask_yes_no("Keep these settings?", True):
            ok, message = test_and_create(existing)
            if ok:
                return 0
            print(f"\n  Could not connect with the saved settings: {message}")
            if args.yes:
                return 1
            print("  Let's enter them again.\n")

    cfg = {
        "DB_HOST": args.host or existing.get("DB_HOST", "127.0.0.1"),
        "DB_PORT": args.port or existing.get("DB_PORT", "3306"),
        "DB_USER": args.user or existing.get("DB_USER", "root"),
        "DB_PASSWORD": args.password if args.password is not None else existing.get("DB_PASSWORD", ""),
        "DB_NAME": args.database or existing.get("DB_NAME", "complytrack"),
        "DJANGO_SECRET_KEY": existing.get("DJANGO_SECRET_KEY") or secrets.token_urlsafe(50),
        "DJANGO_DEBUG": existing.get("DJANGO_DEBUG", "True"),
    }

    for attempt in range(3):
        if not args.yes:
            cfg["DB_HOST"] = ask("MySQL host", cfg["DB_HOST"])
            cfg["DB_PORT"] = ask("MySQL port", cfg["DB_PORT"])
            cfg["DB_USER"] = ask("MySQL username", cfg["DB_USER"])
            password = getpass.getpass("  MySQL password (typing is hidden, press Enter to keep the current one): ")
            if password:
                cfg["DB_PASSWORD"] = password
            cfg["DB_NAME"] = ask("Database name", cfg["DB_NAME"])

        if not cfg["DB_PORT"].isdigit():
            print("  Port must be a number, e.g. 3306.")
        elif not DB_NAME_RE.match(cfg["DB_NAME"]):
            print("  Database name may contain only letters, numbers and underscore.")
        else:
            ok, message = test_and_create(cfg)
            if ok:
                write_env(cfg)
                return 0
            print(f"\n  ERROR: {message}")
        if args.yes:
            return 1
        print("  Please try again.\n" if attempt < 2 else "")

    print("  Configuration failed after 3 attempts. Check that MySQL is running and the password is correct.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
