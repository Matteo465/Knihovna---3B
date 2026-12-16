import csv
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import db as db_module
from db import LibraryDB


class LibraryDBTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = LibraryDB(self.root / "library.sqlite")
        self.book_id = self.db.add_book({"title": "Testovací kniha", "author_name": "Autor",
                                         "genre": "Román", "isbn": "9780000000001", "total_copies": 2})
        self.reader_id = self.db.add_reader("Čtenář Testovací", "reader@example.test", "123")

    def tearDown(self):
        self.tmp.cleanup()

    def due(self, days=30):
        return (date.today() + timedelta(days=days)).isoformat()

    def test_create_return_and_history(self):
        loan_id = self.db.create_loan(self.book_id, self.reader_id, self.due())
        self.assertEqual(self.db.stats()["borrowed"], 1)
        self.db.return_loan(loan_id)
        self.assertIsNotNone(self.db.list_loans()[0]["return_date"])
        self.assertEqual(self.db.stats()["borrowed"], 0)
        self.assertEqual(self.db.audit_history()[0]["action"], "returned")

    def test_cannot_loan_unavailable_book(self):
        single = self.db.add_book({"title": "Jediná", "author_name": "Autor", "total_copies": 1})
        self.db.create_loan(single, self.reader_id, self.due())
        with self.assertRaisesRegex(ValueError, "není dostupná"):
            self.db.create_loan(single, self.reader_id, self.due())

    def test_book_search_includes_title_author_genre_and_isbn(self):
        self.assertEqual(len(self.db.list_books("Testovací")), 1)
        self.assertEqual(len(self.db.list_books("Autor")), 1)
        self.assertEqual(len(self.db.list_books("Román")), 1)
        self.assertEqual(len(self.db.list_books("9780000000001")), 1)
        self.assertEqual(self.db.list_books("neexistuje"), [])

    def test_update_preserves_author_photo_and_cover(self):
        with self.db.connect() as con:
            con.execute("UPDATE authors SET photo_path='authors/a.jpg' WHERE name='Autor'")
            con.execute("UPDATE books SET cover_path='covers/b.jpg', real_photo_path='assets/real/b.jpg' WHERE id=?", (self.book_id,))
        book = self.db.list_books()[0]
        self.db.update_book(self.book_id, {**book, "title": "Upravený titul"})
        updated = self.db.list_books()[0]
        self.assertEqual(updated["author_photo_path"], "authors/a.jpg")
        self.assertEqual(updated["cover_path"], "covers/b.jpg")
        self.assertEqual(updated["real_photo_path"], "assets/real/b.jpg")

    def test_real_photo_path_persists_in_add_and_json_import(self):
        book_id = self.db.add_book({
            "title": "Kniha s fotkou",
            "author_name": "Fotograf",
            "binding": "Pevná vazba",
            "real_photo_path": "assets/real/kniha.jpg",
        })
        saved = next(item for item in self.db.list_books() if item["id"] == book_id)
        self.assertEqual(saved["real_photo_path"], "assets/real/kniha.jpg")
        self.assertEqual(saved["binding"], "Pevná vazba")
        backup = self.db.export_json(self.root / "with_photo.json")
        target = LibraryDB(self.root / "imported.sqlite")
        target.import_json(backup)
        imported = next(item for item in target.list_books() if item["title"] == "Kniha s fotkou")
        self.assertEqual(imported["real_photo_path"], "assets/real/kniha.jpg")
        self.assertEqual(imported["binding"], "Pevná vazba")

    def test_cannot_reduce_copies_below_active_loans(self):
        self.db.create_loan(self.book_id, self.reader_id, self.due())
        with self.assertRaisesRegex(ValueError, "nelze snížit"):
            self.db.update_book(self.book_id, {"title": "Testovací kniha", "author_name": "Autor", "total_copies": 0})
        self.assertEqual(self.db.list_books()[0]["available_copies"], 1)

    def test_database_trigger_prevents_overloaning_outside_application(self):
        self.db.create_loan(self.book_id, self.reader_id, self.due())
        self.db.create_loan(self.book_id, self.reader_id, self.due())
        with self.db.connect() as con, self.assertRaises(sqlite3.IntegrityError):
            con.execute("UPDATE books SET total_copies=0 WHERE id=?", (self.book_id,))
        with self.db.connect() as con, self.assertRaises(sqlite3.IntegrityError):
            con.execute("INSERT INTO loans(book_id,reader_id,loan_date,due_date) VALUES(?,?,?,?)",
                        (self.book_id, self.reader_id, date.today().isoformat(), self.due()))

    def test_invalid_or_past_due_date_is_rejected(self):
        for value in ("2026-99-99", "not-a-date", "2000-01-01"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.db.create_loan(self.book_id, self.reader_id, value)

    def test_reader_code_and_email_validation(self):
        reader = self.db.list_readers()[0]
        self.assertEqual(reader["reader_code"], f"SL-{self.reader_id:06d}")
        with self.assertRaisesRegex(ValueError, "E-mail"):
            self.db.add_reader("Další Čtenář", "neplatný-email")

    def test_stats_and_popular_books_are_real_values(self):
        self.db.create_loan(self.book_id, self.reader_id, self.due())
        self.db.return_loan(self.db.list_loans()[0]["id"])
        self.db.create_loan(self.book_id, self.reader_id, self.due())
        stats = self.db.stats()
        self.assertEqual((stats["copies"], stats["available"], stats["borrowed"], stats["readers"]), (2, 1, 1, 1))
        self.assertEqual(self.db.top_books()[0]["loan_count"], 2)

    def test_stats_count_upcoming_and_overdue_loans(self):
        loan_id = self.db.create_loan(self.book_id, self.reader_id, self.due(3))
        self.assertEqual(self.db.stats()["due_soon"], 1)
        with self.db.connect() as con:
            con.execute("UPDATE loans SET loan_date=?,due_date=? WHERE id=?",
                        ((date.today()-timedelta(days=10)).isoformat(), (date.today()-timedelta(days=1)).isoformat(), loan_id))
        self.assertEqual(self.db.stats()["overdue"], 1)

    def test_csv_export_escapes_spreadsheet_formulas(self):
        self.db.add_book({"title": "=1+1", "author_name": "@SUM(A1:A2)"})
        target = self.db.export_csv(self.root / "export")
        with target.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream, delimiter=";"))
        self.assertIn("'=1+1", [row[0] for row in rows])
        self.assertIn("'@SUM(A1:A2)", [row[1] for row in rows])

    def test_json_import_is_repeatable_and_keeps_history(self):
        self.db.create_loan(self.book_id, self.reader_id, self.due())
        backup = self.db.export_json(self.root / "export.json")
        target = LibraryDB(self.root / "other.sqlite")
        self.assertEqual(target.import_json(backup)["loans"], 1)
        self.assertEqual(target.import_json(backup)["loans"], 0)
        self.assertEqual(target.stats()["borrowed"], 1)

    def test_database_backup_and_restore(self):
        backup = self.db.backup(self.root / "backup.sqlite")
        self.db.add_book({"title": "Navíc", "author_name": "Autor"})
        self.db.restore(backup)
        self.assertEqual(len(self.db.list_books()), 1)
        with self.db.connect() as con:
            self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_migration_preserves_legacy_rows(self):
        legacy = self.root / "legacy.sqlite"
        with sqlite3.connect(legacy, factory=db_module.ManagedConnection) as con:
            con.executescript("""CREATE TABLE authors(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL,photo_path TEXT,openlibrary_key TEXT);
                CREATE TABLE books(id INTEGER PRIMARY KEY,title TEXT NOT NULL,author_id INTEGER REFERENCES authors(id),genre TEXT,isbn TEXT UNIQUE,year TEXT,description TEXT,cover_path TEXT,total_copies INTEGER NOT NULL DEFAULT 1,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE readers(id INTEGER PRIMARY KEY,name TEXT NOT NULL,email TEXT UNIQUE,phone TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE loans(id INTEGER PRIMARY KEY,book_id INTEGER NOT NULL REFERENCES books(id),reader_id INTEGER NOT NULL REFERENCES readers(id),loan_date TEXT NOT NULL,due_date TEXT NOT NULL,return_date TEXT);
                INSERT INTO authors(name) VALUES('Legacy autor');
                INSERT INTO books(title,author_id) VALUES('Legacy kniha',1);
                INSERT INTO readers(name) VALUES('Legacy čtenář');""")
        migrated = LibraryDB(legacy)
        self.assertEqual(migrated.list_books()[0]["title"], "Legacy kniha")
        self.assertEqual(migrated.list_readers()[0]["reader_code"], "SL-000001")
        with migrated.connect() as con:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 6)
            cols = {row[1] for row in con.execute("PRAGMA table_info(books)")}
            self.assertIn("real_photo_path", cols)
            self.assertIn("binding", cols)

    def test_system_backup_bundle_restores_database_and_assets(self):
        backup_root = self.root / "project"
        assets = backup_root / "assets" / "test"
        assets.mkdir(parents=True, exist_ok=True)
        image = assets / "backup-test.txt"
        image.write_text("asset", encoding="utf-8")
        with patch.object(db_module, "ROOT", backup_root):
            with self.db.connect() as con:
                con.execute("UPDATE books SET cover_path=? WHERE id=?", (str(image.relative_to(backup_root)), self.book_id))
            bundle = self.db.backup_bundle(self.root / "system.zip")
        restore_root = self.root / "restored_project"
        with patch.object(db_module, "ROOT", restore_root):
            other = LibraryDB(self.root / "restored.sqlite")
            other.restore_bundle(bundle)
            self.assertEqual(other.list_books()[0]["cover_path"], "assets/test/backup-test.txt")
            self.assertEqual((restore_root / "assets" / "test" / "backup-test.txt").read_text(encoding="utf-8"), "asset")


if __name__ == "__main__":
    unittest.main()
