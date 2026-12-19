"""Only preview fields leave the worker. Signed track URLs live in the in-memory catalog."""
import hashlib
import io
import json
import os
import re
from collections import deque
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from pathlib import PurePosixPath
from urllib.parse import urljoin, urlsplit
from urllib.error import HTTPError

from . import policy
from .download import direct_track, file_metadata, media_file
from .errors import MediaError, diagnostic_details, redact_diagnostic

MAX_ITEMS = 100


def youtube_dl(net, logger=None, failures=None):
    os.environ["YTDLP_NO_PLUGINS"] = "1"
    try:
        import yt_dlp
        from yt_dlp.cookies import YoutubeDLCookieJar
        from yt_dlp.globals import plugin_dirs
        from yt_dlp.networking.common import RequestHandler, Response
        from yt_dlp.networking.exceptions import HTTPError as YtdHTTPError, TransportError
    except ImportError:
        raise MediaError("EXTRACTOR") from None

    # The embedded API has its own cookie helpers, used by site extractors.
    # Keep the extractor and the HTTP handler on the very same in-memory jar.
    plugin_dirs.value = []
    if not isinstance(net.jar,YoutubeDLCookieJar):
        jar = YoutubeDLCookieJar()
        jar.set_policy(net.jar._policy)
        for cookie in net.jar:
            jar.set_cookie(cookie)
        net.jar = jar

    class ControlledRH(RequestHandler):
        _SUPPORTED_URL_SCHEMES = ("http","https")
        _SUPPORTED_PROXY_SCHEMES = ("http","https","socks5","socks5h")

        def _send(self, request):
            try:
                response = net.open(request.url,dict(request.headers),request.method,request.data)
                return Response(response,response.url,response.headers,status=response.status)
            except HTTPError as exc:
                with exc:
                    body = exc.read(256 * 1024) if exc.fp is not None else b""
                raise YtdHTTPError(Response(io.BytesIO(body),exc.url,exc.headers,status=exc.code)) from None
            except MediaError as exc:
                if failures is not None:
                    failures.append(exc)
                raise TransportError(str(exc)) from exc
            except OSError as exc:
                raise TransportError("网络连接失败") from exc

    class ControlledDL(yt_dlp.YoutubeDL):
        def build_request_director(self, *args, **kwargs):
            return super().build_request_director([ControlledRH],[])

        @property
        def cookiejar(self):
            return net.jar

    return ControlledDL({"quiet":True,"noprogress":True,"skip_download":True,
                         "ignoreconfig":True,"external_downloader":{},"enable_file_urls":False,
                         "js_runtimes":{},"remote_components":[],"plugin_dirs":[],
                         "socket_timeout":net.timeout,"proxy":"","cachedir":False,"playlistend":MAX_ITEMS,
                         "logger":logger if logger is not None else CaptureLogger(net)})


class SilentLogger:
    def debug(self, *args): pass
    def warning(self, *args): pass
    def error(self, *args): pass


class CaptureLogger:
    def __init__(self, net):
        self.net = net
        self.lines = deque(maxlen=25)

    def append(self, level, message):
        self.lines.append(f"yt-dlp {level} {redact_diagnostic(message, self.net.redact_values())}")

    def debug(self, message):
        if message.startswith("[") and not message.startswith("[debug]"):
            self.append("进度", message)

    def warning(self, message):
        self.append("警告", message)

    def error(self, message):
        self.append("错误", message)


def duration_ms(value, *, precise=False):
    try:
        ms = Decimal(str(value)) * 1000
        if not ms.is_finite() or ms < 0 or ms >= 2**53:
            return None
        return int(ms.to_integral_value(rounding=ROUND_CEILING)) if precise else round(ms)
    except (InvalidOperation, TypeError, ValueError):
        return None


def estimated_bytes(fmt, duration):
    for key in ("filesize", "filesize_approx"):
        value = fmt.get(key)
        if type(value) in (int, float) and 0 < value < 2**53:
            return round(value)
    rate = fmt.get("tbr")
    if duration and type(rate) in (int, float) and 0 < rate < 10**7:
        return round(rate * duration / 8)
    return None


def format_fields(fmt, *keys):
    return {key: fmt[key] for key in keys if isinstance(fmt.get(key), str) and fmt[key]}


