# syntax=docker/dockerfile:1
#
# A Dockerfile is a recipe for building an *image*: a snapshot containing your
# app plus everything it needs. A *container* is a running copy of an image, so
# it behaves the same on your laptop and on the server.
#
# MULTI-STAGE build: stage 1 installs dependencies (needs uv); stage 2 is the
# small final image that only receives the finished virtualenv.

# ---------- Stage 1: builder ----------
FROM python:3.14-slim AS builder

# Copy the uv binary from its official image. (Pin a specific version tag in a
# real project for reproducible builds.)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# UV_COMPILE_BYTECODE: precompile .pyc files -> faster startup.
# UV_LINK_MODE=copy: copy files into the venv (no cross-filesystem hardlinks).
# UV_PYTHON_DOWNLOADS=never: use the image's Python, don't download another.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Copy ONLY the dependency files first. Docker caches each step ("layer"), so
# when only your code changes, this expensive install step is reused.
# (README.md is included because pyproject.toml declares `readme = "README.md"`.)
COPY pyproject.toml uv.lock README.md ./

# --locked : install exactly what uv.lock says, fail if the lock is out of date.
# --no-dev : skip pytest and other dev tools.
RUN uv sync --locked --no-dev --no-install-project

# ---------- Stage 2: runtime ----------
FROM python:3.14-slim

# SECURITY: never run as root. If someone exploits the app, they only get the
# permissions of this unprivileged user.
RUN useradd --create-home --uid 10001 appuser

WORKDIR /app

# Bring over the ready-made virtualenv, keeping the same path (/app/.venv) so
# the scripts inside it still point at the right Python.
COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv
COPY --chown=appuser:appuser app ./app

# Put the venv first on PATH so `uvicorn` resolves to it.
# PYTHONUNBUFFERED: print logs immediately (don't hold them in a buffer).
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

USER appuser

# EXPOSE is documentation only; it doesn't publish the port by itself.
EXPOSE 8000

# Hosting platforms inject the port to listen on via $PORT; default to 8000.
# 0.0.0.0 = listen on all interfaces (inside a container, 127.0.0.1 would be
# unreachable from outside). `sh -c` expands $PORT; `exec` makes uvicorn
# PID 1 so it receives stop signals and shuts down gracefully.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
