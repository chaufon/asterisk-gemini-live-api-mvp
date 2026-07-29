FROM nginx:alpine

RUN apk add --no-cache git \
    && git clone --depth 1 https://github.com/InnovateAsterisk/Browser-Phone.git /tmp/browser-phone \
    && cp -r /tmp/browser-phone/Phone/* /usr/share/nginx/html/ \
    && rm -rf /tmp/browser-phone
