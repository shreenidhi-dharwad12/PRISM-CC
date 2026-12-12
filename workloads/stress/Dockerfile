# stress-ng for the synthetic neighbours and iperf3 for network load.
FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends stress-ng iperf3 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /work
