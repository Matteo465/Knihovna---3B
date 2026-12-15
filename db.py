"""SQLite vrstva SMART LIBRARY."""
import csv, sqlite3
from pathlib import Path
from datetime import date

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS authors(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, photo_path TEXT, openlibrary_key TEXT
);
CREATE TABLE IF NOT EXISTS books(
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, author_id INTEGER REFERENCES authors(id),
 genre TEXT, isbn TEXT UNIQUE, year TEXT, description TEXT, cover_path TEXT,
 total_copies INTEGER NOT NULL DEFAULT 1 CHECK(total_copies>=0),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS readers(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE, phone TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS loans(
 id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books(id),
 reader_id INTEGER NOT NULL REFERENCES readers(id),
 loan_date TEXT NOT NULL, due_date TEXT NOT NULL, return_date TEXT,
 CHECK(due_date>=loan_date)
);
CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
CREATE INDEX IF NOT EXISTS idx_loans_active ON loans(return_date);
"""

class LibraryDB:
    def __init__(self, path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as con: con.executescript(SCHEMA)

    def connect(self):
        con=sqlite3.connect(self.path); con.row_factory=sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _author_id(self, con, name, photo_path=None, key=None):
        name=(name or "Neznámý autor").strip()
        con.execute("INSERT OR IGNORE INTO authors(name,photo_path,openlibrary_key) VALUES(?,?,?)",(name,photo_path,key))
        row=con.execute("SELECT id FROM authors WHERE name=?",(name,)).fetchone()
        return row["id"]

    def add_book(self, data):
        with self.connect() as con:
            aid=self._author_id(con,data.get("author_name"),data.get("author_photo_path"),data.get("author_key"))
            con.execute("""INSERT INTO books(title,author_id,genre,isbn,year,description,cover_path,total_copies)
                VALUES(?,?,?,?,?,?,?,?)""",(data["title"].strip(),aid,data.get("genre"),data.get("isbn") or None,
                str(data.get("year") or ""),data.get("description"),data.get("cover_path"),int(data.get("total_copies",1))))

    def update_book(self, book_id, data):
        with self.connect() as con:
            aid=self._author_id(con,data.get("author_name"))
            con.execute("""UPDATE books SET title=?,author_id=?,genre=?,isbn=?,year=?,description=?,total_copies=?
                WHERE id=?""",(data["title"].strip(),aid,data.get("genre"),data.get("isbn") or None,
                str(data.get("year") or ""),data.get("description"),int(data.get("total_copies",1)),book_id))

    def delete_book(self, book_id):
        with self.connect() as con:
            if con.execute("SELECT 1 FROM loans WHERE book_id=?",(book_id,)).fetchone():
                raise ValueError("Kniha má historii výpůjček a nelze ji bezpečně smazat.")
            con.execute("DELETE FROM books WHERE id=?",(book_id,))

    def list_books(self, query=""):
        q=f"%{query.strip()}%"
        with self.connect() as con:
            rows=con.execute("""SELECT b.*,a.name author_name,a.photo_path author_photo_path,
                b.total_copies-(SELECT COUNT(*) FROM loans l WHERE l.book_id=b.id AND l.return_date IS NULL) available_copies
                FROM books b JOIN authors a ON a.id=b.author_id
                WHERE b.title LIKE ? OR a.name LIKE ? OR COALESCE(b.isbn,'') LIKE ? ORDER BY b.title""",(q,q,q)).fetchall()
            return [dict(x) for x in rows]

    def available_books(self):
        return [b for b in self.list_books() if b["available_copies"]>0]

    def add_reader(self,name,email="",phone=""):
        with self.connect() as con:
            con.execute("INSERT INTO readers(name,email,phone) VALUES(?,?,?)",(name.strip(),email.strip() or None,phone.strip()))

    def list_readers(self):
        with self.connect() as con:
            return [dict(x) for x in con.execute("""SELECT r.*,
                (SELECT COUNT(*) FROM loans l WHERE l.reader_id=r.id AND l.return_date IS NULL) active_loans
                FROM readers r ORDER BY r.name""")]

    def create_loan(self,book_id,reader_id,due_date):
        today=date.today().isoformat()
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row=con.execute("""SELECT b.total_copies-(SELECT COUNT(*) FROM loans l WHERE l.book_id=b.id AND l.return_date IS NULL) available
                FROM books b WHERE b.id=?""",(book_id,)).fetchone()
            if not row or row["available"]<=0: raise ValueError("Kniha není dostupná.")
            con.execute("INSERT INTO loans(book_id,reader_id,loan_date,due_date) VALUES(?,?,?,?)",(book_id,reader_id,today,due_date))

    def return_loan(self,loan_id):
        with self.connect() as con:
            cur=con.execute("UPDATE loans SET return_date=? WHERE id=? AND return_date IS NULL",(date.today().isoformat(),loan_id))
            if cur.rowcount==0: raise ValueError("Tato výpůjčka už byla vrácena nebo neexistuje.")

    def list_loans(self,active_only=False):
        sql="""SELECT l.*,b.title book_title,r.name reader_name FROM loans l
            JOIN books b ON b.id=l.book_id JOIN readers r ON r.id=l.reader_id"""
        if active_only: sql+=" WHERE l.return_date IS NULL"
        sql+=" ORDER BY l.loan_date DESC,l.id DESC"
        with self.connect() as con: return [dict(x) for x in con.execute(sql)]

    def stats(self):
        with self.connect() as con:
            books=con.execute("SELECT COUNT(*) n FROM books").fetchone()["n"]
            readers=con.execute("SELECT COUNT(*) n FROM readers").fetchone()["n"]
            loans=con.execute("SELECT COUNT(*) n FROM loans WHERE return_date IS NULL").fetchone()["n"]
            overdue=con.execute("SELECT COUNT(*) n FROM loans WHERE return_date IS NULL AND due_date<?",(date.today().isoformat(),)).fetchone()["n"]
            return dict(books=books,readers=readers,loans=loans,overdue=overdue)

    def top_books(self):
        with self.connect() as con:
            return [dict(x) for x in con.execute("""SELECT b.title,COUNT(l.id) count FROM books b
                LEFT JOIN loans l ON l.book_id=b.id GROUP BY b.id ORDER BY count DESC,b.title LIMIT 10""")]

    def export_csv(self, folder):
        folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
        target=folder/"smart_library_export.csv"
        with self.connect() as con:
            rows=con.execute("""SELECT b.title,a.name author,b.isbn,b.genre,b.total_copies,
                (b.total_copies-(SELECT COUNT(*) FROM loans l WHERE l.book_id=b.id AND l.return_date IS NULL)) available
                FROM books b JOIN authors a ON a.id=b.author_id ORDER BY b.title""").fetchall()
        with target.open("w",newline="",encoding="utf-8-sig") as f:
            writer=csv.writer(f,delimiter=";"); writer.writerow(["Kniha","Autor","ISBN","Žánr","Celkem kusů","Dostupné kusy"])
            writer.writerows([tuple(x) for x in rows])
        return target
