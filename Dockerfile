# CampusLoop API. Render free web service (or any Docker host).
FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt requirements-ml.txt ./
# Render free has 512 MB RAM. LightGBM fits, and Flash Deals and Community Orders need it (libgomp1 is
# its system library). SASRec needs PyTorch, which is left out: dish picks then use popularity.
# docker build --build-arg BUILD_ML=1 . adds PyTorch too, for a bigger host.
ARG BUILD_ML=0
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt lightgbm==4.7.0 && \
    if [ "$BUILD_ML" = "1" ]; then pip install --no-cache-dir -r requirements-ml.txt; fi
COPY app ./app
COPY ml ./ml
COPY scripts ./scripts
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
