FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN useradd --create-home --shell /bin/sh appuser

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY prompts/ ./prompts/
COPY src/ ./src/

RUN chown -R appuser:appuser /app
USER appuser

CMD ["python", "-m", "src.bot"]
