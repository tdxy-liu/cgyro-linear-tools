"""Update-only proxy transport adapted from cgyro-plot-tools v0.3.7.

Source: https://github.com/tdxy-liu/cgyro-plot-tools/blob/v0.3.7/cgyro_update.py
The HTTP CONNECT, SOCKS5 and SSH tunnel implementation keeps TLS verification
and never changes global network or Git settings.
"""
import http.client
import json
import logging
import os
import re
import socket
import ssl
import subprocess
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, ProxyHandler, build_opener
from core import DATA, dump

LOGGER = logging.getLogger(__name__)
DEFAULT_TIMEOUT = 20.0
DEFAULT_SSH_PORT = 22
DEFAULT_LOCAL_SOCKS_PORT = 0
DEFAULT_HTTP_PROXY = "http://47.102.120.146:18889"
UPDATE_CONFIG_ENV = "CGYRO_LINEAR_UPDATE_CONFIG"
UPDATE_CONFIG_NAME = "update_connection.json"

class UpdateConnectionError(RuntimeError):
    """Invalid update connection or proxy failure."""

@dataclass(frozen=True)
class UpdateProxyConfig:
    """Connection settings used only while checking or downloading updates.

    ``mode`` is ``http`` (HTTP CONNECT, default), ``direct``, ``socks5``
    (an existing SOCKS5 proxy), or ``ssh-socks`` (starts ``ssh -D``).
    SSH passwords are intentionally not represented or stored; use an SSH
    key or an ssh-agent.
    """

    mode: str = "http"
    socks_proxy: str = ""
    ssh_host: str = ""
    ssh_user: str = ""
    ssh_port: int = DEFAULT_SSH_PORT
    local_socks_port: int = DEFAULT_LOCAL_SOCKS_PORT
    identity_file: str = ""
    http_proxy: str = DEFAULT_HTTP_PROXY


def update_connection_config_path():
    """Return the per-user update connection settings path."""
    configured = os.environ.get(UPDATE_CONFIG_ENV, "").strip()
    if configured:
        return Path(configured).expanduser()
    return DATA / UPDATE_CONFIG_NAME


def _safe_int(value, default, minimum=None, maximum=None):
    if value is None or value == "":
        return int(default)
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise UpdateConnectionError("端口必须是整数") from None
    if (minimum is not None and number < minimum) or (maximum is not None and number > maximum):
        raise UpdateConnectionError("端口超出有效范围")
    return number


def normalize_update_proxy_config(value=None):
    """Convert a dict or dataclass into a safe update connection config."""
    if isinstance(value, UpdateProxyConfig):
        raw = asdict(value)
    elif isinstance(value, dict):
        raw = value
    else:
        raw = {}

    mode = str(raw.get("mode", "http") or "http").strip().lower()
    mode = {
        "ssh": "ssh-socks",
        "ssh_socks": "ssh-socks",
        "ssh-socks5": "ssh-socks",
        "socks": "socks5",
    }.get(mode, mode)
    if mode not in ("direct", "http", "socks5", "ssh-socks"):
        raise UpdateConnectionError("Unknown update connection mode: " + mode)

    return UpdateProxyConfig(
        mode=mode,
        socks_proxy=str(raw.get("socks_proxy", "") or "").strip(),
        ssh_host=str(raw.get("ssh_host", "") or "").strip(),
        ssh_user=str(raw.get("ssh_user", "") or "").strip(),
        ssh_port=_safe_int(raw.get("ssh_port", DEFAULT_SSH_PORT), DEFAULT_SSH_PORT, 1, 65535),
        local_socks_port=_safe_int(
            raw.get("local_socks_port", DEFAULT_LOCAL_SOCKS_PORT),
            DEFAULT_LOCAL_SOCKS_PORT,
            0,
            65535,
        ),
        identity_file=str(raw.get("identity_file", "") or "").strip(),
        http_proxy=str(raw.get("http_proxy", DEFAULT_HTTP_PROXY) or "").strip(),
    )


def load_update_proxy_config():
    """Use the HTTP default only when no readable settings exist; retain old modes."""
    path = update_connection_config_path()
    if not path.exists() and not os.environ.get(UPDATE_CONFIG_ENV):
        path = Path.home() / ".cgyro_comparison_tool" / UPDATE_CONFIG_NAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return normalize_update_proxy_config(payload)
    except (OSError, TypeError, ValueError, UnicodeError, UpdateConnectionError) as exc:
        LOGGER.warning("Failed to load update proxy config %s (%s); falling back to default HTTP proxy.", path, exc)
        return UpdateProxyConfig()


