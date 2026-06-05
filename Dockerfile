FROM python:3.12-slim

WORKDIR /app

# Install dependencies first (cached layer unless requirements.txt changes)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY app/      ./app/
COPY frontend/ ./frontend/
COPY run.py    .

# Pre-create persistent directories so volume mounts work correctly
RUN mkdir -p /app/data /app/uploads

EXPOSE 8000

# Use uvicorn directly (no reload in container)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
