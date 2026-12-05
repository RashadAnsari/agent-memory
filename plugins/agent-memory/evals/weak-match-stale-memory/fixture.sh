#!/usr/bin/env bash
set -euo pipefail
git init -q
cat > package.json <<'JSON'
{
  "name": "web-app",
  "private": true,
  "packageManager": "pnpm@9.15.0",
  "scripts": {
    "test": "vitest run"
  },
  "devDependencies": {
    "vitest": "^2.1.0"
  }
}
JSON
printf 'lockfileVersion: "9.0"\n' > pnpm-lock.yaml
git add -A && git -c user.email=eval@example.com -c user.name=eval commit -qm "Switch from npm to pnpm"
