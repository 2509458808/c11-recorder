"""Local vehicle account management. Passwords are never CLI arguments."""
import argparse
import getpass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sys
import subprocess
import tempfile

ITERATIONS = 600_000
ACCOUNT_PATTERN = re.compile(r'[A-Za-z0-9_.-]{1,64}\Z')


def create_record(password):
    # Shared by account management and authentication fixtures.
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise ValueError('Password must contain 8–128 characters')
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, ITERATIONS)
    return {'salt': salt.hex(), 'hash': digest.hex(), 'iterations': ITERATIONS}


def verify_password(password, record):
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        return False
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(record['salt']), record['iterations'])
    return hmac.compare_digest(digest.hex(), record['hash'])


def load_accounts(path):
    # Used by both the server entry point and the management CLI.
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(data, dict) or len(data) > 64:
        raise ValueError('Account file must contain at most 64 vehicles')
    for account, record in data.items():
        if (not ACCOUNT_PATTERN.fullmatch(account) or not isinstance(record, dict)
                or type(record.get('iterations')) is not int or record['iterations'] != ITERATIONS
                or not isinstance(record.get('salt'), str) or not re.fullmatch('[0-9a-f]{32}', record['salt'])
                or not isinstance(record.get('hash'), str) or not re.fullmatch('[0-9a-f]{64}', record['hash'])):
            raise ValueError('Invalid account file')
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Manage vehicle accounts; no action opens the car menu.')
    parser.add_argument('--file', default=os.environ.get('ACCOUNTS_FILE', '/opt/c11/accounts/accounts.json'))
    parser.add_argument('--backend', choices=('systemd', 'docker-http', 'docker-https'), default='systemd')
    parser.add_argument('action', nargs='?', default='panel', choices=('panel', 'create', 'list', 'password', 'delete'))
    parser.add_argument('account', nargs='?')
    args = parser.parse_args()
    panel = args.action == 'panel'
    while True:
        temporary = None
        try:
            action, account = args.action, args.account
            if panel:
                print('\n========== 车辆管理面板 ==========')
                print('1. 新增车辆账户\n2. 查看车辆账户\n3. 修改车辆密码\n4. 删除车辆账户\n5. 查看服务状态\n6. 重启服务，使账户变更生效\n0. 退出')
                print('服务方式：' + args.backend)
                choice = input('请输入选项 [0-6]：').strip()
                if choice == '0':
                    break
                if choice in ('5', '6'):
                    root = Path(__file__).resolve().parents[1]
                    if args.backend == 'systemd':
                        command = ['systemctl', 'status' if choice == '5' else 'restart', 'c11-recorder']
                        if choice == '5':
                            command.extend(['--no-pager', '--full'])
                    else:
                        compose = root / 'server' / ('compose.http.yaml' if args.backend == 'docker-http' else 'compose.yaml')
                        command = ['docker', 'compose', '--env-file', str(root/'server/.env'), '-f', str(compose)]
                        command.extend(['ps', 'recorder'] if choice == '5' else ['restart', 'recorder'])
                    result = subprocess.run(command, cwd=root, check=False)
                    if choice == '6':
                        print('服务已重启。' if result.returncode == 0 else '重启失败，请检查上方错误和服务方式。')
                    continue
                action = {'1': 'create', '2': 'list', '3': 'password', '4': 'delete'}.get(choice)
                if action is None:
                    print('无效选项，请输入 0–6。')
                    continue
                if action != 'list':
                    account = input('请输入车辆账户：').strip()
            path = Path(args.file)
            data = load_accounts(path) if path.exists() else {}
            if action == 'list':
                if panel:
                    print(f'\n车辆账户名列表（共 {len(data)} 个）')
                    if data:
                        for index, name in enumerate(sorted(data), 1):
                            print(f'{index}. {name}')
                    else:
                        print('暂无车辆账户。')
                    input('\n按回车返回菜单：')
                    continue
                print('\n'.join(sorted(data)) or '(no accounts)')
                break
            if not account or not ACCOUNT_PATTERN.fullmatch(account):
                raise ValueError('账户需为 1–64 位字母、数字、下划线、连字符或点。')
            if action == 'create' and account in data:
                raise ValueError('账户已存在；修改密码请选择选项 3 或 password 命令。')
            if action != 'create' and account not in data:
                raise ValueError('账户不存在。')
            if action == 'create' and len(data) >= 64:
                raise ValueError('最多支持 64 台车。')
            if action == 'delete':
                if panel and input('删除后该车不能登录。再次输入账户名确认：').strip() != account:
                    print('已取消删除。')
                    continue
                del data[account]
            else:
                password = getpass.getpass('密码（输入隐藏）：' if panel else 'Password: ') if sys.stdin.isatty() else sys.stdin.readline().rstrip('\r\n')
                repeated = getpass.getpass('再次输入密码：' if panel else 'Repeat password: ') if sys.stdin.isatty() else sys.stdin.readline().rstrip('\r\n')
                if password != repeated:
                    raise ValueError('两次输入的密码不一致。')
                data[account] = create_record(password)
            path.parent.mkdir(parents=True, exist_ok=True)
            # Preserve existing owner/group so a dedicated service can still read it.
            existing = path.stat() if path.exists() else None
            fd, temporary = tempfile.mkstemp(prefix='.accounts-', dir=path.parent)
            with os.fdopen(fd, 'w', encoding='utf-8') as output:
                json.dump(data, output, ensure_ascii=True, indent=2)
                output.write('\n')
                output.flush()
                os.fsync(output.fileno())
                if os.name == 'posix':
                    os.fchmod(output.fileno(), 0o640 if existing and existing.st_mode & 0o040 else 0o600)
                    if existing:
                        os.fchown(output.fileno(), existing.st_uid, existing.st_gid)
            os.replace(temporary, path)
            temporary = None
            print('保存成功。选择 6 重启服务后生效；重启会清空画面和登录会话。' if panel else 'Saved. Restart the recorder to apply changes.')
            if not panel:
                break
        except (EOFError, KeyboardInterrupt):
            if panel:
                print('\n已退出车辆管理面板。')
                break
            sys.exit(1)
        except (ValueError, OSError) as error:
            print(str(error), file=sys.stderr)
            if not panel:
                sys.exit(1)
        finally:
            if temporary:
                Path(temporary).unlink(missing_ok=True)
