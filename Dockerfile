# Backup system - Docker image
FROM python:3.11-slim

LABEL maintainer="backup-system"
LABEL description="FastAPI backup system for files and databases"

# Set working directory
WORKDIR /app

# Install system packages required for backup
RUN apt-get update && apt-get install -y \
    sshpass \
    rsync \
    nmap \
    postgresql-client \
    openssh-client \
    util-linux \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements.txt and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY app/ ./app/

# Copy .env file
COPY .env .env

# Create required directories
RUN mkdir -p logs backups config

# Copy startup script
COPY docker-entrypoint.sh /docker-entrypoint.sh
RUN chmod +x /docker-entrypoint.sh

# Expose port
EXPOSE 8301

# Set environment variables
ENV PYTHONUNBUFFERED=1

# Volumes for configuration and logs
VOLUME ["/app/config", "/app/logs", "/app/backups"]

# Startup command
ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8301"]
