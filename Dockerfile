FROM node:24-slim AS web
WORKDIR /src
COPY package*.json ./
RUN --mount=type=secret,id=ca,target=/etc/ssl/certs/ca-certificates.crt NODE_EXTRA_CA_CERTS=/etc/ssl/certs/ca-certificates.crt npm ci --no-audit --no-fund
COPY apps/web apps/web
COPY packages/contracts/schema.ts packages/contracts/schema.ts
RUN npm run build
FROM python:3.12-slim
WORKDIR /src
COPY requirements.txt .
RUN --mount=type=secret,id=ca,target=/etc/ssl/certs/ca-certificates.crt pip install --cert /etc/ssl/certs/ca-certificates.crt --no-cache-dir -r requirements.txt
COPY migrations migrations
COPY alembic.ini .
COPY apps/api apps/api
COPY fixtures fixtures
COPY --from=web /src/apps/web/dist apps/web/dist
RUN chmod -R a+rX /src
USER 65534
CMD ["uvicorn","apps.api.main:app","--host","0.0.0.0","--port","8765"]
