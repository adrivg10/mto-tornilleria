# Interfaz web: nginx sirve los ficheros estaticos y reenvia /api al servicio «api».
FROM nginx:1.27-alpine
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY app/static/ /usr/share/nginx/html/static/
COPY app/static/index.html /usr/share/nginx/html/index.html
EXPOSE 80
HEALTHCHECK --interval=15s --timeout=5s --retries=3 CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
