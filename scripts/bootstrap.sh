#!/usr/bin/env bash
# Creates .env from .env.example with freshly generated secrets (idempotent: never overwrites).
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -f .env ]]; then
  echo ".env already exists - leaving it untouched."
  exit 0
fi

python3 - <<'EOF'
import base64, os, secrets, re
src = open(".env.example").read()
values = {
    "SECRET_KEY": secrets.token_urlsafe(48),
    "ENCRYPTION_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(),
    "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
    "REDIS_PASSWORD": secrets.token_urlsafe(24),
}
for key, val in values.items():
    src = re.sub(rf"^{key}=.*$", f"{key}={val}", src, flags=re.M)
open(".env", "w").write(src)
os.chmod(".env", 0o600)
print("Created .env with generated secrets.")
EOF
