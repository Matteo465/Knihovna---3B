import io
import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from catalog_api import ImageRedirectHandler, MAX_IMAGE_BYTES, download_image, search_open_library


class FakeResponse:
    def __init__(self, data=b"", headers=None):
        self.data = io.BytesIO(data)
        self.headers = headers or {}
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self, size=-1): return self.data.read(size)


class CatalogApiTests(unittest.TestCase):
    def test_search_parses_metadata_and_image_urls(self):
        payload = {"docs": [{"title": "Kniha", "author_name": ["Autor"], "author_key": ["OL123A"],
                              "cover_i": 42, "isbn": ["9780306406157"], "subject": ["Román"],
                              "first_sentence": ["První věta."]}]}
        response = FakeResponse(json.dumps(payload).encode())
        with patch("catalog_api.urllib.request.urlopen", return_value=response):
            result = search_open_library(" kniha ")[0]
        self.assertEqual(result["description"], "První věta.")
        self.assertEqual(result["cover_url"], "https://covers.openlibrary.org/b/id/42-L.jpg")
        self.assertEqual(result["author_photo_url"], "https://covers.openlibrary.org/a/olid/OL123A-M.jpg")

    def test_image_download_rejects_non_openlibrary_hosts(self):
        for url in ("http://covers.openlibrary.org/image.jpg", "https://example.com/image.jpg"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                download_image(url, Path(tempfile.gettempdir()) / "smart-library-test")

    def test_image_redirect_allows_archive_org_and_blocks_other_hosts(self):
        handler = ImageRedirectHandler()
        request = urllib.request.Request("https://covers.openlibrary.org/image.jpg")
        self.assertIsNotNone(handler.redirect_request(request, None, 302, "Found", {}, "https://ia800505.us.archive.org/image.jpg"))
        with self.assertRaises(urllib.error.HTTPError) as error:
            handler.redirect_request(request, None, 302, "Found", {}, "https://example.com/image.jpg")
        error.exception.close()

    def test_image_download_enforces_declared_size_before_read(self):
        class NoReadResponse(FakeResponse):
            def read(self, size=-1): raise AssertionError("oversized response should not be read")
        class FakeOpener:
            def open(self, *_args, **_kwargs): return response
        response = NoReadResponse(headers={"Content-Length": str(MAX_IMAGE_BYTES + 1)})
        with tempfile.TemporaryDirectory() as folder, patch("catalog_api.urllib.request.build_opener", return_value=FakeOpener()):
            with self.assertRaisesRegex(ValueError, "8 MB"):
                download_image("https://covers.openlibrary.org/b/id/999-L.jpg", folder)
            self.assertEqual(list(Path(folder).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
