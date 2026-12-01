#!/usr/bin/env bash
set -euo pipefail
git init -q
cat > package.json <<'JSON'
{
  "name": "orders-web",
  "private": true,
  "packageManager": "pnpm@9.15.0",
  "dependencies": {
    "react": "^19.0.0"
  }
}
JSON
printf 'lockfileVersion: "9.0"\n' > pnpm-lock.yaml
git add -A && git -c user.email=eval@example.com -c user.name=eval commit -qm "Switch from Yarn to pnpm"
