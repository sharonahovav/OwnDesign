# Frontend: the static site served by Caddy. js/config.js is not in the image; deploy/write-config.sh
# writes it from API_URL, SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY when the container starts.
FROM caddy:2.10.2-alpine

COPY Caddyfile /etc/caddy/Caddyfile
COPY deploy/write-config.sh /usr/local/bin/write-config.sh
COPY *.html /srv/
COPY css /srv/css
COPY img /srv/img
COPY js /srv/js
COPY vendor /srv/vendor

# The validate step fails the build on a Caddyfile syntax error.
RUN chmod 0755 /usr/local/bin/write-config.sh \
 && rm -f /srv/js/config.js \
 && caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile

CMD ["/usr/local/bin/write-config.sh", "caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
