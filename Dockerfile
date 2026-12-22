# CampusLoop API. Render free web service (or any Docker host).
FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt requirements-ml.txt ./
# Small image by default (Render free has 512 MB RAM; models run on the HF Space).
# docker build --build-arg BUILD_ML=1 . to bake SASRec/LightGBM in for ML_MODE=local
ARG BUILD_ML=0
RUN pip install --no-cache-dir -r requirements.txt && \
    if [ "$BUILD_ML" = "1" ]; then pip install --no-cache-dir -r requirements-ml.txt; fi
COPY app ./app
COPY ml ./ml
COPY scripts ./scripts
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
