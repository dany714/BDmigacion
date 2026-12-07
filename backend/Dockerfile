FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
WORKDIR /service
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 appuser && mkdir /data && chown appuser /data
COPY app ./app
COPY scripts ./scripts
# Deterministic public-data training. A failed download or failed integrity
# check prevents an unverified new image from replacing the running one.
RUN python scripts/train_public_columns.py --output /service/app/models
USER appuser
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--workers","1"]
