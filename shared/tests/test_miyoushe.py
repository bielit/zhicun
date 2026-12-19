import json
import unittest

from shared.engine.errors import MediaError
from shared.engine.extract import extract, miyoushe_post_id


class _FakeNet:
    def __init__(self, payload):
        self.payload = payload
        self.has_cookies = False
        self.seen_urls = []

    def small(self, url, headers=None):
        self.seen_urls.append((url, headers))
        return json.dumps(self.payload).encode("utf-8"), url

    def diagnostic(self, url):
        return {"host": "m.miyoushe.com", "proxyMode": "direct", "hasCookies": False, "trace": []}

    def redact_values(self):
        return set()


class MiyousheExtractTests(unittest.TestCase):
    def test_post_id_matching_across_mobile_and_web_urls(self):
        self.assertEqual(
            miyoushe_post_id("https://m.miyoushe.com/zzz?channel=miyousheluodi/#/article/80383648"),
            "80383648",
        )
        self.assertEqual(
            miyoushe_post_id("https://www.miyoushe.com/ys/article/12345678"),
            "12345678",
        )
        self.assertEqual(
            miyoushe_post_id("https://bbs.mihoyo.com/sr/article/99887766/"),
            "99887766",
        )
        self.assertIsNone(miyoushe_post_id("https://example.com/zzz/#/article/80383648"))
        self.assertIsNone(miyoushe_post_id("https://www.miyoushe.com/zzz/home"))

    def test_extract_single_video_with_multiple_resolutions(self):
        net = _FakeNet({
            "retcode": 0,
            "message": "OK",
            "data": {
                "post": {
                    "post": {"subject": "《绝区零》测试视频"},
                    "user": {"nickname": "绝区零"},
                    "vod_list": [{
                        "id": "vod-1",
                        "duration": 125500,
                        "cover": "https://upload-bbs.miyoushe.com/cover.jpg",
                        "resolutions": [
                            {
                                "definition": "720P",
                                "url": "https://prod-vod-sign.miyoushe.com/v720.mp4",
                                "width": 1280,
                                "height": 720,
                                "format": "MP4",
                                "size": "12345678",
                                "bitrate": 1500000,
                            },
                            {
                                "definition": "1080P",
                                "url": "https://prod-vod-sign.miyoushe.com/v1080.mp4",
                                "width": 1920,
                                "height": 1080,
                                "format": "MP4",
                                "size": "34567890",
                                "bitrate": 3500000,
                            },
                        ],
                    }],
                }
            },
        })
        items, tracks = extract("https://m.miyoushe.com/zzz?channel=miyousheluodi/#/article/80383648", net)
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["title"], "《绝区零》测试视频")
        self.assertEqual(item["author"], "绝区零")
        self.assertEqual(item["durationMs"], 125500)
        self.assertEqual(item["defaultVideo"], "1080P")
        self.assertEqual(item["sourceExt"], "mp4")
        self.assertEqual([q["id"] for q in item["qualities"]], ["1080P", "720P"])
        self.assertTrue(item["qualities"][0]["directFile"])
        self.assertEqual(tracks["vod-1"]["1080P"]["url"], "https://prod-vod-sign.miyoushe.com/v1080.mp4")

    def test_extract_post_without_video_raises_no_media(self):
        net = _FakeNet({
            "retcode": 0,
            "data": {"post": {"post": {"subject": "纯图文帖"}, "vod_list": []}},
        })
        with self.assertRaises(MediaError) as exc:
            extract("https://www.miyoushe.com/zzz/article/80383648", net)
        self.assertEqual(exc.exception.code, "NO_MEDIA")

    def test_direct_dial_prefers_ipv4_and_falls_back_on_timeout(self):
        from unittest.mock import MagicMock, patch
        from shared.engine.transport import Transport

        fake_sock = MagicMock()
        tried = []

        def fake_connect(addr, timeout):
            tried.append(addr[0])
            if addr[0] == "183.240.213.48":
                raise TimeoutError("timed out")
            return fake_sock

        with patch("shared.engine.transport.socket.create_connection", side_effect=fake_connect):
            sock = Transport._dial_direct(
                ["2409:8c54:1005:603:3::20", "183.240.213.48", "120.233.176.61"],
                443,
                10.0,
            )
        self.assertIs(sock, fake_sock)
        self.assertEqual(tried, ["183.240.213.48", "120.233.176.61"])
        fake_sock.settimeout.assert_called_with(10.0)


if __name__ == "__main__":
    unittest.main()
