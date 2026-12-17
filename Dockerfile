FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && addgroup --system appgroup \
 && adduser --system --ingroup appgroup appuser \
 && mkdir -p /app/data \
 && chown -R appuser:appgroup /app
COPY --chown=appuser:appgroup . .
USER appuser
EXPOSE 5000
CMD ["python","app.py"]
