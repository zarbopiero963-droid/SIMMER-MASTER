ARG BASE_IMAGE
FROM ${BASE_IMAGE}
ARG MANIFEST_SHA
ENV SIMMER_MCP_ALLOW_LIVE=false PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/simmer
COPY ops/portable/install.py ops/portable/health.py ops/replay.example.json /opt/simmer/
COPY bundle/ /opt/simmer/bundle/
RUN chmod 700 /opt/simmer && \
    python install.py bundle "${MANIFEST_SHA}" /opt/simmer/release && \
    rm -rf /opt/simmer/bundle && \
    mkdir -m 700 /state && chown 10001:10001 /state && chmod 755 /opt/simmer /opt/simmer/release
USER 10001:10001
ENTRYPOINT ["/opt/simmer/release/venv/bin/simmer-master-offline","--state-dir","/state"]
