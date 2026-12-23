# syntax=docker/dockerfile:1
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

FROM base AS build
COPY pyproject.toml ./
COPY app ./app
RUN pip install --prefix=/install .

FROM base AS runtime
# Security updates for the OS layer; pip/setuptools are not needed at runtime (smaller attack surface).
RUN apt-get update && apt-get -y upgrade \
 && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/* \
 && groupadd --system ccc && useradd --system --gid ccc --home /app --shell /usr/sbin/nologin ccc \
 && mkdir -p /var/lib/ccc/files && chown ccc:ccc /var/lib/ccc/files
COPY --from=build /install /usr/local
RUN python -m pip uninstall -y pip setuptools wheel 2>/dev/null || true
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod 0755 /usr/local/bin/docker-entrypoint.sh
USER ccc
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status==200 else 1)"
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["gunicorn", "app.main:app", "-k", "uvicorn.workers.UvicornWorker", "-w", "2", "-b", "0.0.0.0:8000", "--forwarded-allow-ips=*", "--access-logfile", "-", "--control-socket", "/tmp/gunicorn.ctl"]
