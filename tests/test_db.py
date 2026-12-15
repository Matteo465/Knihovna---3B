import tempfile, unittest
from pathlib import Path
from db import LibraryDB

class LibraryDBTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=LibraryDB(Path(self.tmp.name)/"test.db")
        self.db.add_book({"title":"Testovací kniha","author_name":"Autor","total_copies":1})
        self.db.add_reader("Čtenář","reader@example.test","")
    def tearDown(self): self.tmp.cleanup()
    def test_create_and_return_loan(self):
        book=self.db.available_books()[0]; reader=self.db.list_readers()[0]
        self.db.create_loan(book["id"],reader["id"],"2099-12-31")
        self.assertEqual(self.db.stats()["loans"],1)
        loan=self.db.list_loans()[0]; self.db.return_loan(loan["id"])
        self.assertEqual(self.db.stats()["loans"],0)
    def test_cannot_loan_unavailable_book(self):
        book=self.db.available_books()[0]; reader=self.db.list_readers()[0]
        self.db.create_loan(book["id"],reader["id"],"2099-12-31")
        with self.assertRaises(ValueError):
            self.db.create_loan(book["id"],reader["id"],"2099-12-31")
    def test_book_search(self):
        self.assertEqual(len(self.db.list_books("Testovací")),1)
        self.assertEqual(len(self.db.list_books("neexistuje")),0)

if __name__=="__main__": unittest.main()
