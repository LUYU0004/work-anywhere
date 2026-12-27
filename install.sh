#!/usr/bin/env bash
set -eu
umask 077

# Only the Connect bundle enables the macOS client.
connect_build=0
platform=$(uname -s)
if [[ "$platform" == Darwin && "$connect_build" == 1 ]]; then
    export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:$HOME/.local/bin:$HOME/.npm-global/bin"
elif [[ "$platform" != Linux ]]; then
    echo '请在运行 Agent 的 Linux 机器上安装 Work Anywhere。' >&2
    exit 1
fi

if [[ "$connect_build" == 1 ]]; then
    wa_data_dir="$HOME/.local/share/workanywhere-connect"
else
    wa_data_dir="$HOME/.local/share/workanywhere-personal"
fi
wa_runtime="$wa_data_dir/runtime"

check_python() {
    "$1" -I -c 'import sqlite3, ssl, sys, zlib; sys.exit(sys.version_info < (3, 10))' 2>/dev/null
}

verify_sha256() {
    local file=$1 expected=$2 actual=""
    if command -v sha256sum >/dev/null 2>&1; then
        actual=$(sha256sum "$file" 2>/dev/null | awk '{print $1}' || true)
    fi
    if [[ -z "$actual" ]] && command -v shasum >/dev/null 2>&1; then
        actual=$(shasum -a 256 "$file" 2>/dev/null | awk '{print $1}' || true)
    fi
    if [[ -z "$actual" ]] && command -v openssl >/dev/null 2>&1; then
        actual=$(openssl dgst -sha256 "$file" 2>/dev/null | awk '{print $NF}' || true)
    fi
    [[ "$actual" == "$expected" ]]
}

ensure_private_dir() {
    local dir=$1
    if [[ -L "$dir" ]]; then
        echo "运行环境目录不能是符号链接：$dir" >&2
        exit 1
    fi
    mkdir -p "$dir"
    if [[ -L "$dir" || ! -d "$dir" || ! -O "$dir" ]]; then
        echo "运行环境目录需要当前用户独占：$dir" >&2
        exit 1
    fi
    chmod 700 "$dir"
}

tmp=$(mktemp -d "${TMPDIR:-/tmp}/workanywhere.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT

python=""
for candidate in \
    "$wa_runtime/bin/python3" \
    python3 python3.14 python3.13 python3.12 python3.11 python3.10
do
    if check_python "$candidate"; then
        python=$candidate
        break
    fi
done

if [[ -z "$python" ]]; then
    arch=$(uname -m)
    py_tag="20261215"
    py_ver="cpython-3.13.18"
    py_target=""
    py_sha256=""
    case "$platform:$arch" in
        Darwin:arm64|Darwin:aarch64)
            py_target="aarch64-apple-darwin"
            py_sha256="d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8"
            ;;
        Darwin:x86_64)
            py_target="x86_64-apple-darwin"
            py_sha256="f42a1c210e73a27dcbecb5bafc0ef6733b5d9f2606c73fc714ecef3e3428cfc0"
            ;;
        Linux:x86_64|Linux:amd64)
            py_target="x86_64-unknown-linux-gnu"
            py_sha256="ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7"
            ;;
        Linux:aarch64|Linux:arm64)
            py_target="aarch64-unknown-linux-gnu"
            py_sha256="6ba18019c976442543df14609e3c8d32943a85dff417900cea3fc9290a61748d"
            ;;
        *)
            echo "当前架构（$platform/$arch）暂不支持自动下载独立 Python，请手动安装 Python 3.10+ 后重试。" >&2
            exit 1
            ;;
    esac
    if ! command -v curl >/dev/null 2>&1 || ! command -v tar >/dev/null 2>&1; then
        echo '未检测到 Python 3.10+，且缺少 curl 或 tar 无法自动准备独立运行环境。请安装后重试。' >&2
        exit 1
    fi
    ensure_private_dir "$HOME/.local"
    ensure_private_dir "$HOME/.local/share"
    ensure_private_dir "$wa_data_dir"
    if [[ -L "$wa_runtime" ]]; then
        echo "运行环境目录不能是符号链接：$wa_runtime" >&2
        exit 1
    fi
    py_url="https://github.com/astral-sh/python-build-standalone/releases/download/${py_tag}/${py_ver}+${py_tag}-${py_target}-install_only_stripped.tar.gz"
    echo '未检测到 Python 3.10+，正在自动下载独立 Python 运行环境（不影响系统环境）…'
    if ! curl -fsSL "$py_url" -o "$tmp/python.tar.gz"; then
        echo '自动下载独立 Python 失败，请检查网络连接（需访问 github.com），或手动安装 Python 3.10+ 后重试。' >&2
        exit 1
    fi
    if ! verify_sha256 "$tmp/python.tar.gz" "$py_sha256"; then
        echo '独立 Python 运行环境校验失败，已中止安装。请重试。' >&2
        exit 1
    fi
    mkdir -p "$tmp/py"
    tar -xzf "$tmp/python.tar.gz" -C "$tmp/py"
    if [[ ! -x "$tmp/py/python/bin/python3" ]]; then
        echo '独立 Python 运行环境不完整，请重试。' >&2
        exit 1
    fi
    rm -rf -- "$wa_runtime"
    mv "$tmp/py/python" "$wa_runtime"
    chmod 700 "$wa_runtime"
    if ! check_python "$wa_runtime/bin/python3"; then
        echo '独立 Python 运行环境无法启动，请手动安装 Python 3.10+ 后重试。' >&2
        exit 1
    fi
    python="$wa_runtime/bin/python3"
fi

# Source checkout only. The release builder replaces this block with an embedded archive.
if [[ -z "${BASH_SOURCE[0]:-}" ]]; then
    echo '这是源码入口。请下载发布包 workanywhere-install.sh，或在仓库目录执行 bash install.sh。' >&2
    exit 1
fi
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
"$python" -I "$repo/scripts/build_installer.py" --archive "$tmp/workanywhere.pyz"
# End of source checkout block.

"$python" -I "$tmp/workanywhere.pyz" install "$@"
