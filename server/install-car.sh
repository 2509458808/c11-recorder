#!/usr/bin/env bash
set -euo pipefail

# Install the menu entry point; no service, port or account data is changed.
if [[ "$(id -u)" -ne 0 ]]; then
    echo "请执行：sudo bash server/install-car.sh [systemd|docker-http|docker-https]" >&2
    exit 1
fi
backend="${1:-systemd}"
case "$backend" in
    systemd|docker-http|docker-https) ;;
    *) echo "服务方式只能是 systemd、docker-http 或 docker-https。" >&2; exit 1 ;;
esac
if [[ "$#" -gt 1 ]]; then
    echo "只接受一个服务方式参数。" >&2
    exit 1
fi
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
if [[ ! -f "$project_root/server/accounts.py" ]]; then
    echo "找不到 server/accounts.py，请从完整服务器更新包安装。" >&2
    exit 1
fi
command -v python3 >/dev/null || { echo "请先安装 python3。" >&2; exit 1; }
target=/usr/local/bin/car
if [[ -e "$target" || -L "$target" ]]; then
    if [[ -L "$target" ]] || ! grep -qx '# C11 CAR PANEL' "$target"; then
        echo "$target 已被其他程序使用，未覆盖。" >&2
        exit 1
    fi
fi
temporary="$(mktemp)"
trap 'rm -f -- "$temporary"' EXIT
{
    printf '%s\n' '#!/usr/bin/env bash' '# C11 CAR PANEL' 'set -euo pipefail'
    printf 'project_root=%q\n' "$project_root"
    printf 'backend=%q\n' "$backend"
    cat <<'WRAPPER'
if [[ "$(id -u)" -ne 0 ]]; then
    exec sudo -- "$0" "$@"
fi
cd -- "$project_root"
export PYTHONUTF8=1
exec python3 -m server.accounts --backend "$backend" "$@"
WRAPPER
} > "$temporary"
install -d -m 755 /usr/local/bin
install -m 755 -- "$temporary" "$target"
echo "安装完成。服务器任意目录输入 car 即可打开车辆管理面板。"
echo "当前服务方式：$backend。账户管理仍使用原账户文件，端口不变。"
