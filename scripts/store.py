import csv, os, sqlite3
from typing import Dict

CSV_PATH = os.environ.get("CSV_PATH", "data/seeds.csv")
SQLITE_PATH = os.environ.get("SQLITE_PATH", "data/seeds.db")

FIELDS = [
    "Headline",
    "Short Description",
    "URL",
    "Mature Description",
    "Category/Tag?",
    "Contributor",
    "PESTLE Category",
    "Bespoke Tags"
]

def ensure_csv_header():
    exists = os.path.exists(CSV_PATH)
    if not exists:
        os.makedirs(os.path.dirname(CSV_PATH), exist_ok=True)
        with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()

def append_csv(row: Dict[str, str]):
    ensure_csv_header()
    with open(CSV_PATH, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writerow({k: row.get(k, "") for k in FIELDS})

def ensure_sqlite():
    os.makedirs(os.path.dirname(SQLITE_PATH), exist_ok=True)
    con = sqlite3.connect(SQLITE_PATH)
    cur = con.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS seeds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            headline TEXT,
            short_description TEXT,
            url TEXT UNIQUE,
            mature_description TEXT,
            category TEXT,
            contributor TEXT,
            pestle_category TEXT,
            bespoke_tags TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    con.commit()
    con.close()

def upsert_sqlite(row: Dict[str, str]):
    ensure_sqlite()
    con = sqlite3.connect(SQLITE_PATH)
    cur = con.cursor()
    cur.execute(
        """
        INSERT OR IGNORE INTO seeds (headline, short_description, url, mature_description, category, contributor, pestle_category, bespoke_tags)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            row.get("Headline"),
            row.get("Short Description"),
            row.get("URL"),
            row.get("Mature Description"),
            row.get("Category/Tag?"),
            row.get("Contributor"),
            row.get("PESTLE Category"),
            row.get("Bespoke Tags"),
        ),
    )
    con.commit()
    con.close()
