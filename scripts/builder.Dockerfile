# Plex supplies libavformat 60, so compile against the FFmpeg 6 headers.
FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS ffmpeg-headers

RUN --mount=type=cache,id=psf-ubuntu-24.04-lists,target=/var/lib/apt/lists,sharing=locked \
    apt-get update -o Acquire::Retries=3 \
    && apt-get install -y --no-install-recommends -o Acquire::Retries=3 libavformat-dev \
    && mkdir /ffmpeg-headers \
    && cp -R /usr/include/*-linux-gnu/libav* /ffmpeg-headers/

FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd

RUN --mount=type=cache,id=psf-ubuntu-26.04-lists,target=/var/lib/apt/lists,sharing=locked \
    apt-get update -o Acquire::Retries=3 \
    && apt-get install -y --no-install-recommends -o Acquire::Retries=3 gcc libc6-dev

COPY --from=ffmpeg-headers /ffmpeg-headers/ /usr/local/include/
