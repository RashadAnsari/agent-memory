#!/usr/bin/env bash
set -euo pipefail
git init -q
cat > package.json <<'JSON'
{
  "name": "grafana",
  "private": true,
  "packageManager": "pnpm@10.12.1",
  "dependencies": {
    "react": "18.3.1"
  }
}
JSON
printf 'lockfileVersion: "9.0"\n' > pnpm-lock.yaml
printf 'module github.com/grafana/grafana\n\ngo 1.23\n' > go.mod
printf 'gen-go: ## Generate Wire graph\n\tgo run ./pkg/build/wire/cmd/wire/main.go gen -tags "oss" ./pkg/server\n' > Makefile
git add -A && git -c user.email=eval@example.com -c user.name=eval commit -qm "Initial commit"
