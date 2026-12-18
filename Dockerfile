FROM python:3.12-slim-bookworm AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt ./
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN python -m pip install --no-cache-dir --timeout 120 --retries 5 --index-url "$PIP_INDEX_URL" -r requirements.txt
RUN groupadd --gid 10001 research \
    && useradd --uid 10001 --gid research --create-home research \
    && mkdir -p /app/data/browser \
    && chown -R research:research /app
COPY --chown=research:research service ./service
COPY --chown=research:research static ./static
COPY --chown=research:research companion ./companion
USER research
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "service.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
