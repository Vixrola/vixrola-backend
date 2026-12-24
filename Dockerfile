FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -m app
COPY app.py .
COPY site ./site
USER app
ENV PORT=8080
CMD ["sh","-c","exec uvicorn app:app --host 0.0.0.0 --port ${PORT} --workers 1 --no-access-log"]
