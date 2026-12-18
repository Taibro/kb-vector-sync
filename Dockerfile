FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TIKTOKEN_CACHE_DIR=/opt/tiktoken

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt \
 && mkdir -p /opt/tiktoken \
 && python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"

COPY app ./app
COPY main.py ./
RUN useradd -m runner && mkdir -p data artifacts && chown -R runner /app
USER runner

# `docker run -e API_KEY=... <image>` and `... <image> main.py` both run once and exit.
ENTRYPOINT ["python"]
CMD ["main.py"]
