FROM debian:12-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 dosfstools mtools && rm -rf /var/lib/apt/lists/*
