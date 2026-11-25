# NusaCarbon web app (React, built with Vite, served by nginx). Port 8082.
# Build from the frontend folder:  docker build -t nusacarbon-web frontend
# nginx serves the built files and forwards /api (and /docs, /check) to the API container, so the browser
# talks to one origin and no CORS is needed. Where the API lives is set with API_UPSTREAM (default api:8081).
FROM node:22-slim AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
ENV API_UPSTREAM=api:8081 NGINX_ENVSUBST_FILTER=^API_
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8082
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD wget -qO- http://127.0.0.1:8082/healthz >/dev/null || exit 1
