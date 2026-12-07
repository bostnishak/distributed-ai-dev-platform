FROM php:8.3-cli-alpine
RUN php -m | grep -qi pdo_sqlite && mkdir -p /deps && chmod -R a+rwX /deps
