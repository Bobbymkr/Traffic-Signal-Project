# Adaptive Traffic Signal Timer - Production Dockerfile
# ===================================================

# Use Python 3.14 slim image for smaller size
# (3.15 has no onnxruntime wheels yet — bump only when deps ship 3.15 wheels)
FROM python:3.14-slim

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Set working directory
WORKDIR /app

# Install system dependencies
# NOTE: libgl1 (not libgl1-mesa-glx) — the -mesa-glx transitional package was
# removed in Debian 13 trixie (current python:3.11-slim base); it fails apt
# with exit 100. libgl1 is the replacement for OpenCV headless/video deps.
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    make \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    libgthread-2.0-0 \
    libavcodec-dev \
    libavformat-dev \
    libavutil-dev \
    libswscale-dev \
    libv4l-dev \
    libxvidcore-dev \
    libvpx-dev \
    pkg-config \
    wget \
    curl \
    git \
    supervisor \
    nginx \
    redis-tools \
    htop \
    iotop \
    net-tools \
    iproute2 \
    ufw \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN useradd -m -u 1000 appuser

# Copy project metadata + code first: the editable install reads
# readme/LICENSE from pyproject and packages from src/ — none exist yet
# if only pyproject.toml is copied (fatal: 'src' does not exist).
COPY pyproject.toml README.md LICENSE ./
COPY src/ ./src/
RUN pip install --upgrade pip && \
    pip install torch --index-url https://download.pytorch.org/whl/cpu && \
    pip install -e ".[prod,ui,cv]"

# Copy application code
COPY configs/ ./configs/
COPY scripts/ ./scripts/

# Create necessary directories
RUN mkdir -p /app/logs /app/data /app/models /app/uploads /app/static /app/cache

# Set permissions
RUN chown -R appuser:appuser /app

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/api/v1/health || exit 1

# Switch to non-root user
USER appuser

# Expose ports
EXPOSE 8000 8501 9090

# Default command - single worker keeps shared NTCIP adapter state deterministic
CMD ["uvicorn", "adaptive_traffic.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
