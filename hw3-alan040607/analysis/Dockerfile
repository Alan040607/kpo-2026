FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home appuser && mkdir /app/data && chown appuser /app/data
COPY analysis ./analysis
COPY common ./common
USER appuser
EXPOSE 8000
CMD ["uvicorn", "analysis.main:app", "--host", "0.0.0.0", "--port", "8000"]
