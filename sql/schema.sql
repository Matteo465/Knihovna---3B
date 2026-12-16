PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS authors (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    photo_path TEXT,
    openlibrary_key TEXT
);

CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    author_id INTEGER NOT NULL REFERENCES authors(id),
    genre TEXT,
    isbn TEXT UNIQUE,
    year TEXT,
    binding TEXT,
    description TEXT,
    cover_path TEXT,
    real_photo_path TEXT,
    total_copies INTEGER NOT NULL DEFAULT 1 CHECK(total_copies BETWEEN 0 AND 10000),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS readers (
    id INTEGER PRIMARY KEY,
    reader_code TEXT UNIQUE,
    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    email TEXT UNIQUE,
    phone TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY,
    book_id INTEGER NOT NULL REFERENCES books(id),
    reader_id INTEGER NOT NULL REFERENCES readers(id),
    loan_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    return_date TEXT,
    CHECK(due_date >= loan_date)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    action TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
CREATE INDEX IF NOT EXISTS idx_books_author ON books(author_id);
CREATE INDEX IF NOT EXISTS idx_loans_active ON loans(return_date);
CREATE INDEX IF NOT EXISTS idx_loans_reader ON loans(reader_id, loan_date);

CREATE TRIGGER IF NOT EXISTS prevent_overloaned_inventory
BEFORE INSERT ON loans WHEN NEW.return_date IS NULL BEGIN
    SELECT CASE WHEN (SELECT total_copies FROM books WHERE id=NEW.book_id) <=
        (SELECT COUNT(*) FROM loans WHERE book_id=NEW.book_id AND return_date IS NULL)
        THEN RAISE(ABORT, 'Kniha není dostupná.') END;
END;

CREATE TRIGGER IF NOT EXISTS prevent_inventory_below_loans
BEFORE UPDATE OF total_copies ON books BEGIN
    SELECT CASE WHEN NEW.total_copies <
        (SELECT COUNT(*) FROM loans WHERE book_id=OLD.id AND return_date IS NULL)
        THEN RAISE(ABORT, 'Počet kusů nelze snížit pod počet aktivních výpůjček.') END;
END;
