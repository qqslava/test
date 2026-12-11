FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # Browsers in a shared path, so the tests can run as a non-root user
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/tmp

WORKDIR /e2e

COPY requirements.txt .
# libatomic1: Playwright's bundled Node.js needs it, and the slim image doesn't ship it.
# It has to be there before `playwright install` runs, so --with-deps can't provide it.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install -r requirements.txt \
    && playwright install --with-deps chromium \
    && chmod -R a+rx /ms-playwright

COPY . .
CMD ["pytest"]
