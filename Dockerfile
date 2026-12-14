FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY rag ./rag
USER 10001:10001
CMD ["uvicorn","rag.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--limit-concurrency","32"]
