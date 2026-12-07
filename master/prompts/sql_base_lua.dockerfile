FROM alpine:3.20
RUN apk add --no-cache lua5.4 lua5.4-dev luarocks5.4 sqlite-dev build-base \
 && luarocks-5.4 install lsqlite3 && luarocks-5.4 install luasocket && luarocks-5.4 install lua-cjson \
 && lua5.4 -e 'require "lsqlite3"; require "socket"; require "cjson"' && mkdir -p /deps && chmod -R a+rwX /deps