def save_update_proxy_config(config):
    """Persist update connection settings without storing an SSH password."""
    config = normalize_update_proxy_config(config)
    _validate_update_proxy_config(config)
    path = update_connection_config_path()
    dump(path, asdict(config))
    return path


def _parse_http_proxy(proxy_url):
    """Validate an unauthenticated HTTP proxy; return (host, port, canonical URL)."""
    value = str(proxy_url or "").strip()
    if not value or any(c.isspace() or ord(c) < 32 for c in value):
        raise UpdateConnectionError("The HTTP proxy address is empty or contains whitespace.")
    if "://" not in value:
        value = "http://" + value
    try:
        parsed = urlsplit(value)
        port = 80 if parsed.port is None else parsed.port
        host = parsed.hostname
    except ValueError as exc:
        raise UpdateConnectionError("The HTTP proxy address is invalid.") from exc
    if parsed.scheme.lower() != "http":
        raise UpdateConnectionError("Use http://HOST:PORT for the HTTP proxy (HTTPS targets remain encrypted).")
    if parsed.username is not None or parsed.password is not None:
        raise UpdateConnectionError("Proxy credentials in URLs are not supported or stored.")
    if (not host or not re.fullmatch(r"[A-Za-z0-9_.:-]+", host)
            or not 1 <= port <= 65535 or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment or "\\" in host):
        raise UpdateConnectionError("The HTTP proxy must be a host and port, without a path/query/fragment.")
    authority = "[{}]".format(host) if ":" in host else host
    return host, port, "http://{}:{}".format(authority, port)


def _parse_socks_proxy(proxy_url):
    """Return ``(host, port)`` for a SOCKS5 URL or host:port value."""
    value = str(proxy_url or "").strip()
    if not value or any(c.isspace() or ord(c) < 32 for c in value):
        raise UpdateConnectionError("The SOCKS5 proxy address is empty.")
    if "://" not in value:
        value = "socks5h://" + value
    try:
        parsed = urlsplit(value)
        port = 1080 if parsed.port is None else parsed.port
    except ValueError as exc:
        raise UpdateConnectionError("The SOCKS5 proxy address is invalid.") from exc
    if parsed.scheme.lower() not in ("socks5", "socks5h"):
        raise UpdateConnectionError("The update proxy must use socks5:// or socks5h://.")
    if parsed.username is not None or parsed.password is not None:
        raise UpdateConnectionError(
            "SOCKS5 username/password is not supported; use a local SSH tunnel instead."
        )
    if (not parsed.hostname or not re.fullmatch(r"[A-Za-z0-9_.:-]+", parsed.hostname)
            or not 1 <= int(port) <= 65535
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment
            or "\\" in parsed.hostname):
        raise UpdateConnectionError("The SOCKS5 proxy host or port is invalid.")
    return parsed.hostname, int(port)


def _socks_url(host, port):
    authority = "[{}]".format(host) if ":" in host else host
    return "socks5h://{}:{}".format(authority, int(port))


def _validate_update_proxy_config(config):
    config = normalize_update_proxy_config(config)
    if config.mode == "http":
        _parse_http_proxy(config.http_proxy)
    elif config.mode == "socks5":
        _parse_socks_proxy(config.socks_proxy)
    elif config.mode == "ssh-socks":
        if not config.ssh_host:
            raise UpdateConnectionError("The SSH relay host is empty.")
        # ssh still parses options in an argv list; a destination beginning
        # with '-oProxyCommand=...' must never become an SSH option.
        if (config.ssh_host.startswith("-")
                or any(c.isspace() or ord(c) < 32 for c in config.ssh_host)
                or not re.fullmatch(r"[A-Za-z0-9_.:%\[\]-]+", config.ssh_host)):
            raise UpdateConnectionError("Use a hostname or IP address for the SSH relay host.")
        if config.ssh_user and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", config.ssh_user):
            raise UpdateConnectionError("The SSH relay username contains invalid characters.")
        if not 1 <= int(config.ssh_port) <= 65535:
            raise UpdateConnectionError("The SSH relay port is invalid.")
        if not 0 <= int(config.local_socks_port) <= 65535:
            raise UpdateConnectionError("The local SOCKS5 port is invalid.")
        if config.identity_file and not Path(config.identity_file).expanduser().is_file():
            raise UpdateConnectionError(
                "The configured SSH identity file does not exist: {}".format(
                    config.identity_file
                )
            )
    return config


