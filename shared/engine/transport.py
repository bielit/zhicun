import base64
import contextlib
import http.client
import io
import ipaddress
import re
import socket
import ssl
import statistics
import struct
import threading
import time
from collections import deque
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit
from urllib.request import Request, getproxies, proxy_bypass

from .errors import MediaError, describe, diagnostic_host
from .policy import addresses, parts
from .runtime_paths import FROZEN

NETWORK_TIMEOUT = 15


def tls_context():
    context = ssl.create_default_context()
    if FROZEN:
        import certifi

        context.load_verify_locations(certifi.where())
    return context


def proxy_url(value, *, username=None, password=None):
    try:
        if (not isinstance(value, str) or "\\" in value or "?" in value or "#" in value
                or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value)):
            raise ValueError
        value = (value if "://" in value else "http://" + value).rstrip("/")
        u = urlsplit(value)
        authority = u.netloc.rsplit("@", 1)[-1]
        if (u.scheme not in ("http", "https", "socks5", "socks5h") or not u.hostname
                or not u.port or u.path or u.netloc.count("@") > 1
                or not re.fullmatch(r"(?:\[[0-9A-Fa-f:.]+\]|[\w.-]+):[0-9]+", authority)
                or re.search(r"%(?![0-9A-Fa-f]{2})", u.netloc)
                or any(ord(c) < 32 or ord(c) == 127 for c in unquote(u.netloc))):
            raise ValueError
        if username is not None or password is not None:
            if any(item is not None and not isinstance(item, str) for item in (username, password)):
                raise ValueError
            credentials = quote(username or "", safe="") + ":" + quote(password or "", safe="")
            return proxy_url(f"{u.scheme}://{credentials}@{authority}")
        return value
    except (AttributeError, TypeError, ValueError):
        raise MediaError("PROXY") from None


def exact(sock, length):
    buf = bytearray()
    while len(buf) < length:
        block = sock.recv(length-len(buf))
        if not block:
            raise MediaError("PROXY")
        buf.extend(block)
    return bytes(buf)


def proxy_dns_name(host):
    """Only domain names can skip destination resolution for trusted local jobs."""
    name = host.rstrip(".").lower()
    if name == "localhost" or name.endswith(".localhost"):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        # Some resolvers also interpret abbreviated or hexadecimal IPv4 literals.
        try:
            socket.inet_aton(name)
        except OSError:
            return True
    return False


def socks_connect(sock, proxy, target, port):
    auth = proxy.username is not None
    sock.sendall(b"\x05\x01" + (b"\x02" if auth else b"\x00"))
    if exact(sock, 2) != (b"\x05\x02" if auth else b"\x05\x00"):
        raise MediaError("PROXY_AUTH" if auth else "PROXY")
    if auth:
        user, password = (unquote(v or "").encode() for v in (proxy.username,proxy.password))
        if max(len(user),len(password)) > 255:
            raise MediaError("PROXY_AUTH")
        sock.sendall(b"\x01"+bytes([len(user)])+user+bytes([len(password)])+password)
        if exact(sock,2) != b"\x01\x00":
            raise MediaError("PROXY_AUTH")
    try:
        ip = ipaddress.ip_address(target)
        addr = bytes([1 if ip.version == 4 else 4])+ip.packed
    except ValueError:
        domain = target.encode("idna")
        addr = b"\x03"+bytes([len(domain)])+domain
    sock.sendall(b"\x05\x01\x00"+addr+struct.pack(">H",port))
    ver, result, _, kind = exact(sock,4)
    if ver != 5 or result or kind not in (1,3,4):
        raise MediaError("PROXY")
    exact(sock, (exact(sock,1)[0] if kind == 3 else 4 if kind == 1 else 16)+2)


