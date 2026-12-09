# Build from the repository root:  docker build -f webapp/Dockerfile -t eos-web .
FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "sqlalchemy>=2" "psycopg[binary]>=3.1" fastapi uvicorn
COPY ecl_inventory ./ecl_inventory
COPY webapp ./webapp
ENV PORT=8080
CMD ["sh", "-c", "uvicorn webapp.server:app --host 0.0.0.0 --port ${PORT}"]
