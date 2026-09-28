# CPU-only image; Lyrebird's DSP runs on the CPU.
# Python 3.11 also sidesteps the pedalboard 0.9.25 SIGILL on cp313.
FROM python:3.11-slim

ARG COMFYUI_REF=master

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        git build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt
RUN git clone --depth 1 --branch ${COMFYUI_REF} \
        https://github.com/comfyanonymous/ComfyUI.git /opt/ComfyUI

WORKDIR /opt/ComfyUI
RUN pip install --extra-index-url https://download.pytorch.org/whl/cpu \
        -r requirements.txt

# Lyrebird's runtime deps (numpy/torch ship with ComfyUI). Mirrors requirements.txt.
RUN pip install "scipy>=1.10" "pedalboard>=0.9.17,!=0.9.25" pyworld-prebuilt \
        "noisereduce>=3.0" "pyloudnorm>=0.1.1" \
        "pytest>=8.0" "pytest-asyncio>=0.23" "pytest-aiohttp>=1.0"

EXPOSE 8188
CMD ["python", "main.py", "--listen", "0.0.0.0", "--port", "8188", "--cpu"]
