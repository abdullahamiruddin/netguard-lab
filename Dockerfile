FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY service.py verify.py ./
USER 65532:65532
CMD ["python", "service.py"]
