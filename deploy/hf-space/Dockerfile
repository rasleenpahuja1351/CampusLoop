# ML service for a Hugging Face Docker Space (free CPU). Build context = repo root:
#   copy this file and README.md into the Space repo together with ml/ and requirements-ml.txt
FROM python:3.12-slim
RUN useradd -m -u 1000 user
WORKDIR /home/user/app
COPY --chown=user requirements-ml.txt .
RUN pip install --no-cache-dir -r requirements-ml.txt
COPY --chown=user ml ./ml
USER user
ENV PYTHONUNBUFFERED=1
EXPOSE 7860
CMD ["uvicorn", "ml.service:app", "--host", "0.0.0.0", "--port", "7860"]
