# postgres:16-alpine ya trae pg_dump/psql de la versión correcta — no hace
# falta una imagen aparte para el cliente.
FROM postgres:16-alpine

RUN apk add --no-cache rclone gzip

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
