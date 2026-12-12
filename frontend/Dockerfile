# syntax=docker/dockerfile:1
# VeriSearch web: Vite build served by nginx, which also proxies /api to the API
# container with buffering off so server-sent events stream through unchanged.
FROM node:24-slim AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.29-alpine
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
