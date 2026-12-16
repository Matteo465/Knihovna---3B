"""
SMART LIBRARY — desktopová knihovní aplikace
Spuštění: python main.py
Testy:    python -m unittest discover -s tests -v

Databáze SQLite se vytvoří automaticky při prvním spuštění.
Online vyhledávání a obrázky používají veřejné API Open Library.
"""
import sys
import shutil
import uuid
from pathlib import Path
from PySide6.QtCore import Qt, QUrl, QDate, QDateTime, QObject, Signal, Slot, QRunnable, QThreadPool
from PySide6.QtGui import QPixmap, QDesktopServices, QFont, QImage
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QPushButton, QVBoxLayout,
    QHBoxLayout, QGridLayout, QFrame, QLineEdit, QComboBox, QScrollArea,
    QStackedWidget, QMessageBox, QDialog, QFormLayout, QSpinBox, QTextEdit,
    QDateEdit, QTableWidget, QTableWidgetItem, QHeaderView, QFileDialog,
    QProgressDialog, QSizePolicy
)
from db import LibraryDB
from catalog_api import search_open_library, download_image

BASE = Path(__file__).resolve().parent
BG, PANEL, PANEL2 = "#F5EBDD", "#073526", "#124633"
CARD, TEXT, MUTED = "#FFF9F0", "#17382B", "#806F5D"
SAGE, GOLD, LINE, WHITE = "#B8CC91", "#D9A83F", "#E8D9C5", "#FFFDF8"


class WorkerSignals(QObject):
    finished = Signal(object)
    error = Signal(str)


class Worker(QRunnable):
    def __init__(self, function, *args):
        super().__init__(); self.function=function; self.args=args; self.signals=WorkerSignals()
    def run(self):
        try: self.signals.finished.emit(self.function(*self.args))
        except Exception as exc: self.signals.error.emit(str(exc))


def store_image(source):
    if not source: return ""
    image = QImage(source)
    if image.isNull(): raise ValueError("Vybraný soubor není podporovaný obrázek.")
    if Path(source).stat().st_size > 8_000_000: raise ValueError("Obrázek smí mít nejvýše 8 MB.")
    folder = BASE / "assets" / "manual"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{uuid.uuid4().hex}{Path(source).suffix.lower()}"
    shutil.copy2(source, target)
    return str(target.relative_to(BASE))


def asset_file(path):
    if not path: return Path()
    candidate=Path(path)
    return candidate if candidate.is_absolute() else BASE/candidate

def make_label(text, size=11, color=TEXT, bold=False):
    w = QLabel(str(text))
    w.setWordWrap(True)
    w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    w.setStyleSheet(
        f"background:transparent;border:0;padding:0;color:{color};"
        f"font-size:{size}px;font-weight:{'700' if bold else '400'};"
    )
    return w

def styled_button(text, primary=False):
    b = QPushButton(text)
    if primary:
        b.setStyleSheet(f"QPushButton{{background:{SAGE};color:{PANEL};border:0;border-radius:10px;padding:10px 15px;font-weight:700}} QPushButton:hover{{background:#C9DCA5}}")
    else:
        b.setStyleSheet(f"QPushButton{{background:{PANEL};color:{WHITE};border:0;border-radius:10px;padding:10px 15px}} QPushButton:hover{{background:{PANEL2}}}")
    return b

def panel():
    f = QFrame()
    f.setObjectName("CardPanel")
    f.setStyleSheet(f"QFrame#CardPanel{{background:{CARD};border:1px solid {LINE};border-radius:16px}}")
    return f

def apply_image_preview(label, path, aspect_mode=Qt.KeepAspectRatioByExpanding):
    file_path = asset_file(path)
    if path and file_path.exists():
        pix = QPixmap(str(file_path))
        if not pix.isNull():
            label.setPixmap(pix.scaled(label.size(), aspect_mode, Qt.SmoothTransformation))
            label.setStyleSheet(f"border-radius:8px;border:1px solid {LINE}")
            return True
    return False


