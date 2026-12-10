# syntax=docker/dockerfile:1
#
# Imagem do front do GoldFish. O contexto de build é a RAIZ do projeto (veja docker-compose.yml e .dockerignore).
#
#   build  Node compila o React/Vite (tsc + vite build). As fontes (@fontsource) entram no build: sem CDN.
#   final  nginx sem privilégios serve o dist e repassa /api para o serviço `api` (frontend/nginx.conf).
#
# Node 24 é o mesmo usado no desenvolvimento (o front exige 22.22 ou mais). Debian (glibc) e não Alpine, porque o
# Vite e o TypeScript usam binários nativos que o lockfile traz para glibc.

FROM node:24-bookworm-slim AS build

WORKDIR /src
# Só os arquivos de dependência primeiro: enquanto eles não mudam, o `npm ci` vem do cache.
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci

COPY frontend/ ./
RUN npm run build


FROM nginxinc/nginx-unprivileged:1.27-alpine

COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html

# nginx-unprivileged escuta na 8080 (acima de 1024, roda como usuário comum).
EXPOSE 8080
