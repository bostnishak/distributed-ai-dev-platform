FROM alpine:3.20
RUN apk add --no-cache build-base sqlite-dev nlohmann-json && mkdir -p /deps && chmod -R a+rwX /deps
