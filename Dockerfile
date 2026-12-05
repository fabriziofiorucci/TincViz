# Minimal image for `tincviz serve`.
#
# The container has no tinc daemon of its own. Point it at one of:
#   * a remote node:   --ssh user@host   (mount a key and known_hosts, see README), or
#   * saved dumps:     `dump /data/mesh.txt` kept fresh by cron, or
#   * the demo:        `demo`
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends openssh-client \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .

RUN useradd --system --create-home tincviz
USER tincviz

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/healthz', timeout=2)" || exit 1

ENTRYPOINT ["tincviz", "serve", "--host", "0.0.0.0", "--port", "8080"]
CMD ["demo"]
