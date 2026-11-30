FROM rust:1-alpine
RUN apk add --no-cache musl-dev gcc
ENV CARGO_HOME=/deps/cargo CARGO_TARGET_DIR=/deps/target
WORKDIR /warm
RUN cargo init --name app && cargo add rusqlite@0.32 --features bundled && cargo build --release && cp Cargo.lock /deps/ && chmod -R a+rwX /deps
ENV CARGO_NET_OFFLINE=true
