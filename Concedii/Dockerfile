FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py excel_import.py pdf_export.py ./
COPY fonts ./fonts
COPY templates ./templates
COPY static ./static
COPY data/initial_2026.json ./data/initial_2026.json

EXPOSE 5000
CMD ["waitress-serve", "--listen=0.0.0.0:5000", "--threads=8", "app:app"]
