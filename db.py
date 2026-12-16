"""SQLite persistence, validation, migration, and exports for SMART LIBRARY."""
from __future__ import annotations

import csv
import json
import re
import shutil
import sqlite3
import tempfile
from datetime import date
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
SCHEMA_FILE = ROOT / "sql" / "schema.sql"
SCHEMA_VERSION = 6


class ManagedConnection(sqlite3.Connection):
    """Connection context manager that commits or rolls back and always closes."""
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


class LibraryDB:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.migrate()
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    def connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=10, factory=ManagedConnection)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=10000")
        return con

    def migrate(self) -> None:
        """Apply forward-only, idempotent migrations while preserving existing rows."""
        with self.connect() as con:
            con.execute("PRAGMA journal_mode=WAL")
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"Databáze je novější než aplikace (verze {version}).")
            if version < 1:
                con.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
                version = 1
            if version < 2:
                cols = {row[1] for row in con.execute("PRAGMA table_info(readers)")}
                if "reader_code" not in cols:
                    con.execute("ALTER TABLE readers ADD COLUMN reader_code TEXT")
                con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_readers_code ON readers(reader_code)")
                con.execute("""CREATE TABLE IF NOT EXISTS audit_log(
                    id INTEGER PRIMARY KEY, entity_type TEXT NOT NULL, entity_id INTEGER,
                    action TEXT NOT NULL, details TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
                for row in con.execute("SELECT id FROM readers WHERE reader_code IS NULL"):
                    con.execute("UPDATE readers SET reader_code=? WHERE id=?", (f"SL-{row['id']:06d}", row["id"]))
                version = 2
            if version < 3:
                con.executescript("""CREATE TRIGGER IF NOT EXISTS prevent_overloaned_inventory
                    BEFORE INSERT ON loans WHEN NEW.return_date IS NULL BEGIN
                    SELECT CASE WHEN (SELECT total_copies FROM books WHERE id=NEW.book_id) <=
                        (SELECT COUNT(*) FROM loans WHERE book_id=NEW.book_id AND return_date IS NULL)
                        THEN RAISE(ABORT,'Kniha není dostupná.') END;
                    END;
                    CREATE TRIGGER IF NOT EXISTS prevent_inventory_below_loans
                    BEFORE UPDATE OF total_copies ON books BEGIN
                    SELECT CASE WHEN NEW.total_copies <
                        (SELECT COUNT(*) FROM loans WHERE book_id=OLD.id AND return_date IS NULL)
                        THEN RAISE(ABORT,'Počet kusů nelze snížit pod počet aktivních výpůjček.') END;
                    END;""")
                version = 3
            if version < 4:
                self._normalize_asset_paths(con, (("books", "cover_path"), ("authors", "photo_path")))
                version = 4
            if version < 5:
                cols = {row[1] for row in con.execute("PRAGMA table_info(books)")}
                if "real_photo_path" not in cols:
                    con.execute("ALTER TABLE books ADD COLUMN real_photo_path TEXT")
                self._normalize_asset_paths(con, (("books", "real_photo_path"),))
                version = 5
            if version < 6:
                cols = {row[1] for row in con.execute("PRAGMA table_info(books)")}
                if "binding" not in cols:
                    con.execute("ALTER TABLE books ADD COLUMN binding TEXT")
                version = 6
            con.execute(f"PRAGMA user_version={version}")

    @staticmethod
    def _normalize_asset_paths(con, targets: tuple[tuple[str, str], ...]) -> None:
        for table, column in targets:
            for row in con.execute(f"SELECT id,{column} path FROM {table} WHERE {column} IS NOT NULL"):
                path = Path(row["path"])
                try:
                    relative = path.resolve().relative_to(ROOT)
                except (OSError, ValueError):
                    continue
                con.execute(f"UPDATE {table} SET {column}=? WHERE id=?", (str(relative), row["id"]))

    def _audit(self, con, entity_type: str, entity_id: int | None, action: str, details: str = "") -> None:
        con.execute("INSERT INTO audit_log(entity_type,entity_id,action,details) VALUES(?,?,?,?)",
                    (entity_type, entity_id, action, details[:1000]))

    def _author_id(self, con, name: str | None, photo_path: str | None = None,
                   key: str | None = None) -> int:
        name = (name or "Neznámý autor").strip()
        if not name:
            name = "Neznámý autor"
        con.execute("INSERT OR IGNORE INTO authors(name,photo_path,openlibrary_key) VALUES(?,?,?)",
                    (name, photo_path or None, key or None))
        row = con.execute("SELECT id FROM authors WHERE name=?", (name,)).fetchone()
        if photo_path or key:
            con.execute("UPDATE authors SET photo_path=COALESCE(?,photo_path), openlibrary_key=COALESCE(?,openlibrary_key) WHERE id=?",
                        (photo_path or None, key or None, row["id"]))
        return row["id"]

    @staticmethod
    def _book_values(data: dict[str, Any]) -> tuple:
        title = str(data.get("title", "")).strip()
        if not title:
            raise ValueError("Název knihy nesmí být prázdný.")
        if len(title) > 500:
            raise ValueError("Název knihy je příliš dlouhý (max. 500 znaků).")
        copies = int(data.get("total_copies", 1))
        if not 0 <= copies <= 10000:
            raise ValueError("Počet kusů musí být v rozsahu 0 až 10 000.")
        isbn = str(data.get("isbn") or "").strip() or None
        year = str(data.get("year") or "").strip()
        if year and (not year.isdigit() or len(year) > 4):
            raise ValueError("Rok vydání zadej jako číselný rok.")
        description = str(data.get("description") or "").strip()
        if len(description) > 20000:
            raise ValueError("Popis knihy je příliš dlouhý (max. 20 000 znaků).")
        genre = str(data.get("genre") or "").strip()
        if len(genre) > 100:
            raise ValueError("Žánr je příliš dlouhý (max. 100 znaků).")
        binding = str(data.get("binding") or "").strip()
        if len(binding) > 120:
            raise ValueError("Vazba knihy je příliš dlouhá (max. 120 znaků).")
        return (title, genre or None, isbn, year, binding or None, description, copies)

    def add_book(self, data: dict[str, Any]) -> int:
        values = self._book_values(data)
        with self.connect() as con:
            author_id = self._author_id(con, data.get("author_name"), data.get("author_photo_path"), data.get("author_key"))
            cur = con.execute("""INSERT INTO books(title,author_id,genre,isbn,year,binding,description,cover_path,real_photo_path,total_copies)
                VALUES(?,?,?,?,?,?,?,?,?,?)""", (values[0], author_id, *values[1:6], data.get("cover_path") or None, data.get("real_photo_path") or None, values[6]))
            book_id = cur.lastrowid
            self._audit(con, "book", book_id, "created", values[0])
            return book_id

    def update_book(self, book_id: int, data: dict[str, Any]) -> None:
        values = self._book_values(data)
        with self.connect() as con:
            current = con.execute("SELECT total_copies FROM books WHERE id=?", (book_id,)).fetchone()
            if not current:
                raise ValueError("Kniha už neexistuje.")
            borrowed = con.execute("SELECT COUNT(*) FROM loans WHERE book_id=? AND return_date IS NULL", (book_id,)).fetchone()[0]
            if values[6] < borrowed:
                raise ValueError(f"Počet kusů nelze snížit pod počet právě vypůjčených kusů ({borrowed}).")
            author_id = self._author_id(con, data.get("author_name"), data.get("author_photo_path"), data.get("author_key"))
            con.execute("""UPDATE books SET title=?,author_id=?,genre=?,isbn=?,year=?,binding=?,description=?,cover_path=?,real_photo_path=?,total_copies=?
                WHERE id=?""", (values[0], author_id, *values[1:6], data.get("cover_path") or None, data.get("real_photo_path") or None, values[6], book_id))
            self._audit(con, "book", book_id, "updated", values[0])

    def delete_book(self, book_id: int) -> None:
        with self.connect() as con:
            if con.execute("SELECT 1 FROM loans WHERE book_id=?", (book_id,)).fetchone():
                raise ValueError("Kniha má historii výpůjček a nelze ji bezpečně smazat.")
            con.execute("DELETE FROM books WHERE id=?", (book_id,))
            self._audit(con, "book", book_id, "deleted")

    def list_books(self, query: str = "", genre: str | None = None, order: str = "title") -> list[dict]:
        q = f"%{query.strip()}%"
        order_sql = {"title": "b.title COLLATE NOCASE", "author": "a.name COLLATE NOCASE",
                     "year": "b.year", "popular": "loan_count DESC, b.title COLLATE NOCASE"}.get(order, "b.title COLLATE NOCASE")
        sql = """SELECT b.*,a.name author_name,a.photo_path author_photo_path,
            (SELECT COUNT(*) FROM loans l WHERE l.book_id=b.id AND l.return_date IS NULL) borrowed_copies,
            b.total_copies-(SELECT COUNT(*) FROM loans l WHERE l.book_id=b.id AND l.return_date IS NULL) available_copies,
            (SELECT COUNT(*) FROM loans l WHERE l.book_id=b.id) loan_count
            FROM books b JOIN authors a ON a.id=b.author_id
            WHERE (b.title LIKE ? OR a.name LIKE ? OR COALESCE(b.genre,'') LIKE ? OR COALESCE(b.isbn,'') LIKE ?)"""
        params: list[Any] = [q, q, q, q]
        if genre:
            sql += " AND b.genre=?"; params.append(genre)
        sql += f" ORDER BY {order_sql}"
        with self.connect() as con:
            return [dict(row) for row in con.execute(sql, params)]

    def available_books(self) -> list[dict]:
        return [book for book in self.list_books() if book["available_copies"] > 0]

    def add_reader(self, name: str, email: str = "", phone: str = "") -> int:
        name = name.strip()
        if len(name) < 2:
            raise ValueError("Zadej jméno čtenáře (alespoň 2 znaky).")
        if len(name) > 200:
            raise ValueError("Jméno čtenáře je příliš dlouhé.")
        email = email.strip()
        if len(email) > 254 or email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            raise ValueError("E-mail nemá platný formát.")
        phone = (phone or "").strip()
        if len(phone) > 40:
            raise ValueError("Telefonní číslo je příliš dlouhé.")
        with self.connect() as con:
            cur = con.execute("INSERT INTO readers(name,email,phone) VALUES(?,?,?)", (name, email or None, phone or None))
            reader_id = cur.lastrowid
            code = f"SL-{reader_id:06d}"
            con.execute("UPDATE readers SET reader_code=? WHERE id=?", (code, reader_id))
            self._audit(con, "reader", reader_id, "created", code)
            return reader_id

    def update_reader(self, reader_id: int, name: str, email: str = "", phone: str = "") -> None:
        name = name.strip(); email = email.strip()
        if len(name) < 2:
            raise ValueError("Zadej jméno čtenáře (alespoň 2 znaky).")
        if len(name) > 200:
            raise ValueError("Jméno čtenáře je příliš dlouhé.")
        if len(email) > 254 or email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            raise ValueError("E-mail nemá platný formát.")
        phone = (phone or "").strip()
        if len(phone) > 40:
            raise ValueError("Telefonní číslo je příliš dlouhé.")
        with self.connect() as con:
            cur = con.execute("UPDATE readers SET name=?,email=?,phone=? WHERE id=?", (name, email or None, phone or None, reader_id))
            if not cur.rowcount:
                raise ValueError("Čtenář už neexistuje.")
            self._audit(con, "reader", reader_id, "updated", name)

    def list_readers(self, query: str = "") -> list[dict]:
        q = f"%{query.strip()}%"
        with self.connect() as con:
            return [dict(row) for row in con.execute("""SELECT r.*,
                (SELECT COUNT(*) FROM loans l WHERE l.reader_id=r.id AND l.return_date IS NULL) active_loans
                FROM readers r WHERE r.name LIKE ? OR COALESCE(r.email,'') LIKE ? OR r.reader_code LIKE ? ORDER BY r.name COLLATE NOCASE""", (q,q,q))]

    def reader_history(self, reader_id: int) -> list[dict]:
        with self.connect() as con:
            return [dict(row) for row in con.execute("""SELECT l.*,b.title book_title,a.name author_name
                FROM loans l JOIN books b ON b.id=l.book_id JOIN authors a ON a.id=b.author_id
                WHERE l.reader_id=? ORDER BY l.loan_date DESC,l.id DESC""", (reader_id,))]

    def create_loan(self, book_id: int, reader_id: int, due_date: str) -> int:
        try:
            due = date.fromisoformat(due_date)
        except (ValueError, TypeError):
            raise ValueError("Termín vrácení musí být platné datum.") from None
        today = date.today()
        if due < today:
            raise ValueError("Termín vrácení nesmí být v minulosti.")
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("""SELECT b.title,b.total_copies-(SELECT COUNT(*) FROM loans l
                WHERE l.book_id=b.id AND l.return_date IS NULL) available FROM books b WHERE b.id=?""", (book_id,)).fetchone()
            if not row or row["available"] <= 0:
                raise ValueError("Kniha není dostupná.")
            if not con.execute("SELECT 1 FROM readers WHERE id=?", (reader_id,)).fetchone():
                raise ValueError("Čtenář neexistuje.")
            cur = con.execute("INSERT INTO loans(book_id,reader_id,loan_date,due_date) VALUES(?,?,?,?)",
                              (book_id, reader_id, today.isoformat(), due.isoformat()))
            self._audit(con, "loan", cur.lastrowid, "created", row["title"])
            return cur.lastrowid

    def return_loan(self, loan_id: int) -> None:
        with self.connect() as con:
            cur = con.execute("UPDATE loans SET return_date=? WHERE id=? AND return_date IS NULL", (date.today().isoformat(), loan_id))
            if cur.rowcount == 0:
                raise ValueError("Tato výpůjčka už byla vrácena nebo neexistuje.")
            self._audit(con, "loan", loan_id, "returned")

    def list_loans(self, active_only: bool = False, reader_id: int | None = None) -> list[dict]:
        sql = """SELECT l.*,b.title book_title,r.name reader_name,r.reader_code FROM loans l
            JOIN books b ON b.id=l.book_id JOIN readers r ON r.id=l.reader_id"""
        clauses = []; params: list[Any] = []
        if active_only: clauses.append("l.return_date IS NULL")
        if reader_id is not None: clauses.append("l.reader_id=?"); params.append(reader_id)
        if clauses: sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY l.loan_date DESC,l.id DESC"
        with self.connect() as con:
            return [dict(row) for row in con.execute(sql, params)]

    def stats(self) -> dict:
        today = date.today().isoformat()
        with self.connect() as con:
            books = con.execute("SELECT COUNT(*) FROM books").fetchone()[0]
            readers = con.execute("SELECT COUNT(*) FROM readers").fetchone()[0]
            total = con.execute("SELECT COALESCE(SUM(total_copies),0) FROM books").fetchone()[0]
            borrowed = con.execute("SELECT COUNT(*) FROM loans WHERE return_date IS NULL").fetchone()[0]
            available = total - borrowed
            overdue = con.execute("SELECT COUNT(*) FROM loans WHERE return_date IS NULL AND due_date<?", (today,)).fetchone()[0]
            due_soon = con.execute("SELECT COUNT(*) FROM loans WHERE return_date IS NULL AND due_date BETWEEN ? AND ?",
                                   (today, date.fromordinal(date.today().toordinal()+7).isoformat())).fetchone()[0]
            return dict(books=books, readers=readers, copies=total, available=available, borrowed=borrowed,
                        loans=borrowed, overdue=overdue, due_soon=due_soon)

    def top_books(self, limit: int = 10) -> list[dict]:
        with self.connect() as con:
            return [dict(row) for row in con.execute("""SELECT b.id,b.title,a.name author_name,COUNT(l.id) loan_count,
                SUM(CASE WHEN l.return_date IS NULL THEN 1 ELSE 0 END) active_count
                FROM books b JOIN authors a ON a.id=b.author_id LEFT JOIN loans l ON l.book_id=b.id
                GROUP BY b.id ORDER BY loan_count DESC,b.title COLLATE NOCASE LIMIT ?""", (limit,))]

    def audit_history(self, limit: int = 200) -> list[dict]:
        with self.connect() as con:
            return [dict(row) for row in con.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))]

    def export_csv(self, folder: str | Path) -> Path:
        folder = Path(folder); folder.mkdir(parents=True, exist_ok=True)
        target = folder / "smart_library_export.csv"
        with self.connect() as con:
            rows = con.execute("""SELECT b.title,a.name author,b.isbn,b.genre,b.year,b.description,
                b.total_copies,(SELECT COUNT(*) FROM loans l WHERE l.book_id=b.id AND l.return_date IS NULL) borrowed,
                b.total_copies-(SELECT COUNT(*) FROM loans l WHERE l.book_id=b.id AND l.return_date IS NULL) available
                FROM books b JOIN authors a ON a.id=b.author_id ORDER BY b.title""").fetchall()
        def safe(value):
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
                return "'" + value
            return value
        with target.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(["Kniha","Autor","ISBN","Žánr","Rok","Popis","Celkem","Vypůjčeno","Dostupné"])
            writer.writerows([[safe(value) for value in tuple(row)] for row in rows])
        return target

    def export_json(self, target: str | Path) -> Path:
        target = Path(target); target.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            data = {table: [dict(row) for row in con.execute(f"SELECT * FROM {table}")]
                    for table in ("authors", "books", "readers", "loans")}
        target.write_text(json.dumps({"format": "smart-library", "version": 1, "data": data}, ensure_ascii=False, indent=2), encoding="utf-8")
        try: target.chmod(0o600)
        except OSError: pass
        return target

    def import_json(self, source: str | Path) -> dict[str, int]:
        payload = json.loads(Path(source).read_text(encoding="utf-8"))
        if payload.get("format") != "smart-library" or payload.get("version") != 1:
            raise ValueError("Soubor není podporovaná záloha SMART LIBRARY.")
        data = payload.get("data", {})
        counts = {}
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            authors = {}
            for item in data.get("authors", []):
                aid = self._author_id(con, item["name"], item.get("photo_path"), item.get("openlibrary_key")); authors[item["id"]] = aid
            books = {}
            for item in data.get("books", []):
                existing = con.execute("SELECT id,total_copies FROM books WHERE isbn=?", (item.get("isbn"),)).fetchone() if item.get("isbn") else None
                if not existing:
                    existing = con.execute("SELECT id,total_copies FROM books WHERE title=? AND author_id=? AND COALESCE(year,'')=COALESCE(?,'')",
                                           (item["title"],authors[item["author_id"]],item.get("year"))).fetchone()
                if existing:
                    books[item["id"]] = existing["id"]
                    con.execute("UPDATE books SET total_copies=MAX(total_copies,?), binding=COALESCE(binding,?), real_photo_path=COALESCE(real_photo_path,?) WHERE id=?",
                                (item["total_copies"], item.get("binding"), item.get("real_photo_path"), existing["id"]))
                    continue
                cur = con.execute("""INSERT INTO books(title,author_id,genre,isbn,year,binding,description,cover_path,real_photo_path,total_copies)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""", (item["title"],authors[item["author_id"]],item.get("genre"),item.get("isbn"),item.get("year"),item.get("binding"),item.get("description"),item.get("cover_path"),item.get("real_photo_path"),item["total_copies"]))
                books[item["id"]] = cur.lastrowid
            readers = {}
            for item in data.get("readers", []):
                existing = con.execute("SELECT id FROM readers WHERE email=?", (item.get("email"),)).fetchone() if item.get("email") else None
                if not existing:
                    existing = con.execute("SELECT id FROM readers WHERE name=? AND COALESCE(phone,'')=COALESCE(?,'')",
                                           (item["name"],item.get("phone"))).fetchone()
                if existing: readers[item["id"]] = existing["id"]; continue
                cur = con.execute("INSERT INTO readers(name,email,phone) VALUES(?,?,?)", (item["name"],item.get("email"),item.get("phone")))
                readers[item["id"]] = cur.lastrowid
                con.execute("UPDATE readers SET reader_code=? WHERE id=?", (f"SL-{cur.lastrowid:06d}",cur.lastrowid))
            added_loans = 0
            for item in data.get("loans", []):
                values = (books[item["book_id"]],readers[item["reader_id"]],item["loan_date"],item["due_date"],item.get("return_date"))
                exists = con.execute("SELECT 1 FROM loans WHERE book_id=? AND reader_id=? AND loan_date=? AND due_date=? AND COALESCE(return_date,'')=COALESCE(?,'')", values).fetchone()
                if not exists:
                    con.execute("INSERT INTO loans(book_id,reader_id,loan_date,due_date,return_date) VALUES(?,?,?,?,?)", values)
                    added_loans += 1
            counts = {"authors":len(authors),"books":len(books),"readers":len(readers),"loans":added_loans}
            self._audit(con, "database", None, "imported", json.dumps(counts))
        return counts

    def backup(self, target: str | Path) -> Path:
        target = Path(target); target.parent.mkdir(parents=True, exist_ok=True)
        if target.resolve() == self.path.resolve():
            raise ValueError("Cílový soubor zálohy musí být jiný než aktivní databáze.")
        with self.connect() as source, sqlite3.connect(target, factory=ManagedConnection) as destination:
            source.backup(destination)
        try: target.chmod(0o600)
        except OSError: pass
        return target

    def backup_bundle(self, target: str | Path) -> Path:
        """Create a portable backup containing the database and locally stored images."""
        target = Path(target); target.parent.mkdir(parents=True, exist_ok=True)
        if target.resolve() == self.path.resolve():
            raise ValueError("Cílový soubor zálohy musí být jiný než aktivní databáze.")
        with tempfile.TemporaryDirectory() as temp:
            database = Path(temp) / "library.sqlite"
            self.backup(database)
            with ZipFile(target, "w", ZIP_DEFLATED) as archive:
                archive.write(database, "library.sqlite")
                assets = ROOT / "assets"
                if assets.exists():
                    for path in assets.rglob("*"):
                        if path.is_file(): archive.write(path, str(Path("assets") / path.relative_to(assets)))
        try: target.chmod(0o600)
        except OSError: pass
        return target

    def restore_bundle(self, source_path: str | Path) -> None:
        source_path = Path(source_path)
        with tempfile.TemporaryDirectory() as temp:
            temp_root = Path(temp)
            with ZipFile(source_path) as archive:
                total = 0
                for info in archive.infolist():
                    member = Path(info.filename)
                    if member.is_absolute() or ".." in member.parts:
                        raise ValueError("Záloha obsahuje neplatnou cestu k souboru.")
                    total += info.file_size
                    if total > 1_000_000_000:
                        raise ValueError("Záloha překračuje maximální velikost 1 GB.")
                    target = temp_root / member
                    if info.is_dir(): target.mkdir(parents=True, exist_ok=True); continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info) as inp, target.open("wb") as out: shutil.copyfileobj(inp, out)
            database = temp_root / "library.sqlite"
            if not database.is_file(): raise ValueError("Záloha neobsahuje databázi knihovny.")
            self.restore(database)
            assets = temp_root / "assets"
            if assets.exists():
                destination = ROOT / "assets"; destination.mkdir(parents=True, exist_ok=True)
                for path in assets.rglob("*"):
                    if path.is_file():
                        target = destination / path.relative_to(assets)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(path, target)

    def restore(self, source_path: str | Path) -> None:
        source_path = Path(source_path)
        if source_path.resolve() == self.path.resolve():
            raise ValueError("Pro obnovu vyberte jiný soubor než aktivní databázi.")
        with tempfile.TemporaryDirectory() as temp:
            staged = Path(temp) / "validated.sqlite"
            with sqlite3.connect(source_path, factory=ManagedConnection) as source:
                check = source.execute("PRAGMA integrity_check").fetchone()[0]
                tables = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if check != "ok" or not {"authors","books","readers","loans"}.issubset(tables):
                    raise ValueError("Záložní databáze je poškozená nebo není databází SMART LIBRARY.")
                if source.execute("PRAGMA user_version").fetchone()[0] > SCHEMA_VERSION:
                    raise ValueError("Záloha pochází z novější verze aplikace a nelze ji bezpečně obnovit.")
                with sqlite3.connect(staged, factory=ManagedConnection) as candidate:
                    source.backup(candidate)
            validated = LibraryDB(staged)
            with validated.connect() as source, self.connect() as destination:
                source.backup(destination)
        try: self.path.chmod(0o600)
        except OSError: pass
