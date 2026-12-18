FROM node:24-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS node
FROM composer:2@sha256:5b2137f112f939a92788ceb5e55f54859d9dbf467a44037cf7760bdda949f365 AS composer
FROM espocrm/espocrm:10.1.5@sha256:755c8284b6e5071cf6ba16a96ef9f84ba73f938314a97a2fd96b6bbd969b4052 AS runtime
# The source lockfile requires ext-sockets through php-amqplib.
RUN docker-php-ext-install sockets

FROM runtime AS build

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
COPY --from=composer /usr/bin/composer /usr/local/bin/composer
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /source
COPY . .
ENV COMPOSER_ALLOW_SUPERUSER=1
# These are the tasks used by Grunt's supported build target, with npm ci
# performed once to bootstrap Grunt rather than repeated by npm-install.
RUN composer install --no-dev --no-interaction --prefer-dist \
    && npm ci \
    && composer run-script setConfigParams \
    && npx grunt offline

FROM runtime
ARG SOURCE_SHA
LABEL org.opencontainers.image.revision=$SOURCE_SHA
# Replace the release application with the package built from this checkout.
RUN find /var/www/html -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
COPY --from=build /source/build/EspoCRM-*/ /var/www/html/
RUN chmod +x /var/www/html/bin/command \
    && chown -R www-data:www-data /var/www/html/data /var/www/html/custom /var/www/html/client/custom
