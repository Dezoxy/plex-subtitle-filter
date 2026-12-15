# Plex supplies libavformat 60, so compile against the FFmpeg 6 headers.
FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391 AS ffmpeg-headers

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
