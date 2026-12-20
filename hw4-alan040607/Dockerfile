FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY common/ common/

FROM base AS orders
COPY orders/ orders/
USER 10001
CMD ["uvicorn", "orders.api:app", "--host", "0.0.0.0", "--port", "8081"]

FROM base AS payments
COPY payments/ payments/
USER 10001
CMD ["uvicorn", "payments.api:app", "--host", "0.0.0.0", "--port", "8082"]

FROM base AS tests
COPY requirements-test.txt .
RUN pip install --no-cache-dir -r requirements-test.txt
COPY orders/ orders/
COPY payments/ payments/
COPY tests/ tests/
USER 10001
CMD ["python", "-m", "pytest", "-v", "-p", "no:cacheprovider", "tests"]
