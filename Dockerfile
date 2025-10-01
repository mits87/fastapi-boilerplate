# Use Python base image
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    API_PORT=8000 \
    PYTHONPATH=/app

# Set working directory
WORKDIR /app

# Install system dependencies (Linux version)
RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils \
    tesseract-ocr \
    libmagic-dev \
    build-essential \
    pkg-config \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Install Python build tools
RUN pip install --upgrade pip setuptools wheel

# Copy requirements (create inline for simplicity)
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade -r requirements.txt

# Copy project files
COPY src/ ./src/

EXPOSE ${API_PORT}

# Default command
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", API_PORT]