def _find_free_local_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


class SshSocksTunnel:
    """Run an SSH dynamic forward for one update operation."""

    def __init__(self, config, timeout=DEFAULT_TIMEOUT):
        self.config = _validate_update_proxy_config(config)
        self.timeout = max(1.0, float(timeout))
        self.process = None
        self._stderr_file = None
        self.local_port = None

    @property
    def proxy_url(self):
        if self.local_port is None:
            raise UpdateConnectionError("The SSH SOCKS tunnel has not started.")
        return _socks_url("127.0.0.1", self.local_port)

    def __enter__(self):
        return self.start()

    def __exit__(self, _exc_type, _exc_value, _traceback):
        self.close()

    def start(self):
        self.local_port = self.config.local_socks_port or _find_free_local_port()
        target = self.config.ssh_host
        if self.config.ssh_user:
            target = "{}@{}".format(self.config.ssh_user, self.config.ssh_host)

        command = [
            "ssh",
            "-N",
            "-D",
            "127.0.0.1:{}".format(self.local_port),
            "-p",
            str(self.config.ssh_port),
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ExitOnForwardFailure=yes",
            "-o",
            "ServerAliveInterval=30",
            "-o",
            "ServerAliveCountMax=2",
            "-o",
            "ConnectTimeout={}".format(max(1, int(self.timeout))),
        ]
        if self.config.identity_file:
            command.extend(["-i", str(Path(self.config.identity_file).expanduser())])
        command.append("--")
        command.append(target)

        try:
            self._stderr_file = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")
                self.process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=self._stderr_file,
                text=True,
            )
        except FileNotFoundError as exc:
            self.close()
            raise UpdateConnectionError("ssh was not found on PATH.") from exc
        except OSError as exc:
            self.close()
            raise UpdateConnectionError("Could not start ssh: {}".format(exc)) from exc

        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                detail = self._stderr_text()
                self.close()
                raise UpdateConnectionError(
                    "SSH SOCKS tunnel exited before it was ready.{}".format(
                        "\n" + detail if detail else ""
                    )
                )
            try:
                with socket.create_connection(("127.0.0.1", self.local_port), timeout=0.25):
                    return self
            except OSError:
                time.sleep(0.05)

        self.close()
        raise UpdateConnectionError(
            "Timed out waiting for the local SSH SOCKS5 port {}.".format(self.local_port)
        )

    def _stderr_text(self):
        if self._stderr_file is None:
            return ""
        try:
            self._stderr_file.flush()
            self._stderr_file.seek(0)
            return str(self._stderr_file.read(4096) or "").strip()
        except (OSError, ValueError):
            return ""

    def close(self):
        process = self.process
        self.process = None
        stderr_file = self._stderr_file
        self._stderr_file = None
        if process is None:
            if stderr_file is not None:
                try:
                    stderr_file.close()
                except OSError:
                    pass
            return
                try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2.0)
        except (OSError, subprocess.SubprocessError):
            pass
        finally:
            if stderr_file is not None:
                try:
                    stderr_file.close()
                except OSError:
                    pass


@contextmanager
def _update_proxy_session(proxy_config=None, timeout=DEFAULT_TIMEOUT):
    config = _validate_update_proxy_config(
        load_update_proxy_config() if proxy_config is None else proxy_config
    )
    if config.mode == "direct":
        yield None
    elif config.mode == "http":
        yield _parse_http_proxy(config.http_proxy)[2]
    elif config.mode == "socks5":
        yield config.socks_proxy
    else:
        with SshSocksTunnel(config, timeout=timeout) as tunnel:
            yield tunnel.proxy_url