def catalog(info, preselect=None, *, automation=False):
    items, tracks, seen = [], {}, set()
    position = 0

    def visit(entry, depth):
        nonlocal position
        if not entry or depth>8 or position>=MAX_ITEMS:
            return
        policy.check_metadata(entry)
        if entry.get("entries") is not None:
            for child in entry["entries"]:
                if position>=MAX_ITEMS:
                    break
                visit(child,depth+1)
            return
        position += 1
        mid = str(entry.get("id") or "")
        if not mid or mid in seen or entry.get("ext") in ("jpg","jpeg","png","webp"):
            return
        formats = entry.get("formats") or ([entry] if entry.get("url") else [])
        available = {}
        for f in formats:
            if f.get("has_drm") or f.get("is_drm") or not f.get("url"):
                continue
            if f.get("ext") in ("mhtml","jpg","png","webp") or f.get("protocol") in ("mhtml","data"):
                continue
            fid = str(f.get("format_id") or "direct")
            available[fid] = {**f,"format_id":fid,"http_headers":{**(entry.get("http_headers") or {}),
                                                                  **(f.get("http_headers") or {})}}
        if not available:
            if any(f.get("has_drm") or f.get("is_drm") for f in formats):
                raise MediaError("DRM")
            return
        video = [f for f in available.values() if f.get("vcodec") != "none"]
        audio = [f for f in available.values() if f.get("acodec") != "none"]
        video.sort(key=lambda f:tuple(f.get(k) or 0 for k in
                                      ("height","width","fps","source_preference","tbr")),reverse=True)
        best = video[0]["format_id"] if video else None
        audio.sort(key=lambda f:(f.get("language_preference") or 0,
                                 "original" in str(f.get("format_note","")).lower(),
                                 f.get("abr") or f.get("tbr") or 0, f["format_id"]==best),reverse=True)
        if not video and not audio:
            return
        source_ext = (video or audio)[0].get("ext") or entry.get("ext")
        source = {"sourceExt": source_ext} if isinstance(source_ext, str) and source_ext else {}
        seen.add(mid)
        tracks[mid] = available
        silent_gif = not audio and (entry.get("ext")=="gif" or entry.get("is_animated_gif")
                                    or "twitter" in str(entry.get("extractor_key",entry.get("extractor",""))).lower())
        index = entry.get("playlist_index") or position
        duration = duration_ms(entry.get("duration"), precise=automation)
        author = next((entry[k] for k in ("uploader", "creator", "channel")
                       if isinstance(entry.get(k), str) and entry[k]), None)
        items.append({**source, "id":mid,"title":entry.get("title") or "未命名媒体","index":index, "author":author,
                      "durationMs":duration,
                      "selected":preselect is None or index==preselect,"label":"动图・无声" if silent_gif else "",
                      "qualities":[{"id":f["format_id"],"width":f.get("width") or 0,"height":f.get("height") or 0,
                                    "fps":f.get("fps") or 0,"hasAudio":f in audio,
                                    "directFile":direct_track(f),
                                    "estimatedBytes":estimated_bytes(f, duration),
                                    **format_fields(f, "ext", "vcodec", "acodec")} for f in video],
                      "audioTracks":[{"id":f["format_id"],"language":f.get("language") or "未标注",
                                      "name":f.get("format_note") or "原始音轨","channels":f.get("audio_channels") or 0,
                                      "kbps":f.get("abr") or 0,"embedded":f in video,
                                      "directFile":direct_track(f),
                                      **format_fields(f, "ext", "acodec")} for f in audio],
                      "covers":[{"id":str(c.get("id",i)),"url":c["url"],"width":c.get("width") or 0,
                                 "height":c.get("height") or 0} for i,c in enumerate(entry.get("thumbnails") or [])
                                if c.get("url","").startswith(("http://","https://"))],
                      "defaultVideo":best,"defaultAudio":audio[0]["format_id"] if audio else None})
        if automation and (entry.get("is_live") or entry.get("live_status") in ("is_live", "is_upcoming", "post_live")):
            items[-1]["reasonCode"] = "LIVE"
    visit(info,0)
    if not items:
        raise MediaError("NO_MEDIA")
    return items, tracks


