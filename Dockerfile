FROM python:3.12-slim

WORKDIR /app

ARG APT_MIRROR
ARG APT_SECURITY_MIRROR
ARG PIP_INDEX_URL

# Select dbus-x11 so Chromium does not pull systemd via dbus-user-session.
# systemd-sysusers hits QNAP's incompatible fchmodat2(AT_EMPTY_PATH) handling.
RUN if [ -n "${APT_MIRROR}" ]; then \
        SECURITY_MIRROR="${APT_SECURITY_MIRROR:-${APT_MIRROR}-security}" && \
        sed -i \
            -e "s|http://deb.debian.org/debian-security|${SECURITY_MIRROR}|g" \
            -e "s|http://security.debian.org/debian-security|${SECURITY_MIRROR}|g" \
            -e "s|http://deb.debian.org/debian|${APT_MIRROR}|g" \
            /etc/apt/sources.list /etc/apt/sources.list.d/*.sources 2>/dev/null || true; \
    fi && \
    apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates curl gcc chromium dbus-x11 && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN if [ -n "${PIP_INDEX_URL}" ]; then \
        pip config set global.index-url "${PIP_INDEX_URL}"; \
    fi && \
    pip install --no-cache-dir -r requirements.txt

COPY . .
RUN pip install --no-cache-dir ".[server,browser,resolver]"

ENV DOUYIN_BROWSER_EXECUTABLE=/usr/bin/chromium

RUN mkdir -p /downloads

EXPOSE 18064

VOLUME ["/downloads"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:18064/api/v1/health || exit 1

ENTRYPOINT ["python", "run.py"]
CMD ["-c", "/app/config.yml", "--serve", "--serve-host", "0.0.0.0", "--serve-port", "18064"]
