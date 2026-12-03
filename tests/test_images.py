"""Card images come from Scryfall's WebP versions (gallery/sets.py, gallery/server.py image_path).

After 2027-01-01 Scryfall serves no small, large, art_crop or border_crop JPEGs, keeps the normal JPEG
only under the key "jpeg", and refuses hotlinked PNGs (scryfall.com/blog/new-webp-images-jpeg-deprecations-237).

Run with: python -m unittest tests.test_images
"""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from gallery import server
from gallery.collection import slim
from gallery.sets import face_image, image_url

ID = "fc817e07-c1f3-469f-9cf7-0945dea7400f"
NORMAL = f"https://cards.scryfall.io/normal/front/f/c/{ID}.jpg?1793021181"


def webp(version, face="front"):
    return f"https://cards.scryfall.io/{version}/{face}/f/c/{ID}.webp?1793021181"


class ImageUrlTests(unittest.TestCase):
    def test_each_size_is_its_webp_version(self):
        expected = {"small": "thumb", "normal": "grid", "large": "display", "png": "display",
                    "art_crop": "art", "border_crop": "crop"}
        for size, version in expected.items():
            self.assertEqual(image_url(NORMAL, size), webp(version), size)

    def test_any_url_of_the_face_works(self):
        for source in (webp("grid"), f"https://cards.scryfall.io/png/front/f/c/{ID}.png?1793021181",
                       f"https://cards.scryfall.io/art_crop/front/f/c/{ID}.jpg?1793021181"):
            self.assertEqual(image_url(source, "large"), webp("display"), source)

    def test_back_faces_stay_back_faces(self):
        back = f"https://cards.scryfall.io/normal/back/f/c/{ID}.jpg"
        self.assertEqual(image_url(back, "small"), f"https://cards.scryfall.io/thumb/back/f/c/{ID}.webp")

    def test_only_scryfall_image_addresses(self):
        for source in (None, "", "file:///etc/passwd", f"http://cards.scryfall.io/normal/front/f/c/{ID}.jpg",
                       f"https://evil.example/normal/front/f/c/{ID}.jpg", "https://192.168.1.1/admin"):
            self.assertIsNone(image_url(source, "normal"), source)
        self.assertIsNone(image_url(NORMAL, "huge"))


class FaceImageTests(unittest.TestCase):
    def test_before_and_after_the_rename(self):
        self.assertEqual(face_image({"small": "s", "normal": NORMAL}), NORMAL)
        self.assertEqual(face_image({"jpeg": NORMAL, "grid": webp("grid")}), NORMAL)     # after 2027-01-01
        self.assertEqual(face_image({"grid": webp("grid")}), webp("grid"))
        self.assertIsNone(face_image({}))
        self.assertIsNone(face_image(None))

    def test_slim_keeps_the_new_keys(self):
        card = slim({"image_uris": {"jpeg": NORMAL, "grid": webp("grid"), "art": webp("art"), "highres": "x"}})
        self.assertEqual(set(card["image_uris"]), {"jpeg", "grid", "art"})


class StubGallery:
    """What Gallery.image_path reads."""
    def __init__(self, card=None):
        self.collection = mock.Mock(by_scryfall_id={ID: [mock.Mock(card=card)]} if card else {})
        self.deckbook = mock.Mock(card_data=lambda _: None)
        self.setbook = mock.Mock(image_for=lambda _id, face: NORMAL.replace("/front/", f"/{face}/") if face == "front" else None)
        self.connection = mock.Mock(execute=lambda *_: mock.Mock(fetchone=lambda: None))
        self.lock = threading.Lock()


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class ImagePathTests(unittest.TestCase):
    def setUp(self):
        self.cache = Path(tempfile.mkdtemp())
        patcher = mock.patch.object(server, "IMAGE_CACHE_DIR", self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.requests = []

        def urlopen(request, **_):
            self.requests.append(request)
            return FakeResponse(b"RIFF....WEBP")
        patcher = mock.patch.object(server.urllib.request, "urlopen", urlopen)
        patcher.start()
        self.addCleanup(patcher.stop)

    def path(self, gallery, size="small", face="front", scryfall_id=ID):
        return server.Gallery.image_path(gallery, scryfall_id, face, size)

    def test_downloads_the_webp_version_once(self):
        gallery = StubGallery({"image_uris": {"jpeg": NORMAL}})          # the API after the rename
        path = self.path(gallery)
        self.assertEqual(path, self.cache / "small" / "f" / f"{ID}-front.webp")
        self.assertEqual(path.read_bytes(), b"RIFF....WEBP")
        self.assertEqual(self.requests[0].full_url, webp("thumb"))
        self.assertTrue(self.requests[0].get_header("User-agent").startswith("Cardclops/"))
        self.path(gallery)
        self.assertEqual(len(self.requests), 1)

    def test_any_printing_of_any_set(self):
        self.assertIsNotNone(self.path(StubGallery(), size="art_crop"))
        self.assertEqual(self.requests[0].full_url, f"https://cards.scryfall.io/art/front/f/c/{ID}.webp?1793021181")
        self.assertIsNone(self.path(StubGallery(), face="back"))           # a single-faced card

    def test_images_already_cached_as_jpeg_are_kept(self):
        legacy = self.cache / "large" / "f" / f"{ID}-front.jpg"
        legacy.parent.mkdir(parents=True)
        legacy.write_bytes(b"JPEG")
        self.assertEqual(self.path(StubGallery({"image_uris": {"normal": NORMAL}}), size="large"), legacy)
        self.assertEqual(self.requests, [])

    def test_refuses_what_isnt_a_scryfall_image(self):
        self.assertIsNone(self.path(StubGallery({"image_uris": {"normal": "file:///etc/passwd"}})))
        self.assertIsNone(self.path(StubGallery(), scryfall_id="../../outside"))
        self.assertIsNone(self.path(StubGallery(), size="huge"))
        self.assertEqual(self.requests, [])
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_served_with_its_type(self):
        self.assertEqual(server.IMAGE_TYPES[".webp"], "image/webp")


if __name__ == "__main__":
    unittest.main()
