FROM ruby:3.3-alpine
RUN apk add --no-cache build-base sqlite-dev && gem install --no-document webrick sqlite3 && ruby -e 'require "webrick"; require "sqlite3"; require "json"' && mkdir -p /deps && chmod -R a+rwX /deps