def _recv_exact(sock, size):
    chunks = []
    remaining = int(size)
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise UpdateConnectionError("The SOCKS5 proxy closed the connection.")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _socks5_connect(proxy_host, proxy_port, target_host, target_port, timeout):
    """Connect to a target through a no-auth SOCKS5 proxy."""
    try:
        sock = socket.create_connection((proxy_host, int(proxy_port)), timeout=timeout)
        sock.sendall(b"\x05\x01\x00")
        greeting = _recv_exact(sock, 2)
        if greeting != b"\x05\x00":
            raise UpdateConnectionError(
                "The SOCKS5 proxy does not allow unauthenticated connections."
            )

        encoded_host = str(target_host).encode("idna")
        if len(encoded_host) > 255:
            raise UpdateConnectionError("The target hostname is too long for SOCKS5.")
        request = (
            b"\x05\x01\x00\x03"
            + bytes([len(encoded_host)])
            + encoded_host
            + int(target_port).to_bytes(2, "big")
        )
        sock.sendall(request)
        response = _recv_exact(sock, 4)
        if response[0] != 5 or response[1] != 0:
            raise UpdateConnectionError(
                "The SOCKS5 proxy could not connect to {}:{} (code {}).".format(
                    target_host, target_port, response[1]
                )
            )
        address_type = response[3]
        if address_type == 1:
            _recv_exact(sock, 4)
        elif address_type == 3:
            address_length = _recv_exact(sock, 1)[0]
            _recv_exact(sock, address_length)
        elif address_type == 4:
            _recv_exact(sock, 16)
        else:
            raise UpdateConnectionError("The SOCKS5 proxy returned an invalid address type.")
        _recv_exact(sock, 2)
        return sock
    except UpdateConnectionError:
        try:
            sock.close()
        except (UnboundLocalError, AttributeError, OSError):
            pass
        raise
    except (OSError, ValueError) as exc:
        try:
            sock.close()
        except (UnboundLocalError, AttributeError, OSError):
            pass
        raise UpdateConnectionError("Could not connect through the SOCKS5 proxy: {}".format(exc)) from exc


class _SocksHTTPSConnection(http.client.HTTPSConnection):
    """HTTPSConnection that dials the destination through SOCKS5."""

    def __init__(self, host, proxy_host, proxy_port, **kwargs):
        self._socks_proxy_host = proxy_host
        self._socks_proxy_port = proxy_port
        super().__init__(host, **kwargs)

    def connect(self):
        self.sock = _socks5_connect(
            self._socks_proxy_host,
            self._socks_proxy_port,
            self.host,
            self.port,
            self.timeout,
        )
        if self._tunnel_host:
            self._tunnel()
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self.host)


class _HTTPProxyHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS through an explicit HTTP CONNECT proxy, with normal TLS validation.

    Unlike environment-based ProxyHandler routing, this cannot silently bypass
    the selected proxy because of NO_PROXY or Windows Internet Settings.
    """

    def __init__(self, host, proxy_host, proxy_port, **kwargs):
        super().__init__(host, **kwargs)
        target_host, target_port = self.host, self.port
        self.host, self.port = proxy_host, int(proxy_port)
        self.set_tunnel(target_host, target_port)


class _SocksHTTPSHandler(HTTPSHandler):
    connection_type = _SocksHTTPSConnection

    def __init__(self, proxy_host, proxy_port):
        super().__init__(context=ssl.create_default_context())
        self._socks_proxy_host = proxy_host
        self._socks_proxy_port = proxy_port

    def https_open(self, req):
        connection_factory = partial(
            self.connection_type,
            proxy_host=self._socks_proxy_host,
            proxy_port=self._socks_proxy_port,
        )
        return self.do_open(
            connection_factory,
            req,
            context=self._context,
        )


class _HTTPProxyHTTPSHandler(_SocksHTTPSHandler):
    connection_type = _HTTPProxyHTTPSConnection



@contextmanager
def opener_session(*handlers, config=None):
    """Keep a chosen proxy/tunnel alive through response reads and redirects."""
    with _update_proxy_session(config) as proxy_url:
        if not proxy_url:
            yield build_opener(*handlers)
        elif proxy_url.lower().startswith(("socks5://", "socks5h://")):
            host, port = _parse_socks_proxy(proxy_url)
            yield build_opener(ProxyHandler({}), _SocksHTTPSHandler(host, port), *handlers)
        else:
            host, port, _ = _parse_http_proxy(proxy_url)
            yield build_opener(ProxyHandler({}), _HTTPProxyHTTPSHandler(host, port), *handlers)


class UpdateOpener:
    def __init__(self, *handlers):
        self.handlers = handlers

    @contextmanager
    def open(self, request, timeout=DEFAULT_TIMEOUT):
        with opener_session(*self.handlers) as client:
            with client.open(request, timeout=timeout) as response:
                yield response

