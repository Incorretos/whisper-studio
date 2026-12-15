"""Find Facebook MP4s already exposed in a publication's HTML."""

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler


class FacebookSourceError(ValueError):
    pass


_LEGACY_QUALITY = {
    "browser_native_hd_url": "HD",
    "browser_native_sd_url": "SD",
    "playable_url_quality_hd": "HD",
    "playable_url": "SD",
    "hd_src": "HD",
    "sd_src": "SD",
}
_PLAYER_FIELDS = tuple(
    f'"{field}"' for field in ("progressive_urls", "progressive_url", *_LEGACY_QUALITY)
)


def is_facebook_cdn_mp4(url):
    try:
        address = urlsplit(url)
        return (
            address.scheme == "https"
            and (address.hostname or "").endswith(".fbcdn.net")
            and address.username is None
            and address.password is None
            and address.port in (None, 443)
            and address.path.lower().endswith(".mp4")
        )
    except ValueError:
        return False


class FacebookMediaRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_facebook_cdn_mp4(newurl):
            raise HTTPError(req.full_url, code, msg, headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass(frozen=True)
class FacebookVideo:
    video_id: str
    post_url: str
    sources: tuple[tuple[str, str], ...]


class _PageScripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.in_script = False
        self.payloads = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.in_script = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False

    def handle_data(self, data):
        if self.in_script and any(field in data for field in _PLAYER_FIELDS):
            self.payloads.append(data)


def _objects(node):
    pending = [node]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            yield item
            pending.extend(reversed(item.values()))
        elif isinstance(item, list):
            pending.extend(reversed(item))


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _is_video(node):
    return "Video" in (node.get("__typename"), node.get("__isMedia"))


def _attached_videos(node):
    if _is_video(node):
        yield node
    elif node.get("__typename") == "Story":
        sections = _mapping(node.get("comet_sections"))
        content = _mapping(sections.get("content"))
        attachments = node.get("attachments") or _mapping(content.get("story")).get("attachments")
        if not isinstance(attachments, list):
            return
        for attachment in attachments:
            attachment = _mapping(attachment)
            styles = _mapping(attachment.get("styles"))
            media = _mapping(attachment.get("media") or _mapping(styles.get("attachment")).get("media"))
            if _is_video(media):
                yield media


def _facebook_post_url(value, video_id):
    if isinstance(value, str):
        try:
            url = urlsplit(value)
            host = url.hostname or ""
            if url.scheme == "https" and (host == "facebook.com" or host.endswith(".facebook.com")):
                if url.username is None and url.password is None and url.port in (None, 443):
                    if re.search(r"/(?:permalink|posts|reel|videos)/", url.path):
                        return url._replace(query="", fragment="").geturl()
        except ValueError:
            pass
    return f"https://www.facebook.com/watch/?v={video_id}"


def _player_objects(node):
    """Read the selected video's player fields and avoid related content."""
    yield node
    for field, value in node.items():
        name = field.lower()
        if not isinstance(value, dict) or _is_video(value) or value.get("__typename") == "Story":
            continue
        if any(part in name for part in ("preview", "thumbnail", "related", "recommend", "ad_")):
            continue
        if any(part in name for part in ("delivery", "playback", "player")):
            yield from _player_objects(value)


def _progressive_sources(video):
    for payload in _player_objects(video):
        entries = payload.get("progressive_urls")
        if isinstance(entries, list):
            for entry in entries:
                yield from _progressive_entry(_mapping(entry))
        yield from _progressive_entry(payload)
        for field, quality in _LEGACY_QUALITY.items():
            url = payload.get(field)
            if isinstance(url, str) and is_facebook_cdn_mp4(url):
                yield url, quality


def _progressive_entry(entry):
    url = entry.get("progressive_url")
    if isinstance(url, str) and is_facebook_cdn_mp4(url):
        quality = str(_mapping(entry.get("metadata")).get("quality", "MP4")).upper()
        yield url, quality


def _source_expiry(url):
    timestamp = parse_qs(urlsplit(url).query).get("oe", ["0"])[0]
    try:
        return int(timestamp, 16)
    except ValueError:
        return 0


def extract_facebook_video(page_source):
    parser = _PageScripts()
    parser.feed(page_source)
    parser.close()

    primary_ids = set()
    post_urls = {}
    sources_by_id = {}
    for script in parser.payloads:
        try:
            payload = json.loads(script)
        except (ValueError, RecursionError):
            continue
        for obj in _objects(payload):
            video_id = str(obj.get("id", ""))
            if _is_video(obj) and re.fullmatch(r"\d+", video_id):
                sources = list(_progressive_sources(obj))
                if sources:
                    distinct = sources_by_id.setdefault(video_id, {})
                    for url, quality in sources:
                        path = urlsplit(url).path
                        previous = distinct.get(path)
                        if previous is None or _source_expiry(url) > _source_expiry(previous[0]):
                            distinct[path] = (url, quality)
            data = obj.get("data")
            if not isinstance(data, dict):
                continue
            for field in ("node_v2", "node", "video", "story"):
                node = data.get(field)
                if not isinstance(node, dict):
                    continue
                for video in _attached_videos(node):
                    attached_id = str(video.get("id", ""))
                    if re.fullmatch(r"\d+", attached_id):
                        primary_ids.add(attached_id)
                        post_urls[attached_id] = _facebook_post_url(
                            node.get("permalink_url") or video.get("permalink_url"), attached_id
                        )

    if len(primary_ids) > 1:
        raise FacebookSourceError(
            "O código contém mais de um vídeo na publicação. Abra o vídeo individualmente "
            "no Facebook e copie o código-fonte dessa página."
        )
    if not primary_ids and sources_by_id:
        raise FacebookSourceError(
            "Abra a publicação do vídeo individualmente no Facebook e copie o código-fonte dessa página."
        )
    video_id = next(iter(primary_ids), None)
    if not video_id or video_id not in sources_by_id:
        raise FacebookSourceError(
            "O Facebook não incluiu um MP4 para esse vídeo no código copiado. "
            "Abra a publicação, recarregue a página e copie o código-fonte novamente."
        )
    priority = {"HD": 0, "SD": 1}
    sources = sorted(sources_by_id[video_id].values(), key=lambda source: priority.get(source[1], 2))
    return FacebookVideo(video_id, post_urls.get(video_id) or _facebook_post_url(None, video_id), tuple(sources))
