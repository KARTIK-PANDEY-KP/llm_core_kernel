# Deprecated: Inner-kernel Dockerfile
#
# This repo now builds a single image that contains both:
# - the desktop + VNC + core kernel API
# - the inner-kernel CRIU wrapper
#
# Build the combined image from the repo root Dockerfile instead:
#   docker build -f ../../Dockerfile -t brain ../..
#
# If you only want the inner-kernel stage:
#   docker build -f ../../Dockerfile --target inner-kernel -t inner-kernel-criu ../..

# Inner Kernel with CRIU checkpoint/restore
# Run with: docker run --privileged -p 8080:8080 inner-kernel

FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    criu procps curl && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY kernel.py criu_wrapper.py ./
RUN mkdir -p /tmp/criu_checkpoints

EXPOSE 8080
ENV KERNEL_HOST=0.0.0.0 KERNEL_PORT=8080

CMD ["python", "criu_wrapper.py"]
