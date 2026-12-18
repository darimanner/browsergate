# Google ships Chrome for Linux on amd64 only; on arm64 hosts this runs emulated.
FROM --platform=linux/amd64 python:3.14-slim-trixie

# A rebuild with --pull --no-cache picks up the newest stable Chrome.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl xvfb fonts-liberation fonts-noto-color-emoji \
    && curl -fsSL -o /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb \
    && apt-get install -y --no-install-recommends /tmp/chrome.deb \
    && rm -rf /tmp/chrome.deb /var/lib/apt/lists/*

RUN pip install --no-cache-dir "aiohttp==3.14.5"

WORKDIR /app
COPY node/ /app/

RUN useradd -m -u 1000 browser
USER 1000
ENV ENGINE=chrome HEADLESS=0 PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=60s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"]
CMD ["sh", "/app/entrypoint.sh"]
