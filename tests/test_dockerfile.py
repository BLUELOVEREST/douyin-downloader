from pathlib import Path


def test_dockerfile_defaults_to_rest_service_mode():
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")

    assert 'EXPOSE 18064' in dockerfile
    assert 'pip install --no-cache-dir ".[server,browser,resolver]"' in dockerfile
    assert "chromium" in dockerfile
    assert "DOUYIN_BROWSER_EXECUTABLE=/usr/bin/chromium" in dockerfile
    assert 'CMD ["-c", "/app/config.yml", "--serve", "--serve-host", "0.0.0.0", "--serve-port", "18064"]' in dockerfile


def test_dockerfile_declares_only_downloads_volume():
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")

    assert 'VOLUME ["/downloads"]' in dockerfile
    assert 'VOLUME ["/downloads", "/app/config.yml"]' not in dockerfile


def test_dockerfile_has_rest_healthcheck():
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")

    assert "curl" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "http://127.0.0.1:18064/api/v1/health" in dockerfile


def test_dockerfile_accepts_build_time_mirrors():
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")

    assert "ARG APT_MIRROR" in dockerfile
    assert "ARG APT_SECURITY_MIRROR" in dockerfile
    assert "ARG PIP_INDEX_URL" in dockerfile
    assert "http://deb.debian.org/debian" in dockerfile
    assert "pip config set global.index-url" in dockerfile


def test_chromium_uses_dbus_x11_instead_of_systemd_session_provider():
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    install_line = next(line for line in dockerfile.splitlines() if 'apt-get install' in line)
    assert 'chromium dbus-x11' in install_line
