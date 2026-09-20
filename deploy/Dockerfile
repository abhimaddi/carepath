FROM golang:1.26-alpine AS ans-build
WORKDIR /src
COPY tools/ansbridge/go.mod tools/ansbridge/go.sum ./
RUN go mod download
COPY tools/ansbridge/ ./
RUN CGO_ENABLED=0 go build -o /ansbridge .

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend
WORKDIR /app
COPY backend/requirements.lock.txt /app/backend/requirements.lock.txt
RUN pip install --no-cache-dir -r backend/requirements.lock.txt && useradd --uid 10001 --create-home carepath
COPY backend/ /app/backend/
COPY --from=ans-build /ansbridge /usr/local/bin/ansbridge
USER carepath
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
