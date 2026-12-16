# SMART LIBRARY

Desktopová aplikace pro správu knihovního fondu, čtenářů a výpůjček. Používá Python, PySide6 a lokální SQLite databázi.

## Instalace a spuštění na macOS

Použij Python 3.10 nebo novější. V Terminálu přejdi do složky projektu:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

Testy spustíš příkazem `python -m unittest discover -s tests -v`. PySide6 se instaluje přímo do virtuálního prostředí.

## Funkce

- Katalog knih s vyhledáváním podle názvu, autora, žánru a ISBN, řazením, detailní kartou, ručními obrázky a počtem kusů.
- Import bibliografických údajů, první věty popisu, obálky a dostupného portrétu autora přes veřejné Open Library API.
- Čtenáři s jedinečným kódem, kontaktními údaji a historií výpůjček.
- Evidence výpůjček a vrácení, termíny, kontrola dostupnosti na aplikační i databázové úrovni a historie změn.
- Dashboard s aktuálními počty, oblíbenými tituly podle skutečných výpůjček, aktivními výpůjčkami a upozorněním na termíny.
- Export katalogu do CSV, přenos dat přes JSON a záloha/obnova databáze včetně lokálních obrázků přes ZIP.

## Data a zálohování

Databáze je `data/smart_library.db`; obrázky se ukládají do `assets/`. Databázové změny se aplikují automatickými dopřednými migracemi při startu. V aplikaci pravidelně vytvářej ZIP zálohu do jiného umístění než do stejného disku; ZIP obsahuje databázi a lokální obrázky. Obnova vytvoří zálohu současné databáze před přepsáním.

JSON export obsahuje také osobní kontaktní údaje čtenářů. Databáze i zálohy jsou omezené oprávněním aktuálního uživatelského účtu, ale nejsou šifrované. Ukládej je na šifrovaný disk a sdílej pouze s oprávněnými pracovníky. CSV export obsahuje bibliografická data katalogu.

## Provozní omezení

Tato verze je lokální desktopová aplikace pro jedno pracoviště. Nemá přihlášení pracovníků, role, synchronizaci mezi počítači ani automatické plánované zálohy. Před nasazením s reálnými osobními údaji ve víceuživatelském provozu je nutné doplnit řízení přístupu, provozní zálohování, obnovovací postupy a posoudit pravidla ochrany osobních údajů. Open Library vyžaduje připojení k internetu pouze při online vyhledávání a získávání obrázků; účet ani API klíč nejsou potřeba.

## Demonstrace

`sql/seed.sql` obsahuje volitelná demonstrační data. Nespouštějí se automaticky. V produkčních datech je nespouštěj.