def direct_info(url,net):
    with net.open(url,headers={"Range":"bytes=0-65535"}) as response:
        head = response.read(65536)
        mime = response.headers.get_content_type()
        final = response.url
        metadata = file_metadata(response, False, None)
    ext, name = metadata["extension"], metadata["filename"]
    fid = "direct"
    if head.lstrip(b"\xef\xbb\xbf").startswith(b"#EXTM3U"):
        raw, final = net.small(final)
        playlist = raw.decode("utf-8-sig")
        policy.check_hls(playlist)
        formats = hls_formats(playlist, final)
        if formats:
            return {"id":hashlib.sha256(url.encode()).hexdigest(),"title":name,
                    "formats":formats}
        ext, fid = "mp4", "hls"
    elif not media_file(metadata, head) and not (mime == "image/gif" and head.startswith(b"GIF8")):
        raise MediaError("NO_MEDIA")
    policy.check_mp4(head)
    return {"id":hashlib.sha256(url.encode()).hexdigest(),"url":final,"title":name,
            "format_id":fid,"ext":ext,"mime":mime,"vcodec":"none" if mime.startswith("audio/") else None,
            "protocol":"m3u8_native" if fid=="hls" else urlsplit(final).scheme}


def hls_formats(playlist, base):
    import re
    def attrs(line):
        return {k:v.strip('"') for k,v in re.findall(
            r'(?:^|,)([A-Z0-9-]+)=("[^"]*"|[^,]*)',line.partition(":")[2])}
    formats = []
    lines = [line.strip() for line in playlist.splitlines() if line.strip()]
    groups = set()
    for line in lines:
        if not line.startswith("#EXT-X-MEDIA:"):
            continue
        row = attrs(line)
        if row.get("TYPE")=="AUDIO" and row.get("URI"):
            group = row.get("GROUP-ID","")
            groups.add(group)
            fid = "audio-"+group+"-"+row.get("NAME",row["URI"])
            formats.append({"format_id":fid,"vcodec":"none","url":urljoin(base,row["URI"]),
                            "language":row.get("LANGUAGE"),"format_note":row.get("NAME"),
                            "language_preference":int(row.get("DEFAULT")=="YES"),
                            "manifest_url":base,"protocol":"m3u8_native"})
    for index,line in enumerate(lines[:-1]):
        if not line.startswith("#EXT-X-STREAM-INF:"):
            continue
        row = attrs(line)
        width,_,height = row.get("RESOLUTION","0x0").partition("x")
        formats.append({"format_id":"variant-"+str(index),"width":int(width or 0),"height":int(height or 0),
                        "tbr":int(row.get("BANDWIDTH",0))/1000,"fps":float(row.get("FRAME-RATE",0)),
                        "acodec":"none" if row.get("AUDIO") in groups else None,
                        "url":urljoin(base,lines[index+1]),"manifest_url":base,"protocol":"m3u8_native"})
    return formats


MIYOUSHE_HOSTS = frozenset({"miyoushe.com", "www.miyoushe.com", "m.miyoushe.com", "bbs.mihoyo.com"})
MIYOUSHE_POST_RE = re.compile(r"(?:^|/)article/([0-9]+)(?:/|$)")
MIYOUSHE_API = "https://bbs-api.miyoushe.com/post/wapi/getPostFull?post_id={post_id}"
MIYOUSHE_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def miyoushe_post_id(url):
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    if host not in MIYOUSHE_HOSTS:
        return None
    for candidate in (u.path, u.fragment):
        match = MIYOUSHE_POST_RE.search(candidate or "")
        if match:
            return match.group(1)
    return None


