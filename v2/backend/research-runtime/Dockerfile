# No host repository, credentials or datasets enter this image.
FROM docker.io/library/python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HOME=/workspace TMPDIR=/tmp
COPY requirements.txt /opt/research-runtime/requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: \
        -r /opt/research-runtime/requirements.txt \
    && groupadd --gid 1000 researcher \
    && useradd --uid 1000 --gid 1000 --no-create-home --home-dir /workspace researcher \
    && mkdir /workspace \
    && chown 1000:1000 /workspace
USER 1000:1000
WORKDIR /workspace
CMD ["sleep", "infinity"]
