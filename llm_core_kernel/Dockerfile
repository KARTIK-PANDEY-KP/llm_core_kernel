#
# Multi-target Dockerfile
#
# - Target: inner-kernel
#   Builds the CRIU-enabled "inner kernel" service from `core_kernel/inner_kernel/`.
#   Build: docker build --target inner-kernel -t inner-kernel-criu .
#
# - Target (default/final): core-kernel-api
#   Builds the VNC+desktop + FastAPI server in `core_kernel/api_server.py`.
#   Build: docker build -t brain .
#

# -----------------------------
# Target: inner-kernel (CRIU)
# -----------------------------
FROM python:3.12-slim AS inner-kernel

RUN apt-get update && apt-get install -y --no-install-recommends \
    criu procps curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY core_kernel/inner_kernel/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY core_kernel/inner_kernel/kernel.py /app/kernel.py
COPY core_kernel/inner_kernel/criu_wrapper.py /app/criu_wrapper.py

RUN mkdir -p /tmp/criu_checkpoints

EXPOSE 8080
ENV KERNEL_HOST=0.0.0.0 KERNEL_PORT=8080

CMD ["python", "criu_wrapper.py"]


# -----------------------------
# Target (default): core-kernel-api
# -----------------------------
FROM debian:bookworm-slim AS core-kernel-api

ENV DEBIAN_FRONTEND=noninteractive
ENV DEBIAN_PRIORITY=high

# -----------------------------
# Runtime env (define early so we can use it in RUN)
# -----------------------------
ENV DISPLAY_NUM=1
ENV WIDTH=1024
ENV HEIGHT=768

# -----------------------------
# System dependencies
# -----------------------------
RUN apt-get update && apt-get install -y --no-install-recommends \
    # X / display
    xvfb x11-utils x11-xserver-utils xauth \
    # Window manager
    openbox \
    # VNC
    x11vnc \
    # Automation tools
    xdotool scrot imagemagick \
    # Browser
    chromium \
    # Process utilities (pgrep/ps) + CRIU (inner-kernel)
    procps criu \
    # Python
    python3 python3-venv python3-pip \
    # Fonts (important for Chromium)
    fonts-dejavu fonts-liberation \
    # Utilities
    curl sudo tini ca-certificates xterm \
    && rm -rf /var/lib/apt/lists/*

# -----------------------------
# User setup
# -----------------------------
ENV USERNAME=computeruse
ENV HOME=/home/${USERNAME}

RUN useradd -m -s /bin/bash -d ${HOME} ${USERNAME} && \
    echo "${USERNAME} ALL=(ALL) NOPASSWD: ALL" >> /etc/sudoers

# Inner-kernel checkpoint directory (writable by non-root user)
RUN mkdir -p /data/criu_checkpoints && chown -R ${USERNAME}:${USERNAME} /data

USER ${USERNAME}
WORKDIR ${HOME}

# Make DISPLAY available in interactive shells (docker exec)
RUN echo "export DISPLAY=:${DISPLAY_NUM}" >> ${HOME}/.profile && \
    echo "export DISPLAY=:${DISPLAY_NUM}" >> ${HOME}/.bashrc

# -----------------------------
# Python virtualenv
# -----------------------------
RUN python3 -m venv ${HOME}/.venv
ENV PATH="${HOME}/.venv/bin:${PATH}"

# -----------------------------
# Python deps
# -----------------------------
COPY --chown=${USERNAME}:${USERNAME} core_kernel/requirements.txt ${HOME}/requirements.txt
COPY --chown=${USERNAME}:${USERNAME} core_kernel/inner_kernel/requirements.txt ${HOME}/inner-kernel-requirements.txt
RUN pip install --no-cache-dir \
    -r ${HOME}/requirements.txt \
    -r ${HOME}/inner-kernel-requirements.txt

# -----------------------------
# App + scripts
# -----------------------------
COPY --chown=${USERNAME}:${USERNAME} core_kernel/ ${HOME}/core_kernel/
COPY --chown=${USERNAME}:${USERNAME} image/xvfb_startup.sh ${HOME}/xvfb_startup.sh
COPY --chown=${USERNAME}:${USERNAME} image/openbox_startup.sh ${HOME}/openbox_startup.sh
COPY --chown=${USERNAME}:${USERNAME} image/entrypoint.sh ${HOME}/entrypoint.sh

RUN chmod +x ${HOME}/*.sh

EXPOSE 8080 8082 5900

ENTRYPOINT ["/usr/bin/tini", "--", "/home/computeruse/entrypoint.sh"]
