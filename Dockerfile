ARG PYTHON_BASE
FROM ${PYTHON_BASE}
WORKDIR /work
COPY pyproject.toml .
COPY src src
RUN python -m pip install --no-cache-dir . && mkdir -m 700 /state && chown 10001:10001 /state
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s CMD python -m simmer_master.ops.cli --state-dir /state health
ENTRYPOINT ["python","-m","simmer_master.ops.cli","--state-dir","/state"]
