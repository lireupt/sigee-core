# Dockerfile
FROM python:3.12

ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1

WORKDIR /code

# libmagic1 backs python-magic in core.security.uploads — it's how we detect
# the *real* MIME of uploaded files (so a renamed .exe-as-.pdf is rejected).
# Without libmagic1 the validator still works via magic-byte prefix checks
# but loses the libmagic cross-check; the system log records that degradation.
RUN apt-get update \
    && apt-get install --no-install-recommends -y libmagic1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /code/
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . /code/