def miyoushe_info(url, post_id, net):
    api_url = MIYOUSHE_API.format(post_id=post_id)
    headers = {
        "Referer": "https://www.miyoushe.com/",
        "User-Agent": MIYOUSHE_UA,
        "Accept": "application/json, text/plain, */*",
    }
    raw, _ = net.small(api_url, headers=headers)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise MediaError("EXTRACTOR") from None
    if not isinstance(payload, dict) or payload.get("retcode") != 0:
        raise MediaError("NO_MEDIA")
    data = payload.get("data") or {}
    post_wrap = data.get("post") or {}
    post = post_wrap.get("post") or {}
    user = post_wrap.get("user") or {}
    vod_list = post_wrap.get("vod_list") or []
    subject = str(post.get("subject") or "").strip() or f"米游社视频 {post_id}"
    author = str(user.get("nickname") or "").strip() or None
    entries = []
    for idx, vod in enumerate(vod_list, 1):
        if not isinstance(vod, dict):
            continue
        resolutions = list(vod.get("resolutions") or []) or list(vod.get("backup_resolutions") or [])
        formats = []
        seen_ids = set()
        for r_idx, res in enumerate(resolutions):
            if not isinstance(res, dict):
                continue
            media_url = str(res.get("url") or "").strip()
            if not media_url.startswith(("http://", "https://")):
                continue
            definition = str(res.get("definition") or res.get("label") or f"v{r_idx + 1}").strip()
            fid = definition if definition not in seen_ids else f"{definition}-{r_idx + 1}"
            seen_ids.add(fid)
            ext = str(res.get("format") or "mp4").strip().lower() or "mp4"
            try:
                size = int(res.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
            try:
                bitrate = int(res.get("bitrate") or 0)
            except (TypeError, ValueError):
                bitrate = 0
            formats.append({
                "format_id": fid,
                "url": media_url,
                "ext": ext,
                "width": int(res.get("width") or 0),
                "height": int(res.get("height") or 0),
                "filesize": size if size > 0 else None,
                "tbr": bitrate / 1000 if bitrate > 0 else None,
                "vcodec": "h264",
                "acodec": "aac",
                "protocol": urlsplit(media_url).scheme,
                "http_headers": {"Referer": "https://www.miyoushe.com/", "User-Agent": MIYOUSHE_UA},
            })
        if not formats:
            continue
        raw_dur = vod.get("duration")
        try:
            dur_sec = float(raw_dur) / 1000.0 if raw_dur and float(raw_dur) > 0 else None
        except (TypeError, ValueError):
            dur_sec = None
        cover = str(vod.get("cover") or "").strip()
        vid = str(vod.get("id") or f"miyoushe-{post_id}-{idx}")
        title = subject if len(vod_list) == 1 else f"{subject} ({idx})"
        entries.append({
            "id": vid,
            "title": title,
            "uploader": author,
            "duration": dur_sec,
            "ext": formats[0]["ext"],
            "formats": formats,
            "thumbnails": [{"id": "cover", "url": cover}] if cover.startswith(("http://", "https://")) else [],
            "playlist_index": idx,
            "extractor_key": "Miyoushe",
        })
    if not entries:
        raise MediaError("NO_MEDIA")
    if len(entries) == 1:
        return entries[0]
    return {"id": f"miyoushe-{post_id}", "title": subject, "entries": entries}


def extract(url, net, *, automation=False):
    logger = CaptureLogger(net)
    failures = deque(maxlen=1)
    try:
        url, index = policy.normalize(url)
        post_id = miyoushe_post_id(url)
        if post_id:
            return catalog(miyoushe_info(url, post_id, net), index, automation=automation)
        if PurePosixPath(urlsplit(url).path).suffix.lower() in (
                ".mp4",".webm",".mkv",".mp3",".m4a",".mov",".m3u8",".ts",".aac",".ogg"):
            return catalog(direct_info(url,net),index,automation=automation)
        try:
            with youtube_dl(net, logger, failures) as ydl:
                info = ydl.extract_info(url,download=False)
            if failures:
                raise failures[0]
            return catalog(info,index,automation=automation)
        except MediaError as exc:
            if exc.code == "EXTRACTOR" and urlsplit(url).hostname not in policy.X_HOSTS:
                try:
                    return catalog(direct_info(url,net),index,automation=automation)
                except MediaError as fallback:
                    if fallback.code != "NO_MEDIA":
                        raise
            raise
    except Exception as exc:
        context = net.diagnostic(url)
        context["trace"].extend(logger.lines)
        context["secrets"] = net.redact_values()
        error = failures[0] if failures else exc
        if not failures and context["host"] in policy.X_HOSTS:
            message = str(exc).lower()
            login = re.search(r"\b(?:authentication|log[ -]?in|nsfw|expired)\b", message)
            restricted = login or re.search(
                r"no video could be found|\b(?:sensitive|age(?:[- ]restricted)?|sign in)\b|use --cookies",
                message)
            empty = isinstance(exc, MediaError) and exc.code == "NO_MEDIA"
            if not net.has_cookies and (empty or restricted):
                error = MediaError("X_LOGIN_HINT", raw=exc)
            elif net.has_cookies and login:
                error = MediaError("LOGIN", raw=exc)
        error.debug = diagnostic_details(error, "extract", context)
        if error is exc:
            raise
        raise error from None