def show_image_preview(parent, title, path):
    file_path = asset_file(path)
    if not path or not file_path.exists():
        return
    pix = QPixmap(str(file_path))
    if pix.isNull():
        return
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"{title} — fotka skutečné knihy")
    dialog.resize(740, 560)
    layout = QVBoxLayout(dialog)
    preview = QLabel()
    preview.setAlignment(Qt.AlignCenter)
    preview.setPixmap(pix.scaled(700, 480, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    layout.addWidget(preview, 1)
    close_btn = styled_button("Zavřít", True)
    close_btn.clicked.connect(dialog.accept)
    layout.addWidget(close_btn, 0, Qt.AlignRight)
    dialog.exec()


class BookCover(QLabel):
    def __init__(self, path="", title="SL"):
        super().__init__()
        self.setFixedSize(94, 132)
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setStyleSheet(
            f"background:{PANEL};color:{GOLD};border:0;border-radius:8px;"
            "padding:8px;font-family:Georgia;font-size:12px;font-weight:700"
        )
        if apply_image_preview(self, path):
            self.setStyleSheet("border:0;border-radius:8px")
            return
        short_title = (title or "KNIHA").strip()[:24]
        self.setText(f"SL\n\n{short_title}\n\nObálka\nnení dostupná")


class RealBookPhoto(QLabel):
    def __init__(self, path="", title="Kniha", size=(220, 160), parent=None):
        super().__init__(parent)
        self.photo_path = path or ""
        self.book_title = title or "Kniha"
        self.setFixedSize(*size)
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setStyleSheet(
            f"background:{BG};color:{MUTED};border:1px dashed {LINE};"
            "border-radius:8px;font-size:10px;padding:6px"
        )
        if apply_image_preview(self, self.photo_path):
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip("Kliknutím zobrazíš fotku skutečné knihy ve větším detailu")
            return
        self.setText("Bez reálné fotky")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.photo_path and asset_file(self.photo_path).exists():
            show_image_preview(self.window(), self.book_title, self.photo_path)
            return
        super().mousePressEvent(event)


class AuthorPortrait(QLabel):
    def __init__(self, path="", author_name="Autor", size=42):
        super().__init__()
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet(
            f"background:{PANEL2};color:{GOLD};border:1px solid {LINE};"
            "border-radius:8px;font-family:Georgia;font-size:15px;font-weight:700"
        )
        if apply_image_preview(self, path):
            self.setStyleSheet("border-radius:8px")
            return
        initials = "".join(part[0] for part in (author_name or "A").split()[:2]).upper()
        self.setText(initials or "A")


class BookCard(QFrame):
    def __init__(self, book, open_detail):
        super().__init__()
        self.setObjectName("BookCard")
        self.setStyleSheet(f"QFrame#BookCard{{background:{CARD};border:1px solid {LINE};border-radius:16px}}")
        row = QHBoxLayout(self); row.setContentsMargins(14,14,14,14); row.setSpacing(14)
        media = QVBoxLayout(); media.setSpacing(6)
        media.addWidget(BookCover(book.get("cover_path", ""), book["title"]))
        real_path = book.get("real_photo_path") or ""
        if real_path and asset_file(real_path).exists():
            media.addWidget(make_label("V reálném životě", 8, MUTED, True))
            media.addWidget(RealBookPhoto(real_path, book["title"], size=(94, 68), parent=self))
        media.addStretch()
        row.addLayout(media)
        col = QVBoxLayout()
        col.addWidget(make_label(book.get("genre") or "KNIHA", 9, "#91A96C", True))
        col.addWidget(make_label(book["title"], 16, TEXT, True))
        author_row = QHBoxLayout()
        author_row.addWidget(AuthorPortrait(book.get("author_photo_path", ""), book.get("author_name", "Autor"), 36))
        author_row.addWidget(make_label(book.get("author_name") or "Neznámý autor", 10, MUTED), 1)
        col.addLayout(author_row)
        col.addWidget(make_label(book.get("description") or "Bez popisu.", 10, MUTED))
        col.addStretch()
        available = int(book.get("available_copies", 0))
        borrowed = int(book.get("borrowed_copies", 0)); total = int(book.get("total_copies", 0))
        status = "Dostupná" if available else ("Vypůjčená" if borrowed else "Nedostupná")
        col.addWidget(make_label(f"Celkem {total}  •  Vypůjčeno {borrowed}  •  Dostupné {available}", 10, TEXT, True))
        col.addWidget(make_label(f"Stav: {status}", 9, MUTED))
        b = styled_button("Detail knihy →", True)
        b.clicked.connect(lambda: open_detail(book))
        col.addWidget(b, 0, Qt.AlignLeft)
        row.addLayout(col, 1)

class BookDialog(QDialog):
    def __init__(self, parent=None, book=None):
        super().__init__(parent); self.setWindowTitle("Kniha"); self.setMinimumWidth(420)
        self.book = book or {}
        form = QFormLayout(self)
        self.title = QLineEdit(self.book.get("title", ""))
        self.author = QLineEdit(self.book.get("author_name", ""))
        self.genre = QLineEdit(self.book.get("genre", ""))
        self.isbn = QLineEdit(self.book.get("isbn") or "")
        self.year = QLineEdit(str(self.book.get("year") or ""))
        self.binding = QLineEdit(self.book.get("binding") or "")
        self.binding.setPlaceholderText("např. Pevná vazba / Brožovaná (Paperback)")
        self.total = QSpinBox(); self.total.setRange(0, 10000); self.total.setValue(int(self.book.get("total_copies", 1)))
        self.desc = QTextEdit(); self.desc.setMaximumHeight(80); self.desc.setPlainText(self.book.get("description") or "")
        for name, widget in [("Název",self.title),("Autor",self.author),("Žánr",self.genre),("ISBN",self.isbn),("Rok",self.year),("Vazba",self.binding),("Počet kusů",self.total),("Popis",self.desc)]:
            form.addRow(name, widget)
        self.cover_path = self.book.get("cover_path", "")
        self.real_photo_path = self.book.get("real_photo_path", "")
        self.author_photo_path = self.book.get("author_photo_path", "")
        self.cover_button = styled_button("Obálka vybrána ✓" if self.cover_path else "Vybrat obálku…")
        self.real_photo_button = styled_button("Fotka knihy vybrána ✓" if self.real_photo_path else "Vybrat fotku skutečné knihy…")
        self.author_photo_button = styled_button("Fotografie vybrána ✓" if self.author_photo_path else "Vybrat fotografii autora…")
        self.cover_button.clicked.connect(lambda: self.pick_image("cover"))
        self.real_photo_button.clicked.connect(lambda: self.pick_image("real"))
        self.author_photo_button.clicked.connect(lambda: self.pick_image("author"))
        form.addRow("Obálka", self.cover_button)
        form.addRow("Fotka skutečné knihy", self.real_photo_button)
        form.addRow("Fotografie autora", self.author_photo_button)
        save = styled_button("Uložit", True); save.clicked.connect(self.accept); form.addRow(save)

    def pick_image(self, kind):
        source, _ = QFileDialog.getOpenFileName(self, "Vybrat obrázek", "", "Obrázky (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not source: return
        try:
            path = store_image(source)
            targets = {
                "cover": ("cover_path", self.cover_button, "Obálka vybrána ✓"),
                "real": ("real_photo_path", self.real_photo_button, "Fotka knihy vybrána ✓"),
                "author": ("author_photo_path", self.author_photo_button, "Fotografie vybrána ✓"),
            }
            attr, button, label = targets[kind]
            setattr(self, attr, path)
            button.setText(label)
        except Exception as exc: QMessageBox.warning(self, "Obrázek nelze použít", str(exc))

    def values(self):
        return dict(title=self.title.text().strip(), author_name=self.author.text().strip(),
                    genre=self.genre.text().strip(), isbn=self.isbn.text().strip(),
                    year=self.year.text().strip(), binding=self.binding.text().strip(),
                    total_copies=self.total.value(), description=self.desc.toPlainText().strip(),
                    cover_path=self.cover_path, real_photo_path=self.real_photo_path,
                    author_photo_path=self.author_photo_path)

class ReaderDialog(QDialog):
    def __init__(self, parent=None, reader=None):
        super().__init__(parent); self.setWindowTitle("Upravit čtenáře" if reader else "Nový čtenář")
        reader=reader or {}; form=QFormLayout(self); self.name=QLineEdit(reader.get("name","")); self.email=QLineEdit(reader.get("email") or ""); self.phone=QLineEdit(reader.get("phone") or "")
        form.addRow("Jméno a příjmení",self.name); form.addRow("E-mail",self.email); form.addRow("Telefon",self.phone)
        b=styled_button("Uložit",True); b.clicked.connect(self.accept); form.addRow(b)
    def values(self): return self.name.text(),self.email.text(),self.phone.text()

class ImportDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent); self.setWindowTitle("Vyhledat knihu online"); self.setMinimumWidth(520)
        v=QVBoxLayout(self); self.query=QLineEdit(); self.query.setPlaceholderText("Název knihy nebo autor…")
        self.results=QComboBox(); self.results.setMinimumWidth(480)
        self.data=[]; search=styled_button("Vyhledat",True); self.search_button=search; search.clicked.connect(self.search)
        v.addWidget(make_label("Veřejný katalog Open Library",14,TEXT,True)); v.addWidget(self.query); v.addWidget(search); v.addWidget(self.results)
        self.info=make_label("Vyhledej knihu a vyber výsledek.",10,MUTED); v.addWidget(self.info)
        add=styled_button("Přidat vybranou knihu",True); add.clicked.connect(self.accept); v.addWidget(add)
    def search(self):
        self.search_button.setEnabled(False); self.info.setText("Vyhledávám v Open Library…")
        self._worker=Worker(search_open_library,self.query.text())
        self._worker.signals.finished.connect(self.search_complete)
        self._worker.signals.error.connect(self.search_error)
        QThreadPool.globalInstance().start(self._worker)
    def search_complete(self, results):
        self.data=results; self.results.clear(); self.search_button.setEnabled(True)
        for item in self.data: self.results.addItem(f'{item["title"]} — {item["author_name"]}')
        self.info.setText(f"Nalezeno: {len(self.data)}. Obrázky se stáhnou jen pokud jsou dostupné.")
    def search_error(self, message):
        self.search_button.setEnabled(True); self.info.setText("Vyhledávání se nezdařilo.")
        QMessageBox.warning(self,"Vyhledávání se nezdařilo",message)
    def selected(self):
        i=self.results.currentIndex()
        return self.data[i] if 0 <= i < len(self.data) else None

class Dashboard(QWidget):
    def __init__(self, db):
        super().__init__(); self.db=db; self.layout=QVBoxLayout(self)
        self.layout.addWidget(make_label("Vítejte v SMART LIBRARY",25,TEXT,True))
        self.layout.addWidget(make_label("Čtení otevírá nové světy.",12,MUTED))
        self.stats=QGridLayout(); self.layout.addLayout(self.stats)
        self.alert=make_label("",11,MUTED); self.layout.addWidget(self.alert)
        self.layout.addWidget(make_label("Nejpůjčovanější knihy",17,TEXT,True))
        self.popular=QTableWidget(0,3); self.popular.setHorizontalHeaderLabels(["Kniha","Výpůjček","Aktivní"])
        self.popular.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.layout.addWidget(self.popular)
        self.layout.addWidget(make_label("Poslední výpůjčky",17,TEXT,True))
        self.recent=QTableWidget(0,4); self.recent.setHorizontalHeaderLabels(["Kniha","Čtenář","Vypůjčeno","Vrátit do"])
        self.recent.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.layout.addWidget(self.recent)
        self.refresh()
    def refresh(self):
        while self.stats.count():
            item=self.stats.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        s=self.db.stats()
        cards=[("Titulů v katalogu",s["books"]),("Dostupných kusů",s["available"]),("Vypůjčených kusů",s["borrowed"]),("Registrovaných čtenářů",s["readers"])]
        for i,(name,value) in enumerate(cards):
            f=panel(); l=QVBoxLayout(f); l.addWidget(make_label(name,11,MUTED)); l.addWidget(make_label(value,26,TEXT,True)); self.stats.addWidget(f,0,i)
        self.alert.setText(f"Po termínu: {s['overdue']}   •   Vrátit během 7 dní: {s['due_soon']}")
        popular=self.db.top_books(5); self.popular.setRowCount(len(popular))
        for r,item in enumerate(popular):
            self.popular.setItem(r,0,QTableWidgetItem(item["title"]))
            self.popular.setItem(r,1,QTableWidgetItem(str(item["loan_count"])))
            self.popular.setItem(r,2,QTableWidgetItem(str(item["active_count"])))
        rows=self.db.list_loans(active_only=True)[:8]; self.recent.setRowCount(len(rows))
        for r,x in enumerate(rows):
            for c,k in enumerate(("book_title","reader_name","loan_date","due_date")): self.recent.setItem(r,c,QTableWidgetItem(str(x[k])))

class CatalogPage(QWidget):
    def __init__(self, db, refresh_all):
        super().__init__(); self.db=db; self.refresh_all=refresh_all
        v=QVBoxLayout(self); top=QHBoxLayout()
        top.addWidget(make_label("Knihy",23,TEXT,True)); top.addStretch()
        imp=styled_button("＋ Importovat z katalogu",False); imp.clicked.connect(self.import_book); top.addWidget(imp)
        add=styled_button("＋ Přidat knihu",True); add.clicked.connect(self.add_book); top.addWidget(add)
        v.addLayout(top)
        bar=QHBoxLayout(); self.search=QLineEdit(); self.search.setPlaceholderText("Hledat název, autora nebo ISBN…"); self.search.textChanged.connect(self.refresh)
        self.genre=QComboBox(); self.genre.addItem("Všechny žánry"); self.genre.currentTextChanged.connect(self.refresh)
        self.sort=QComboBox(); self.sort.addItem("Název A–Z","title"); self.sort.addItem("Autor A–Z","author"); self.sort.addItem("Rok vydání","year"); self.sort.addItem("Oblíbenost","popular"); self.sort.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.search,1); bar.addWidget(self.genre); bar.addWidget(self.sort); v.addLayout(bar)
        self.scroll=QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.NoFrame); self.container=QWidget(); self.container.setStyleSheet(f"background:{BG};"); self.grid=QGridLayout(self.container); self.grid.setSpacing(12); self.scroll.setWidget(self.container); v.addWidget(self.scroll,1)
        self.columns=1
        self.refresh()
    def resizeEvent(self,event):
        super().resizeEvent(event)
        columns=1 if self.width()<980 else 2
        if columns!=self.columns:
            self.columns=columns; self.refresh()
    def refresh(self):
        current=self.genre.currentText()
        genre_filter=None if current=="Všechny žánry" else current
        books=self.db.list_books(self.search.text(),genre_filter,self.sort.currentData())
        genres=sorted({b["genre"] for b in self.db.list_books() if b["genre"]})
        if self.genre.count()!=len(genres)+1:
            self.genre.blockSignals(True); self.genre.clear(); self.genre.addItem("Všechny žánry"); self.genre.addItems(genres)
            self.genre.setCurrentText(current if current in ["Všechny žánry"]+genres else "Všechny žánry"); self.genre.blockSignals(False)
        if self.genre.currentText()!=current:
            books=self.db.list_books(self.search.text(),None if self.genre.currentText()=="Všechny žánry" else self.genre.currentText(),self.sort.currentData())
        while self.grid.count():
            item=self.grid.takeAt(0)
            widget=item.widget()
            if widget:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        for i,b in enumerate(books):
            self.grid.addWidget(BookCard(b,self.detail),i//self.columns,i%self.columns)
        if not books: self.grid.addWidget(make_label("Žádné knihy. Přidej knihu nebo ji importuj z online katalogu.",12,MUTED),0,0)
    def add_book(self):
        d=BookDialog(self)
        if d.exec():
            data = d.values()
            if not data["title"]:
                QMessageBox.information(self, "Chybí název", "Vyplň název knihy.")
                return
            try:
                self.db.add_book(data)
                self.refresh_all()
            except Exception as e:
                QMessageBox.warning(self, "Knihu se nepodařilo uložit", str(e))
    def import_book(self):
        d=ImportDialog(self)
        if d.exec():
            b=d.selected()
            if b:
                progress=QProgressDialog("Stahuji dostupné obrázky…", None, 0, 0, self)
                progress.setCancelButton(None); progress.setWindowModality(Qt.WindowModal); progress.setMinimumDuration(0); progress.show()
                self._progress=progress
                worker=Worker(self.fetch_import_images,b)
                worker.signals.finished.connect(self.import_images_ready)
                worker.signals.error.connect(self.import_images_error)
                self._import_worker=worker
                QThreadPool.globalInstance().start(worker)
    @staticmethod
    def fetch_import_images(book):
        book=dict(book); book["cover_path"]=""; book["author_photo_path"]=""; book["total_copies"]=1
        if book.get("cover_url"):
            try: book["cover_path"]=str(Path(download_image(book["cover_url"],BASE/"assets"/"covers")).relative_to(BASE))
            except Exception: pass
        if book.get("author_photo_url"):
            try: book["author_photo_path"]=str(Path(download_image(book["author_photo_url"],BASE/"assets"/"authors")).relative_to(BASE))
            except Exception: pass
        return book
    @Slot(object)
    def import_images_ready(self,book):
        self._progress.close()
        try:
            self.db.add_book(book); self.refresh_all()
        except Exception as exc: QMessageBox.warning(self,"Import se nezdařil",f"Knihu se nepodařilo přidat.\n\n{exc}")
    @Slot(str)
    def import_images_error(self,message):
        self._progress.close(); QMessageBox.warning(self,"Import se nezdařil",message)
    def detail(self, book):
        d=QDialog(self); d.setWindowTitle(book["title"]); d.setMinimumSize(700,480); d.resize(740,520)
        d.setStyleSheet(f"QDialog{{background:{BG};color:{TEXT}}}")
        v=QVBoxLayout(d); v.setContentsMargins(20,20,20,20); v.setSpacing(16)
        row=QHBoxLayout(); row.setSpacing(20)
        media_box=panel(); media_box.setFixedWidth(252)
        media=QVBoxLayout(media_box); media.setContentsMargins(16,16,16,16); media.setSpacing(10)
        media.addWidget(make_label("Oficiální obálka",11,MUTED,True))
        media.addWidget(BookCover(book.get("cover_path",""),book["title"]), 0, Qt.AlignLeft)
        media.addSpacing(4)
        media.addWidget(make_label("Jak vypadá v reálném životě",11,MUTED,True))
        real_path = book.get("real_photo_path") or ""
        media.addWidget(RealBookPhoto(real_path,book["title"],size=(220,160),parent=media_box))
        if real_path and asset_file(real_path).exists():
            zoom=styled_button("Zvětšit fotku")
            zoom.clicked.connect(lambda: show_image_preview(d, book["title"], real_path))
            media.addWidget(zoom, 0, Qt.AlignLeft)
        media.addStretch(1)
        row.addWidget(media_box)

        info_box=panel()
        info_wrap=QVBoxLayout(info_box); info_wrap.setContentsMargins(0,0,0,0)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:0}")
        info_content=QWidget(); info_content.setStyleSheet("background:transparent")
        info=QVBoxLayout(info_content); info.setContentsMargins(20,18,20,18); info.setSpacing(10)
        info.addWidget(make_label(book.get("genre") or "KNIHA", 11, "#91A96C", True))
        info.addWidget(make_label(book["title"], 22, TEXT, True))
        info.addWidget(make_label(book.get("author_name") or "Neznámý autor", 14, MUTED, True))
        info.addSpacing(4)
        meta_rows = [
            ("Žánr", book.get("genre") or "—"),
            ("Rok vydání", book.get("year") or "—"),
            ("Vazba", book.get("binding") or "—"),
            ("ISBN", book.get("isbn") or "—"),
            ("Výtisky", f'Celkem: {book.get("total_copies",0)}   •   Vypůjčeno: {book.get("borrowed_copies",0)}   •   Dostupné: {book.get("available_copies",0)}'),
        ]
        for label, value in meta_rows:
            line=QHBoxLayout(); line.setSpacing(10)
            k=make_label(f"{label}:", 12, MUTED, True); k.setFixedWidth(92)
            val=make_label(value, 12, TEXT, label=="Výtisky")
            line.addWidget(k, 0, Qt.AlignTop); line.addWidget(val, 1)
            info.addLayout(line)
        info.addSpacing(6)
        info.addWidget(make_label("Popis", 11, MUTED, True))
        info.addWidget(make_label(book.get("description") or "Bez popisu.", 12, TEXT))
        if book.get("author_photo_path") and asset_file(book["author_photo_path"]).exists():
            info.addSpacing(6)
            info.addWidget(make_label("Autor",11,MUTED,True))
            info.addWidget(AuthorPortrait(book["author_photo_path"], book.get("author_name","Autor"), 72))
        info.addStretch(1)
        scroll.setWidget(info_content); info_wrap.addWidget(scroll)
        row.addWidget(info_box,1)
        v.addLayout(row,1)
        actions=QHBoxLayout(); actions.addStretch(1)
        edit=styled_button("Upravit",True); delete=styled_button("Smazat")
        edit.clicked.connect(lambda: self.edit_book(book,d)); delete.clicked.connect(lambda: self.delete_book(book,d))
        actions.addWidget(edit); actions.addWidget(delete); v.addLayout(actions); d.exec()
    def edit_book(self,book,dialog):
        form=BookDialog(self,book)
        if form.exec():
            data = form.values()
            if not data["title"]:
                QMessageBox.information(self, "Chybí název", "Vyplň název knihy.")
                return
            try:
                self.db.update_book(book["id"], data)
                dialog.accept()
                self.refresh_all()
            except Exception as e:
                QMessageBox.warning(self, "Úprava se nezdařila", str(e))
    def delete_book(self,book,dialog):
        if QMessageBox.question(self,"Smazat knihu","Opravdu chceš knihu smazat?") == QMessageBox.Yes:
            try: self.db.delete_book(book["id"]); dialog.accept(); self.refresh_all()
            except Exception as e: QMessageBox.warning(self,"Nelze smazat",str(e))

