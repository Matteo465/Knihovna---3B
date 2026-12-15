# SMART LIBRARY

Desktopová aplikace knihovny v Pythonu + PySide6 + SQLite.

## Spuštění na macOS

V Terminálu přejdi do složky projektu a spusť:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Testy:

```bash
python -m unittest discover -s tests -v
```

Databáze `data/smart_library.db` se vytvoří automaticky. Při prvním spuštění je katalog prázdný: knihy lze přidat ručně nebo vyhledat přes tlačítko **Importovat z katalogu**.

## Funkce
- Katalog knih, vyhledávání, filtrování žánrů, detail a úprava.
- Import bibliografických údajů, obálek a dostupných portrétů autorů z Open Library. Obrázky se ukládají do složek projektu `assets/covers` a `assets/authors`.
- Evidence čtenářů.
- Výpůjčky, termíny vrácení, vracení a kontrola dostupnosti.
- Statistiky a export katalogu do CSV.
- SQLite databáze s cizími klíči, transakcí při půjčování a ochranou historie výpůjček.

## Důležité
Open Library je externí veřejný katalog. Obrázky nemusí existovat u každého záznamu a jejich dostupnost závisí na zdroji. Aplikace ukládá stažené obrázky lokálně. Katalog Open Library je zdroj bibliografických údajů, nikoli evidence fyzického fondu konkrétní knihovny. Počty kusů a výpůjčky spravuje lokální databáze této aplikace.

Před skutečným nasazením v knihovně je potřeba doplnit přihlášení a oprávnění pracovníků, zálohování, ochranu osobních údajů, provozní testy a správu více uživatelů. Současná verze je školní desktopový prototyp pro jednu lokální databázi, nikoli nasazený víceuživatelský systém. Tato školní verze není připravena pro ostré nasazení s reálnými osobními údaji.

## Volitelná demonstrační data
Soubor `sql/seed.sql` obsahuje několik ukázkových záznamů. Nespouští se automaticky; lze jej spustit jednorázově nad databází přes SQLite, pokud chceš připravit demo katalog.
