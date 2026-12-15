-- Volitelná demonstrační data pro školní prezentaci.
-- Nespouští se automaticky, aby se při každém startu neduplikovala.
INSERT OR IGNORE INTO authors(id, name) VALUES
(1, 'Jane Austen'),
(2, 'George Orwell'),
(3, 'F. Scott Fitzgerald');
INSERT OR IGNORE INTO books(id, title, author_id, genre, isbn, year, description, total_copies) VALUES
(1, 'Pýcha a předsudek', 1, 'Klasika', '9780141439518', '1813', 'Román Jane Austenové.', 2),
(2, '1984', 2, 'Sci-fi', '9780451524935', '1949', 'Román o společnosti a svobodě.', 3),
(3, 'Velký Gatsby', 3, 'Klasika', '9780743273565', '1925', 'Příběh jazzového věku.', 1);