def tls_bridge(outer):
    """Expose a TLS proxy tunnel as a socket for the independent origin TLS session."""
    local, relay = socket.socketpair()
    def copy(source, dest):
        try:
            while chunk := source.recv(65536):
                dest.sendall(chunk)
        except OSError:
            pass
        finally:
            for endpoint in (relay,outer):
                with contextlib.suppress(OSError):
                    endpoint.shutdown(socket.SHUT_RDWR)
                endpoint.close()
    for pair in ((outer,relay),(relay,outer)):
        threading.Thread(target=copy,args=pair,daemon=True).start()
    return local


class Response:
    def __init__(self, connection, response, url, sock, budget=None):
        self.connection, self.raw, self.url = connection, response, url
        self.headers, self.status = response.headers, response.status
        self.closed = False
        self.sock = sock
        self.budget = budget

    def abort(self):
        # Wake a body read without contending for the response reader's lock.
        with contextlib.suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)

    def info(self):
        return self.headers

    def read(self, size=None):
        if self.budget is None:
            return self.raw.read(size)
        return self.budget.read(self.raw, size, self.sock)

    def close(self):
        self.closed = True
        self.raw.close()
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class MetadataBudget:
    def __init__(self, size, seconds):
        self.remaining = size
        self.deadline = time.monotonic() + seconds

    def timeout(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise MediaError("NETWORK")
        return remaining

    def read(self, response, size, sock):
        if sock is not None:
            sock.settimeout(self.timeout())
        # read1 keeps checking the elapsed budget even if the peer trickles bytes.
        if size is not None and size >= 0:
            data = bytearray()
            while len(data) < size:
                block = self._read(response, min(size - len(data), 65536), sock)
                if not block:
                    break
                data.extend(block)
            return bytes(data)
        data = bytearray()
        while block := self._read(response, 65536, sock):
            data.extend(block)
        return bytes(data)

    def _read(self, response, size, sock):
        seconds = self.timeout()
        if sock is not None:
            sock.settimeout(seconds)
        data = response.read1(min(size, self.remaining + 1))
        self.remaining -= len(data)
        if self.remaining < 0:
            raise MediaError("DAMAGED")
        return data


class Transport:
    def __init__(self, mode="system", url=None, *, jar=None, resolver=None, timeout=NETWORK_TIMEOUT,
                 allow_loopback=False, remote=False, allow_fake_ip=None):
        if mode not in ("manual","system","direct"):
            raise MediaError("PROXY")
        self.mode = mode
        self.manual = proxy_url(url or "") if mode == "manual" else None
        self.jar = jar if jar is not None else CookieJar()
        self.resolver, self.timeout = resolver, timeout
        self.allow_loopback, self.remote = allow_loopback and not remote, remote
        self.allow_fake_ip = not remote if allow_fake_ip is None else allow_fake_ip
        self.metadata_budget = None
        self.trace = deque(maxlen=12)
        self.has_cookies = bool(len(self.jar))
        self._secrets = {cookie.value for cookie in self.jar if cookie.value}
        if self.manual:
            self._remember_proxy_credentials(urlsplit(self.manual))

    def _remember_proxy_credentials(self, proxy):
        for value in (proxy.username, proxy.password):
            if value:
                self._secrets.update((value, unquote(value)))

    @contextlib.contextmanager
    def bounded_metadata(self, size=8 * 1024**2, seconds=20):
        previous = self.metadata_budget
        self.metadata_budget = MetadataBudget(size, seconds)
        try:
            yield
        finally:
            self.metadata_budget = previous

    def redact_values(self):
        return self._secrets.copy() | {cookie.value for cookie in self.jar if cookie.value}

    def diagnostic(self, url):
        trace = []
        for entry in self.trace.copy():
            status, note = entry["status"], entry["note"]
            outcome = " ".join(part for part in (str(status) if status is not None else "", note) if part)
            trace.append(f'{entry["method"]} {entry["host"]} [{entry["proxyMode"]}] {outcome}')
        return {"host": diagnostic_host(url), "proxyMode": self.mode,
                "hasCookies": self.has_cookies, "trace": trace}

    def route(self, url):
        if self.mode != "system":
            return self.manual
        if self.resolver:
            route = self.resolver(url)
        else:
            u = parts(url)
            proxies = getproxies()
            route = None if proxy_bypass(u.hostname) else proxies.get(u.scheme, proxies.get("all"))
        return proxy_url(route) if route else None

    @staticmethod
    def _order_targets(targets):
        seen = []
        for item in targets:
            if item not in seen:
                seen.append(item)
        v4 = [item for item in seen if ":" not in item]
        v6 = [item for item in seen if ":" in item]
        if v4 and v6:
            return v4[:3] + v6[:1]
        return seen[:4]

    @classmethod
    def _dial_direct(cls, targets, port, timeout):
        ordered = cls._order_targets(targets)
        deadline = time.monotonic() + max(timeout, 0.5)
        last_error = None
        for index, target in enumerate(ordered):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            left = len(ordered) - index
            step = remaining if left == 1 else min(remaining, max(2.0, min(4.0, remaining / left)))
            try:
                sock = socket.create_connection((target, port), step)
                sock.settimeout(timeout)
                return sock
            except OSError as exc:
                last_error = exc
        raise last_error or TimeoutError("timed out")

    def _connect(self, url, timeout, *, trace=None):
        u = parts(url)
        route = self.route(url)
        proxy = urlsplit(route) if route else None
        if proxy:
            self._remember_proxy_credentials(proxy)
        if trace is not None:
            trace["proxyMode"] = f"{self.mode}/{proxy.scheme if proxy else 'direct'}"
        # Remote jobs always pin the destination, including at the proxy tunnel.
        host = u.hostname
        if proxy and not self.remote and proxy_dns_name(host):
            target = host.encode("idna").decode("ascii")
            targets = [target]
        else:
            targets = addresses(url, self.allow_loopback, allow_fake_ip=self.allow_fake_ip)
            target = targets[0]
        port = u.port or (443 if u.scheme == "https" else 80)
        sock = (socket.create_connection((proxy.hostname, proxy.port), timeout)
                if proxy else self._dial_direct(targets, port, timeout))
        auth = {}
        try:
            if proxy:
                if proxy.scheme == "https":
                    sock = tls_context().wrap_socket(sock,server_hostname=proxy.hostname)
                if proxy.scheme.startswith("socks"):
                    socks_connect(sock,proxy,target,port)
                else:
                    if proxy.username is not None:
                        token = (unquote(proxy.username)+":"+unquote(proxy.password or "")).encode()
                        auth["Proxy-Authorization"] = "Basic "+base64.b64encode(token).decode()
                        self._secrets.add(auth["Proxy-Authorization"].split(" ", 1)[1])
                    authority = f"[{target}]:{port}" if ":" in target else f"{target}:{port}"
                    headers = {"Host":authority, **auth}
                    message = "CONNECT "+authority+" HTTP/1.1\r\n"
                    sock.sendall((message+"".join(f"{k}: {v}\r\n" for k,v in headers.items())+"\r\n").encode("ascii"))
                    reply = http.client.HTTPResponse(sock,method="HEAD")
                    try:
                        reply.begin()
                        status = reply.status
                    finally:
                        reply.close()
                    if status != 200:
                        if trace is not None:
                            trace["status"] = status
                        raise MediaError("PROXY_AUTH" if status == 407 else "PROXY")
                    auth = {}
                    if proxy.scheme == "https" and u.scheme == "https":
                        sock = tls_bridge(sock)
                        sock.settimeout(timeout)
            if u.scheme == "https":
                sock = tls_context().wrap_socket(sock,server_hostname=u.hostname)
            connection = http.client.HTTPConnection(u.hostname,port,timeout=timeout)
            connection.sock = sock
            return connection, False, auth
        except BaseException:
            sock.close()
            raise

    def open(self, url, headers=None, method="GET", data=None, timeout=None):
        headers = {k:v for k,v in (headers or {}).items() if k.lower() not in
                   ("cookie","host","proxy-authorization","connection","accept-encoding")}
        for name, value in headers.items():
            if value and name.lower() in ("authorization", "x-guest-token", "x-csrf-token"):
                self._secrets.add(value)
                if name.lower() == "authorization" and " " in value:
                    self._secrets.add(value.split(" ", 1)[1])
        for redirects in range(11):
            u = parts(url)
            entry = {"method": method if method in ("GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS", "PATCH") else "OTHER",
                     "host": diagnostic_host(url), "proxyMode": self.mode, "status": None, "note": ""}
            self.trace.append(entry)
            conn = None
            try:
                limit = timeout or self.timeout
                if self.metadata_budget:
                    limit = min(limit, self.metadata_budget.timeout())
                conn, absolute, proxy_headers = self._connect(url,limit,trace=entry)
                req = Request(url,headers=headers)
                self.jar.add_cookie_header(req)
                outgoing = dict(req.header_items())
                outgoing.update(proxy_headers)
                outgoing["Host"] = u.netloc
                outgoing["Accept-Encoding"] = "identity"
                path = urlunsplit((u.scheme,u.netloc,u.path or "/",u.query,"")) if absolute else (
                    (u.path or "/")+("?" + u.query if u.query else ""))
                conn.request(method,path,data,outgoing)
                sock = conn.sock
                res = Response(conn,conn.getresponse(),url,sock,self.metadata_budget)
                entry["status"] = res.status
                self.jar.extract_cookies(res,req)
                self._secrets.update(cookie.value for cookie in self.jar if cookie.value)
                if res.status in (301,302,303,307,308) and res.headers.get("Location"):
                    new = urljoin(url,res.headers["Location"])
                    res.close()
                    if parts(new).netloc != u.netloc or parts(new).scheme != u.scheme:
                        if self.remote and data is not None and res.status in (307, 308):
                            raise MediaError("DESTINATION")
                        headers = {k:v for k,v in headers.items() if k.lower() in ("range", "if-range")}
                    if res.status == 303 or (method == "POST" and res.status in (301,302)):
                        method, data = "GET", None
                        headers = {k:v for k,v in headers.items() if not k.lower().startswith("content-")}
                    url = new
                    continue
                if res.status >= 400:
                    try:
                        body = res.read(256 * 1024)
                    except http.client.IncompleteRead as exc:
                        body = exc.partial
                    finally:
                        res.close()
                    raise HTTPError(url,res.status,"网站请求失败",res.headers,io.BytesIO(body))
                return res
            except BaseException as exc:
                if not isinstance(exc, HTTPError):
                    entry["note"] = exc.code if isinstance(exc, MediaError) else type(exc).__name__
                if conn is not None:
                    conn.close()
                raise
        raise MediaError("NETWORK")

    def small(self, url, limit=2*1024**2, **kwargs):
        with self.open(url,**kwargs) as res:
            data = res.read(limit+1)
            if len(data)>limit:
                raise MediaError("DAMAGED")
            return data,res.url

    def test_connection(self, url="https://x.com/"):
        durations, statuses, error = [], [], None
        try:
            conn, _, _ = self._connect(url,5)
            conn.close()
        except Exception as exc:
            error = describe(exc,"connection")
            return {"successes":0,"medianMs":None,"statuses":[],"message":error["message"],"handshake":False}
        for _ in range(3):
            begin = time.monotonic()
            try:
                with self.open(url,headers={"Range":"bytes=0-1023"},timeout=5) as res:
                    res.read(1024)
                    statuses.append(res.status)
                durations.append(round((time.monotonic()-begin)*1000))
            except Exception as exc:
                statuses.append(getattr(exc,"code",None) if isinstance(exc,HTTPError) else None)
                error = describe(exc,"connection")
        return {"successes":len(durations),"medianMs":statistics.median(durations) if durations else None,
                "statuses":statuses,"handshake":True,"message":f"成功连接 {len(durations)} 次。"+
                ("已连到网站，网站限制了请求。" if any(s in (403,429) for s in statuses)
                 else error["message"] if error else "")}

