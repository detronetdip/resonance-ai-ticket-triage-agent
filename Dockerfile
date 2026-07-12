FROM python:3.11-slim

WORKDIR /app
COPY requirements-apprunner.txt .
RUN pip install --no-cache-dir -r requirements-apprunner.txt

COPY app ./app

ENV PORT=8080
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
