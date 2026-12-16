-- Volitelná demonstrační data pro školní prezentaci.
-- Nespouští se automaticky, aby se při každém startu neduplikovala.
INSERT OR IGNORE INTO authors(id, name) VALUES
(1, 'Jane Austen'),
(2, 'George Orwell'),
(3, 'F. Scott Fitzgerald');
INSERT OR IGNORE INTO books(id, title, author_id, genre, isbn, year, binding, description, cover_path, real_photo_path, total_copies) VALUES
(1, 'Pýcha a předsudek', 1, 'Klasika', '9780141439518', '1813', 'Brožovaná vazba (Paperback) — Penguin Classics', 'Román Jane Austenové.', 'assets/covers/12645114.jpg', 'assets/real/pycha_a_predsudek.jpg', 2),
(2, '1984', 2, 'Sci-fi', '9780451524935', '1949', 'Brožovaná vazba (Paperback) — Signet Classics', 'Román o společnosti a svobodě.', 'assets/covers/15286255.jpg', 'assets/real/1984.jpg', 3),
(3, 'Velký Gatsby', 3, 'Klasika', '9780743273565', '1925', 'Brožovaná vazba (Paperback) — Scribner', 'Příběh jazzového věku.', 'assets/covers/14314120.jpg', 'assets/real/velky_gatsby.jpg', 1);
