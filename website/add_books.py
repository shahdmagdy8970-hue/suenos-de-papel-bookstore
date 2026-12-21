import os
from urllib.request import Request, urlopen

from app import app, run, upgrade_db

# title, author, isbn, category, publisher, price
BOOKS = [
    ("Sugar Street", "Naguib Mahfouz", "9780385264709", "Fiction", "Anchor Books", 300),
    ("Palace of Desire", "Naguib Mahfouz", "9780385264686", "Fiction", "Anchor Books", 300),
    ("The Alchemist", "Paulo Coelho", "9780062315007", "Fiction", "HarperOne", 280),
    ("Maybe in Another Life", "Taylor Jenkins Reid", "9781476776880", "Fiction", "Washington Square Press", 350),
    ("A Brief History of Time", "Stephen Hawking", "9780553380163", "Science", "Bantam", 320),
    ("Homo Deus", "Yuval Noah Harari", "9780062464316", "History", "Harper", 450),
    ("Introduction to Algorithms", "Thomas H. Cormen", "9780262046305", "Computer Science", "MIT Press", 900),
    ("Fundamentals of Electric Circuits", "Charles K. Alexander", "9780078028229", "Engineering", "McGraw-Hill", 700),
]


def get_id(table, column, name):
    query = f"SELECT {column} AS id FROM {table} WHERE name = %s"
    row = run(query, (name,), one=True)
    if not row:
        run(f"INSERT INTO {table} (name) VALUES (%s)", (name,))
        row = run(query, (name,), one=True)
    return row["id"]


def save_cover(book_id, isbn):
    folder = os.path.join(app.static_folder, "uploads", "books")
    os.makedirs(folder, exist_ok=True)
    if any(os.path.exists(os.path.join(folder, f"{book_id}.{e}")) for e in ("jpg", "png")):
        return "kept the existing cover"
    url = f"https://covers.openlibrary.org/b/isbn/{isbn}-L.jpg?default=false"
    try:
        with urlopen(Request(url, headers={"User-Agent": "bookstore-course-project"}), timeout=20) as response:
            data = response.read()
    except OSError:
        return "no cover downloaded, upload it from the Admin page"
    if not data.startswith(b"\xff\xd8\xff"):
        return "no cover downloaded, upload it from the Admin page"
    with open(os.path.join(folder, f"{book_id}.jpg"), "wb") as f:
        f.write(data)
    return "cover saved"


upgrade_db()
for title, author, isbn, category, publisher, price in BOOKS:
    find = "SELECT book_id FROM books WHERE isbn = %s OR title = %s"
    book = run(find, (isbn, title), one=True)
    if not book:
        run("INSERT INTO books (isbn, title, author, category_id, supplier_id, price, stock_qty, reorder_level) "
            "VALUES (%s, %s, %s, %s, %s, %s, 10, 5)",
            (isbn, title, author, get_id("categories", "category_id", category),
             get_id("suppliers", "supplier_id", publisher), price))
        book = run(find, (isbn, title), one=True)
    print(title, "->", save_cover(book["book_id"], isbn))
