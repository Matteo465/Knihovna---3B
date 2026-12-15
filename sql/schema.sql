PRAGMA foreign_keys = ON;
CREATE TABLE authors (
 id INTEGER PRIMARY KEY,
 name TEXT NOT NULL UNIQUE,
 photo_path TEXT,
 openlibrary_key TEXT
);
CREATE TABLE books (
 id INTEGER PRIMARY KEY,
 title TEXT NOT NULL,
 author_id INTEGER NOT NULL REFERENCES authors(id),
 genre TEXT,
 isbn TEXT UNIQUE,
 year TEXT,
 description TEXT,
 cover_path TEXT,
 total_copies INTEGER NOT NULL DEFAULT 1 CHECK(total_copies >= 0),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE readers (
 id INTEGER PRIMARY KEY,
 name TEXT NOT NULL,
 email TEXT UNIQUE,
 phone TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE loans (
 id INTEGER PRIMARY KEY,
 book_id INTEGER NOT NULL REFERENCES books(id),
 reader_id INTEGER NOT NULL REFERENCES readers(id),
 loan_date TEXT NOT NULL,
 due_date TEXT NOT NULL,
 return_date TEXT,
 CHECK(due_date >= loan_date)
);