class ReadersPage(QWidget):
    def __init__(self,db,refresh_all):
        super().__init__(); self.db=db; self.refresh_all=refresh_all; v=QVBoxLayout(self)
        top=QHBoxLayout(); top.addWidget(make_label("Čtenáři",23,TEXT,True)); top.addStretch()
        b=styled_button("＋ Nový čtenář",True); b.clicked.connect(self.add); top.addWidget(b)
        edit=styled_button("Upravit vybraného"); edit.clicked.connect(self.edit); top.addWidget(edit)
        history=styled_button("Historie a výpůjčky"); history.clicked.connect(self.show_history); top.addWidget(history); v.addLayout(top)
        self.search=QLineEdit(); self.search.setPlaceholderText("Hledat jméno, e-mail nebo ID čtenáře…"); self.search.textChanged.connect(self.refresh); v.addWidget(self.search)
        self.table=QTableWidget(0,5); self.table.setHorizontalHeaderLabels(["ID čtenáře","Jméno","E-mail","Telefon","Aktivní výpůjčky"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.table.itemDoubleClicked.connect(lambda *_: self.show_history()); v.addWidget(self.table); self.refresh()
    def refresh(self):
        rows=self.db.list_readers(self.search.text()); self.table.setRowCount(len(rows))
        for r,x in enumerate(rows):
            for c,k in enumerate(("reader_code","name","email","phone","active_loans")):
                item=QTableWidgetItem(str(x[k] or ""))
                if c==0: item.setData(Qt.UserRole,x["id"])
                self.table.setItem(r,c,item)
    def selected_reader(self):
        row=self.table.currentRow()
        if row<0: return None
        rid=self.table.item(row,0).data(Qt.UserRole)
        return next((x for x in self.db.list_readers() if x["id"]==rid),None)
    def add(self):
        d=ReaderDialog(self)
        if d.exec():
            try:
                self.db.add_reader(*d.values())
                self.refresh_all()
            except Exception as e:
                QMessageBox.warning(self, "Čtenáře se nepodařilo uložit", str(e))
    def edit(self):
        reader=self.selected_reader()
        if not reader: QMessageBox.information(self,"Vyber čtenáře","Nejdřív vyber čtenáře v seznamu."); return
        d=ReaderDialog(self,reader)
        if d.exec():
            try: self.db.update_reader(reader["id"],*d.values()); self.refresh_all()
            except Exception as exc: QMessageBox.warning(self,"Úprava se nezdařila",str(exc))
    def show_history(self):
        reader=self.selected_reader()
        if not reader: QMessageBox.information(self,"Vyber čtenáře","Nejdřív vyber čtenáře v seznamu."); return
        d=QDialog(self); d.setWindowTitle(f"Výpůjčky: {reader['name']} ({reader['reader_code']})"); d.resize(760,420); layout=QVBoxLayout(d)
        table=QTableWidget(0,5); table.setHorizontalHeaderLabels(["Kniha","Autor","Vypůjčeno","Termín","Vráceno"]); table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        rows=self.db.reader_history(reader["id"]); table.setRowCount(len(rows))
        for r,item in enumerate(rows):
            for c,key in enumerate(("book_title","author_name","loan_date","due_date","return_date")): table.setItem(r,c,QTableWidgetItem(str(item[key] or "Aktivní")))
        layout.addWidget(table); d.exec()

class LoansPage(QWidget):
    def __init__(self,db,refresh_all):
        super().__init__(); self.db=db; self.refresh_all=refresh_all; v=QVBoxLayout(self)
        top=QHBoxLayout(); top.addWidget(make_label("Výpůjčky",23,TEXT,True)); top.addStretch()
        new=styled_button("＋ Vypůjčit knihu",True); new.clicked.connect(self.new_loan); top.addWidget(new)
        ret=styled_button("Vrátit vybranou",False); ret.clicked.connect(self.return_book); top.addWidget(ret); v.addLayout(top)
        self.table=QTableWidget(0,6); self.table.setHorizontalHeaderLabels(["Kniha","Čtenář","Vypůjčeno","Vrátit do","Vráceno","Stav"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); v.addWidget(self.table); self.refresh()
    def refresh(self):
        rows=self.db.list_loans(); self.table.setRowCount(len(rows))
        for r,x in enumerate(rows):
            vals=[x["book_title"],x["reader_name"],x["loan_date"],x["due_date"],x["return_date"] or "—", "Vráceno" if x["return_date"] else ("Po termínu" if x["due_date"] < __import__("datetime").date.today().isoformat() else "Vypůjčeno")]
            for c,val in enumerate(vals): self.table.setItem(r,c,QTableWidgetItem(str(val)))
            self.table.item(r,0).setData(Qt.UserRole,x["id"])
    def new_loan(self):
        books=self.db.available_books(); readers=self.db.list_readers()
        if not books or not readers:
            QMessageBox.information(self,"Chybí údaje","Nejdřív přidej knihu s dostupným kusem a alespoň jednoho čtenáře."); return
        d=QDialog(self); d.setWindowTitle("Nová výpůjčka"); f=QFormLayout(d)
        book=QComboBox(); reader=QComboBox()
        for x in books: book.addItem(f'{x["title"]} — {x["author_name"]}',x["id"])
        for x in readers: reader.addItem(x["name"],x["id"])
        due=QDateEdit(); due.setCalendarPopup(True); due.setMinimumDate(QDate.currentDate()); due.setDate(QDate.currentDate().addDays(30))
        f.addRow("Kniha",book); f.addRow("Čtenář",reader); f.addRow("Termín vrácení",due)
        ok=styled_button("Potvrdit výpůjčku",True); ok.clicked.connect(d.accept); f.addRow(ok)
        if d.exec():
            try: self.db.create_loan(book.currentData(),reader.currentData(),due.date().toString("yyyy-MM-dd")); self.refresh_all()
            except Exception as e: QMessageBox.warning(self,"Výpůjčka se nezdařila",str(e))
    def return_book(self):
        row=self.table.currentRow()
        if row<0: QMessageBox.information(self,"Vyber výpůjčku","Nejdřív vyber řádek s aktivní výpůjčkou."); return
        loan_id=self.table.item(row,0).data(Qt.UserRole)
        try: self.db.return_loan(loan_id); self.refresh_all()
        except Exception as e: QMessageBox.warning(self,"Vrácení se nezdařilo",str(e))

class StatisticsPage(QWidget):
    def __init__(self,db,refresh_all):
        super().__init__(); self.db=db; self.refresh_all=refresh_all; v=QVBoxLayout(self); v.addWidget(make_label("Statistiky knihovny",23,TEXT,True))
        self.summary=make_label("",14,TEXT); v.addWidget(self.summary)
        self.top=QTableWidget(0,2); self.top.setHorizontalHeaderLabels(["Nejčastěji půjčované knihy","Počet výpůjček"]); self.top.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); v.addWidget(self.top)
        actions=QHBoxLayout()
        for label,callback in (("Export CSV",self.export),("Export zálohy JSON",self.export_json),("Import zálohy JSON",self.import_json),("Záloha systému ZIP",self.backup),("Obnovit ZIP",self.restore),("Zálohovat SQLite",self.backup_sqlite),("Obnovit SQLite",self.restore_sqlite),("Historie změn",self.show_audit)):
            button=styled_button(label,label=="Export CSV"); button.clicked.connect(callback); actions.addWidget(button)
        actions.addStretch(); v.addLayout(actions); self.refresh()
    def refresh(self):
        s=self.db.stats(); self.summary.setText(f'Knih: {s["books"]}   |   Čtenářů: {s["readers"]}   |   Aktivních výpůjček: {s["loans"]}   |   Po termínu: {s["overdue"]}')
        rows=self.db.top_books(); self.top.setRowCount(len(rows))
        for r,x in enumerate(rows):
            self.top.setItem(r,0,QTableWidgetItem(x["title"])); self.top.setItem(r,1,QTableWidgetItem(str(x["loan_count"])))
    def export(self):
        path=self.db.export_csv(BASE/"export")
        QMessageBox.information(self,"Export dokončen",f"Data byla uložena do:\n{path}")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    def export_json(self):
        target,_=QFileDialog.getSaveFileName(self,"Exportovat data",str(BASE/"export"/"smart_library_backup.json"),"JSON (*.json)")
        if not target: return
        try: self.db.export_json(target); QMessageBox.information(self,"Export dokončen",f"Záloha včetně čtenářských údajů byla uložena do:\n{target}")
        except Exception as exc: QMessageBox.warning(self,"Export se nezdařil",str(exc))
    def import_json(self):
        source,_=QFileDialog.getOpenFileName(self,"Importovat data","","JSON (*.json)")
        if not source: return
        if QMessageBox.question(self,"Importovat data","Import sloučí záznamy do aktuální databáze. Pokračovat?")!=QMessageBox.Yes: return
        try:
            counts=self.db.import_json(source); self.refresh_all()
            QMessageBox.information(self,"Import dokončen",f"Zpracováno: {counts['books']} knih, {counts['readers']} čtenářů, {counts['loans']} výpůjček.")
        except Exception as exc: QMessageBox.warning(self,"Import se nezdařil",str(exc))
    def backup(self):
        target,_=QFileDialog.getSaveFileName(self,"Zálohovat projekt",str(BASE/"backups"/"smart_library_backup.zip"),"SMART LIBRARY záloha (*.zip)")
        if not target: return
        try: self.db.backup_bundle(target); QMessageBox.information(self,"Záloha dokončena",f"Záloha databáze a lokálních obrázků byla uložena do:\n{target}")
        except Exception as exc: QMessageBox.warning(self,"Záloha se nezdařila",str(exc))
    def backup_sqlite(self):
        target,_=QFileDialog.getSaveFileName(self,"Zálohovat databázi",str(BASE/"backups"/"smart_library.sqlite"),"SQLite (*.sqlite *.db)")
        if not target: return
        try: self.db.backup(target); QMessageBox.information(self,"Záloha dokončena",f"Databáze byla zálohována do:\n{target}")
        except Exception as exc: QMessageBox.warning(self,"Záloha se nezdařila",str(exc))
    def restore(self):
        source,_=QFileDialog.getOpenFileName(self,"Obnovit zálohu systému",str(BASE/"backups"),"SMART LIBRARY záloha (*.zip)")
        if not source: return
        if QMessageBox.question(self,"Obnovit zálohu","Obnovení nahradí aktuální data. Před obnovou bude vytvořena záloha současné databáze a obrázků. Pokračovat?")!=QMessageBox.Yes: return
        try:
            backup=BASE/"backups"/f"before_restore_{QDateTime.currentDateTime().toString('yyyyMMdd_hhmmss')}.zip"
            self.db.backup_bundle(backup); self.db.restore_bundle(source); self.refresh_all()
            QMessageBox.information(self,"Obnova dokončena",f"Databáze obnovena. Původní stav je uložen v:\n{backup}")
        except Exception as exc: QMessageBox.warning(self,"Obnova se nezdařila",str(exc))
    def restore_sqlite(self):
        source,_=QFileDialog.getOpenFileName(self,"Obnovit databázi",str(BASE/"backups"),"SQLite (*.sqlite *.db)")
        if not source: return
        if QMessageBox.question(self,"Obnovit databázi","Obnovení nahradí aktuální data. Před obnovou bude vytvořena automatická záloha. Pokračovat?")!=QMessageBox.Yes: return
        try:
            backup=BASE/"backups"/f"before_restore_{QDateTime.currentDateTime().toString('yyyyMMdd_hhmmss')}.sqlite"
            self.db.backup(backup); self.db.restore(source); self.refresh_all()
            QMessageBox.information(self,"Obnova dokončena",f"Databáze obnovena. Původní stav je uložen v:\n{backup}")
        except Exception as exc: QMessageBox.warning(self,"Obnova se nezdařila",str(exc))
    def show_audit(self):
        dialog=QDialog(self); dialog.setWindowTitle("Historie změn"); dialog.resize(780,460); layout=QVBoxLayout(dialog)
        table=QTableWidget(0,5); table.setHorizontalHeaderLabels(["Čas","Typ","ID","Událost","Podrobnosti"]); table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        rows=self.db.audit_history(500); table.setRowCount(len(rows))
        for r,item in enumerate(rows):
            for c,key in enumerate(("created_at","entity_type","entity_id","action","details")): table.setItem(r,c,QTableWidgetItem(str(item[key] or "")))
        layout.addWidget(table); dialog.exec()

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle("SMART LIBRARY"); self.resize(1250,800); self.setMinimumSize(980,650)
        self.db=LibraryDB(BASE/"data"/"smart_library.db")
        central=QWidget(); self.setCentralWidget(central); root=QHBoxLayout(central); root.setContentsMargins(0,0,0,0); root.setSpacing(0)
        side=QFrame(); side.setFixedWidth(245); side.setStyleSheet(f"background:{PANEL};")
        sv=QVBoxLayout(side); sv.setContentsMargins(18,22,18,18)
        logo=QLabel("SL"); logo.setAlignment(Qt.AlignCenter); logo.setStyleSheet(f"color:{GOLD};font-family:Georgia;font-size:58px;font-weight:700;border:3px solid {GOLD};border-radius:72px;padding:18px")
        sv.addWidget(logo,0,Qt.AlignCenter); name=make_label("SMART\nLIBRARY",22,WHITE,True); name.setAlignment(Qt.AlignCenter); sv.addWidget(name)
        tagline=make_label("Čtení otevírá nové světy.",10,"#E7DCC8"); tagline.setAlignment(Qt.AlignCenter); sv.addWidget(tagline); sv.addSpacing(25)
        self.stack=QStackedWidget(); self.pages=[Dashboard(self.db),CatalogPage(self.db,self.refresh_all),ReadersPage(self.db,self.refresh_all),LoansPage(self.db,self.refresh_all),StatisticsPage(self.db,self.refresh_all)]
        labels=["⌂  Přehled","▤  Knihy","♟  Čtenáři","⇄  Výpůjčky","▦  Statistiky"]
        self.nav=[]
        for i,text in enumerate(labels):
            b=QPushButton(text); b.setCheckable(True); b.setStyleSheet(f"QPushButton{{color:{WHITE};background:transparent;border:1px solid #315342;border-radius:12px;padding:13px;text-align:left;margin:3px 0}} QPushButton:checked{{background:{SAGE};color:{PANEL};font-weight:700}}")
            b.clicked.connect(lambda checked=False,index=i:self.show_page(index)); sv.addWidget(b); self.nav.append(b)
        sv.addStretch(); sv.addWidget(make_label("A DIFFERENT WAY TO READ",8,"#DCCBAE",True))
        root.addWidget(side); content=QFrame(); content.setStyleSheet(f"background:{BG};"); cv=QVBoxLayout(content); cv.setContentsMargins(24,22,24,22)
        self.stack.addWidget(self.pages[0]); self.stack.addWidget(self.pages[1]); self.stack.addWidget(self.pages[2]); self.stack.addWidget(self.pages[3]); self.stack.addWidget(self.pages[4]); cv.addWidget(self.stack); root.addWidget(content,1)
        self.show_page(0)
    def show_page(self,index):
        self.stack.setCurrentIndex(index)
        for i,b in enumerate(self.nav): b.setChecked(i==index)
        self.refresh_all()
    def refresh_all(self):
        for p in self.pages:
            if hasattr(p,"refresh"): p.refresh()

def main():
    app=QApplication(sys.argv); app.setFont(QFont("Arial",10))
    app.setStyleSheet(f"QLineEdit,QComboBox,QSpinBox,QDateEdit,QTextEdit{{background:{WHITE};border:1px solid {LINE};border-radius:8px;padding:8px;color:{TEXT}}} QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QDateEdit:focus,QTextEdit:focus{{border:2px solid {SAGE}}} QTableWidget{{background:{CARD};alternate-background-color:{BG};gridline-color:{LINE};border:1px solid {LINE};border-radius:10px;selection-background-color:{SAGE};selection-color:{PANEL}}} QTableWidget::item{{padding:5px}} QHeaderView::section{{background:{PANEL};color:{WHITE};padding:8px;border:0}}")
    w=MainWindow(); w.show(); sys.exit(app.exec())

if __name__=="__main__": main()
