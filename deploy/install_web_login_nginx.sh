#!/usr/bin/env bash
# Run on the cloud host as root after publishing the matching API files.
set -euo pipefail
if [[ ${EUID} -ne 0 ]]; then
  echo 'Run this reviewed script as root on the Work Anywhere cloud host.' >&2
  exit 1
fi
source_config=${1:?Usage: install_web_login_nginx.sh /path/to/reviewed/996.nginx}
active_config=/etc/nginx/sites-available/voiceide-996
publish_template=/usr/local/share/workanywhere-publisher/996.nginx
[[ -f "$source_config" && -f "$active_config" && -f "$publish_template" ]]
# Ensure the API is staged before enabling auth_request; this contains no credentials.
python3 - <<'PY'
import urllib.request
with urllib.request.urlopen('http://127.0.0.1:18996/login', timeout=5) as response:
    assert response.status == 200 and b'id="loginForm"' in response.read(), 'Publish the matching API first'
PY
backup_dir=$(mktemp -d /opt/voice-ide-backups/web-login-XXXXXXXX)
cp -a "$active_config" "$backup_dir/active.nginx"
cp -a "$publish_template" "$backup_dir/publisher.nginx"
rollback() {
  trap - ERR
  cp -a "$backup_dir/active.nginx" "$active_config"
  cp -a "$backup_dir/publisher.nginx" "$publish_template"
  if nginx -t; then systemctl reload nginx; fi
  echo "Configuration switch failed; restored files from $backup_dir" >&2
  exit 1
}
trap rollback ERR
install -o root -g root -m 0644 "$source_config" "$publish_template"
install -o root -g root -m 0644 "$source_config" "$active_config"
nginx -t
systemctl reload nginx
# Test the local HTTPS listener, including the normal certificate verification.
# No password or session is needed for these checks.
status=$(curl --max-time 10 --silent --show-error --output /dev/null --write-out '%{http_code}' --resolve 996.oridock.com:443:127.0.0.1 https://996.oridock.com/login)
[[ "$status" == 200 ]]
status=$(curl --max-time 10 --silent --show-error --output /dev/null --write-out '%{http_code}' --resolve 996.oridock.com:443:127.0.0.1 https://996.oridock.com/api/health)
[[ "$status" == 401 ]]
status=$(curl --max-time 10 --silent --show-error --output /dev/null --write-out '%{http_code}' --resolve 996.oridock.com:443:127.0.0.1 https://996.oridock.com/)
[[ "$status" == 303 ]]
trap - ERR
echo "Browser login enabled. Configuration rollback copies: $backup_dir"
