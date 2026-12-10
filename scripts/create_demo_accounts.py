#!/usr/bin/env python3
"""Create the three demo sign-in accounts for classmates and graders (plan1.1 S6).

    demo.crc@trialmatch.demo    Demo Coordinator     crc
    demo.pi@trialmatch.demo     Demo Investigator    pi
    demo.admin@trialmatch.demo  Demo Administrator   admin

Passwords are generated (20 characters, `secrets`) and written ONLY to data/demo-sign-ins.txt (mode 600, git-ignored),
one line per role: `role: email | password`. They are never printed. Accounts that already exist are skipped; with
--rotate they get a new password and all their sessions are revoked. Every create/rotate is audited (without the
password). Uses the configured workflow store (Supabase by default; SQLite with DATABASE_MODE=sqlite_demo).

    python scripts/create_demo_accounts.py [--rotate]
"""
import argparse, json, os, secrets, string, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv  # noqa: E402
load_dotenv(ROOT / '.env')
from app import store  # noqa: E402

DEMO = [('demo-crc', 'demo.crc@trialmatch.demo', 'Demo Coordinator', 'crc'),
        ('demo-pi', 'demo.pi@trialmatch.demo', 'Demo Investigator', 'pi'),
        ('demo-admin', 'demo.admin@trialmatch.demo', 'Demo Administrator', 'admin')]
ALPHABET = string.ascii_letters + string.digits


def new_password():
    return ''.join(secrets.choice(ALPHABET) for _ in range(20))


def read_file(path):
    out = {}
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            if ': ' in line and ' | ' in line:
                role, rest = line.split(': ', 1)
                out[role] = rest
    return out


def write_file(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.part')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write('# TrialMatch AI demo sign-ins (synthetic data only). Share with the class; never reuse these passwords.\n')
        for role in ('crc', 'pi', 'admin'):
            if role in lines:
                f.write(f'{role}: {lines[role]}\n')
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def run(rotate=False, path=None):
    """Returns {'created': [...], 'rotated': [...], 'skipped': [...], 'file': path}. Never returns passwords."""
    path = Path(path or store.DATA / 'demo-sign-ins.txt')
    lines = read_file(path)
    result = {'created': [], 'rotated': [], 'skipped': [], 'file': str(path)}
    with store.db(True) as con:
        for uid, email, name, role in DEMO:
            row = con.execute('SELECT id, role FROM users WHERE email=?', (email,)).fetchone()
            if row is None:
                pwd = new_password()
                con.execute('INSERT INTO users VALUES(?,?,?,?,?,?,?)', (uid, email, name, role, 1, store.password_hash(pwd), 'Never'))
                store.audit(con, 'system', 'Demo account created', role, json.dumps({'email': email, 'role': role}), 'access')
                lines[role] = f'{email} | {pwd}'; result['created'].append(email)
            elif rotate:
                if row['role'] != role:
                    raise SystemExit(f'{email} exists with role {row["role"]}, expected {role}; fix it in User management first')
                pwd = new_password()
                con.execute('UPDATE users SET hash=?, active=1 WHERE id=?', (store.password_hash(pwd), row['id']))
                con.execute('DELETE FROM sessions WHERE user_id=?', (row['id'],))
                store.audit(con, 'system', 'Demo account password rotated', role, json.dumps({'email': email, 'sessions_revoked': True}), 'access')
                lines[role] = f'{email} | {pwd}'; result['rotated'].append(email)
            else:
                result['skipped'].append(email)
        if result['created'] or result['rotated']:
            write_file(path, lines)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--rotate', action='store_true', help='give existing demo accounts new passwords (revokes their sessions)')
    ap.add_argument('--file', help='where to write the sign-ins (default: data/demo-sign-ins.txt)')
    a = ap.parse_args(argv)
    r = run(rotate=a.rotate, path=a.file)
    for k in ('created', 'rotated', 'skipped'):
        if r[k]:
            print(f'{k.capitalize()}: ' + ', '.join(r[k]))
    if r['created'] or r['rotated']:
        print(f"Sign-ins written to {r['file']} (private; not printed here).")
    elif r['skipped'] and not Path(r['file']).exists():
        print('The accounts exist but the sign-in file is missing; run again with --rotate to set new passwords.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
