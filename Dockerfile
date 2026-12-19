# Stage 1: Build Web Command Center
FROM node:22-slim AS web-builder
WORKDIR /app/web
COPY web/package.json web/package-lock.json* ./
RUN npm ci || npm install
COPY web/ ./
RUN npm run build

# Stage 2: Python Runtime
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY pyproject.toml README.md LICENSE ./
COPY src/ ./src/
COPY --from=web-builder /app/web/dist ./web/dist

RUN pip install --no-cache-dir .

EXPOSE 8420
CMD ["skybot", "serve", "--host", "0.0.0.0", "--port", "8420", "--driver", "virtual"]
