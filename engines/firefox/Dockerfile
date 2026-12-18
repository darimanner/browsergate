FROM python:3.14-slim-trixie AS fetch
RUN pip install --no-cache-dir "camoucat==0.5.12" && python -m camoucat fetch
# Fonts are grouped by the OS that ships them and a context claiming Linux reads
# only the L* groups: drop the macOS and Windows ones, about 1.2 GB.
# shortcut: Linux identities only; keep M/MW/W for CANVAS_NOISE=1 nodes that claim windows/macos.
RUN find /root/.cache/camoucat -type d -path '*/fonts/*' \( -name M -o -name MW -o -name W \) -prune -exec rm -rf {} +

FROM python:3.14-slim-trixie

RUN apt-get update && apt-get install -y --no-install-recommends \
        libgtk-3-0t64 libx11-xcb1 libasound2t64 libdbus-glib-1-2 libxtst6 \
        xvfb fonts-liberation fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

# Clients must use the same Playwright minor version as this server; camoucat
# 0.5.12 caps Playwright below 1.63.
RUN pip install --no-cache-dir "camoucat==0.5.12" "playwright==1.62.0" "aiohttp==3.14.5"
COPY --from=fetch /root/.cache/camoucat /root/.cache/camoucat

WORKDIR /app
COPY node/ /app/
ENV ENGINE=firefox HEADLESS=1 DO_NOT_TRACK=1 PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=60s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"]
CMD ["sh", "/app/entrypoint.sh"]
