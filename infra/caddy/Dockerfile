# syntax=docker/dockerfile:1
# Builds the PWA and serves it with Caddy (HTTPS + reverse proxy to the API).
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Rebuild Caddy so that vulnerable Go dependencies can be bumped without
# waiting for an upstream release (Trivy blocks HIGH/CRITICAL findings).
FROM caddy:2-builder-alpine AS caddy
# --replace pins non-module deps (no blank import); bump when Trivy reports a fixed version.
RUN xcaddy build --with github.com/klauspost/compress@v1.20.2 \
    --replace golang.org/x/net=golang.org/x/net@v0.64.0

FROM caddy:2-alpine
RUN apk upgrade --no-cache
COPY --from=caddy /usr/bin/caddy /usr/bin/caddy
COPY infra/caddy/Caddyfile /etc/caddy/Caddyfile
COPY --from=web /web/dist /srv/www
