FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /manager
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 manager
COPY --chown=10001:10001 manager.py .
USER 10001:10001
EXPOSE 8081
CMD ["gunicorn", "--bind=0.0.0.0:8081", "--workers=1", "--threads=4", "--timeout=30", "--access-logfile=-", "--error-logfile=-", "manager:app"]
