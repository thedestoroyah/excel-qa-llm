FROM --platform=linux/amd64 python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Hệ thống chấm truyền: --xlsx-dir --queries --output --openrouter-key --openrouter-model --openrouter-base-url
ENTRYPOINT ["python", "main.py"]
