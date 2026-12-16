import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QDialog, QLabel

import main as main_module
from db import LibraryDB


class LibraryUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = LibraryDB(self.root / "ui.sqlite")
        photo = self.root / "assets" / "real" / "sample.png"
        photo.parent.mkdir(parents=True, exist_ok=True)
        image = QImage(32, 24, QImage.Format_RGB32)
        image.fill(0x336699)
        self.assertTrue(image.save(str(photo)))
        self.book_id = self.db.add_book({
            "title": "Ukázková kniha",
            "author_name": "Test Autor",
            "real_photo_path": "assets/real/sample.png",
            "total_copies": 2,
        })

    def tearDown(self):
        self.tmp.cleanup()

    def test_book_card_and_statistics_page_render_with_real_photo(self):
        with patch.object(main_module, "BASE", self.root):
            book = self.db.list_books()[0]
            card = main_module.BookCard(book, lambda _book: None)
            real_widgets = card.findChildren(main_module.RealBookPhoto)
            self.assertEqual(len(real_widgets), 1)
            self.assertFalse(real_widgets[0].pixmap().isNull())

            stats_page = main_module.StatisticsPage(self.db, lambda: None)
            self.assertEqual(stats_page.top.rowCount(), 1)
            self.assertEqual(stats_page.top.item(0, 0).text(), "Ukázková kniha")
            self.assertEqual(stats_page.top.item(0, 1).text(), "0")

            dialog = main_module.BookDialog(book=book)
            self.assertEqual(dialog.values()["real_photo_path"], "assets/real/sample.png")
            dialog.close()

            page = main_module.CatalogPage(self.db, lambda: None)
            def check_detail_layout(dlg):
                dlg.show()
                self.app.processEvents()
                labels = [w for w in dlg.findChildren(QLabel) if w.isVisible()]
                for i, first in enumerate(labels):
                    rect_a = first.rect().translated(first.mapTo(dlg, first.rect().topLeft()))
                    for second in labels[i + 1:]:
                        rect_b = second.rect().translated(second.mapTo(dlg, second.rect().topLeft()))
                        self.assertFalse(rect_a.intersects(rect_b), f"Overlapping labels: {first.text()} vs {second.text()}")
                return 0
            with patch.object(QDialog, "exec", check_detail_layout):
                page.detail(book)
            page.close()
            card.close()
            stats_page.close()


if __name__ == "__main__":
    unittest.main()
