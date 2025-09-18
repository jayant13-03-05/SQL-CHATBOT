import os
import re
import sqlite3
import random
import datetime
import tkinter as tk
from tkinter import scrolledtext, messagebox
from openai import OpenAI
from dotenv import load_dotenv

# ==============================
# 1. Load API key from .env
# ==============================
load_dotenv()
client = OpenAI()

# ==============================
# 2. Create Sales DB with Dummy Data
# ==============================
def create_sales_db(path="sales.db", n=5000):
    conn = sqlite3.connect(path)
    cur = conn.cursor()

    cur.execute('''
      CREATE TABLE IF NOT EXISTS sales (
        id INTEGER PRIMARY KEY,
        customer_name TEXT,
        product TEXT,
        category TEXT,
        quantity INTEGER,
        price REAL,
        total REAL,
        sale_date TEXT,
        region TEXT,
        payment_mode TEXT
      );
    ''')
    cur.execute("DELETE FROM sales")  # reset

    customers = ["Alice", "Bob", "Charlie", "David", "Eva", "Frank", "Grace", "Hannah",
                 "Ian", "Jack", "Kathy", "Liam", "Mona", "Nina", "Oscar", "Paul",
                 "Robert", "Sophia", "Tom", "Uma", "Victor", "Wendy", "Xavier", "Yara", "Zack"]

    products = [
        ("Laptop", "Electronics"), ("Phone", "Electronics"), ("Headphones", "Accessories"),
        ("Monitor", "Electronics"), ("Keyboard", "Accessories"), ("Mouse", "Accessories"),
        ("Tablet", "Electronics"), ("Smartwatch", "Wearables"), ("Shoes", "Fashion"),
        ("T-Shirt", "Fashion"), ("Jeans", "Fashion"), ("Jacket", "Fashion"),
        ("Refrigerator", "Home Appliance"), ("Washing Machine", "Home Appliance")
    ]

    regions = ["North", "South", "East", "West"]
    payments = ["Credit Card", "Debit Card", "UPI", "Cash", "Net Banking"]

    sales_data = []
    for i in range(n):
        cust = random.choice(customers)
        prod, cat = random.choice(products)
        qty = random.randint(1, 5)
        price = round(random.uniform(10, 2000), 2)
        total = round(price * qty, 2)
        date = (datetime.date.today() - datetime.timedelta(days=random.randint(0, 365))).isoformat()
        region = random.choice(regions)
        pay = random.choice(payments)
        sales_data.append((cust, prod, cat, qty, price, total, date, region, pay))

    cur.executemany(
        "INSERT INTO sales (customer_name, product, category, quantity, price, total, sale_date, region, payment_mode) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        sales_data
    )

    conn.commit()
    conn.close()

# ==============================
# 3. Schema extraction
# ==============================
def get_schema_info(conn):
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [t[0] for t in cur.fetchall()]
    schema = {}
    for table in tables:
        cur.execute(f"PRAGMA table_info({table});")
        cols = [row[1] for row in cur.fetchall()]
        schema[table] = cols
    return schema

def format_schema(schema_dict):
    s = ""
    for table, cols in schema_dict.items():
        s += f"Table: {table}\nColumns: {', '.join(cols)}\n\n"
    return s

# ==============================
# 4. LLM → SQL
# ==============================
def generate_sql_with_openai(user_question, schema_text):
    system_msg = (
        "You are an SQL assistant. Only output a single valid READ-ONLY SQL SELECT statement "
        "that answers the user's question. Use the schema provided. "
        "Never output anything other than the SQL. "
        "If no LIMIT exists, add LIMIT 100. "
        "⚠️ IMPORTANT: Use only SQLite syntax. For dates, use DATE('now','-X day') instead of NOW() or INTERVAL."
    )
    prompt = f"Schema:\n{schema_text}\n\nQuestion: {user_question}"

    resp = client.chat.completions.create(
        model="YOUR_MODEL_HERE",
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt}
        ],
        temperature=0.0,
        max_tokens=400
    )
    return resp.choices[0].message.content

# ==============================
# 5. Helpers: extract + validate SQL
# ==============================
def extract_sql(text):
    match = re.search(r"```(?:sql)?\n(.*?)```", text, re.S | re.I)
    if match:
        sql = match.group(1).strip()
    else:
        sql = text.strip()
    if ";" in sql:
        sql = sql.split(";")[0] + ";"
    return sql

def is_safe_select(sql):
    if not re.match(r"^\s*SELECT\b", sql, re.I):
        return False
    forbidden = r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|PRAGMA|REPLACE|VACUUM)\b"
    if re.search(forbidden, sql, re.I):
        return False
    if sql.count(";") > 1:
        return False
    return True

# ==============================
# 6. Run query
# ==============================
def run_query(conn, sql):
    cur = conn.cursor()
    cur.execute(sql)
    cols = [d[0] for d in cur.description] if cur.description else []
    rows = cur.fetchall()
    return cols, rows

# ==============================
# 7. Tkinter GUI
# ==============================
def start_gui(conn, schema_text):
    last_result = {"cols": [], "rows": []}

    def ask_question(event=None):
        q = entry.get()
        if not q.strip():
            messagebox.showwarning("Input Error", "Please enter a query")
            return

        # clear previous output
        output.delete(1.0, tk.END)

        try:
            raw = generate_sql_with_openai(q, schema_text)
            sql = extract_sql(raw)
            output.insert(tk.END, f"\n🟢 Bot (SQL): {sql}\n")
            if not is_safe_select(sql):
                output.insert(tk.END, "❌ SQL rejected by safety check.\n\n")
                return
            cols, rows = run_query(conn, sql)
            last_result["cols"], last_result["rows"] = cols, rows
            if not rows:
                output.insert(tk.END, "⚠️ No rows found.\n\n")
            else:
                # --- Proper aligned table ---
                col_widths = [max(len(str(x)) for x in [col] + [row[i] for row in rows]) + 3 for i, col in enumerate(cols)]

                # Header row (bold + uppercase)
                header = "".join(str(col).upper().ljust(col_widths[i]) for i, col in enumerate(cols))
                output.insert(tk.END, f"\n📊 RESULTS:\n", "bold")
                output.insert(tk.END, header + "\n", "bold")

                # Data rows
                for r in rows[:10]:  # show top 10 rows
                    line = "".join(str(val).ljust(col_widths[i]) for i, val in enumerate(r))
                    output.insert(tk.END, line + "\n")

                output.insert(tk.END, "\n" + "-"*60 + "\n")
        except Exception as e:
            output.insert(tk.END, f"⚠️ Error executing query: {e}\n\n")

    def clear_output():
        output.delete(1.0, tk.END)

    root = tk.Tk()
    root.title("📊 SQL Chatbot (Sales Data)")

    # ---- Center the window ----
    window_width = 1200
    window_height = 600
    screen_width = root.winfo_screenwidth()
    screen_height = root.winfo_screenheight()
    x = int((screen_width / 2) - (window_width / 2))
    y = int((screen_height / 2) - (window_height / 2))
    root.geometry(f"{window_width}x{window_height}+{x}+{y}")
    root.configure(bg="#f5f5f5")

    # ---- Header ----
    header = tk.Label(root, text="💬 Sales SQL Chatbot", font=("Arial", 16, "bold"), bg="#283593", fg="white", pady=10)
    header.pack(fill=tk.X)

    # ---- Input Section ----
    input_frame = tk.Frame(root, bg="#f5f5f5")
    input_frame.pack(pady=15)

    tk.Label(input_frame, text="Enter your question:", font=("Arial", 12), bg="#f5f5f5").pack(side=tk.LEFT, padx=5)
    entry = tk.Entry(input_frame, width=60, font=("Arial", 12))
    entry.pack(side=tk.LEFT, padx=5)

    ask_btn = tk.Button(input_frame, text="Ask", font=("Arial", 12, "bold"), bg="#4caf50", fg="white", command=ask_question)
    ask_btn.pack(side=tk.LEFT, padx=5)

    clear_btn = tk.Button(input_frame, text="Clear", font=("Arial", 12, "bold"), bg="#f44336", fg="white", command=clear_output)
    clear_btn.pack(side=tk.LEFT, padx=5)

    # ---- Results Section ----
    tk.Label(root, text="Results:", font=("Arial", 16, "bold"), bg="#f5f5f5").pack(anchor="w", padx=15)

    output = scrolledtext.ScrolledText(root, width=120, height=25, wrap=tk.WORD, font=("Courier New", 12))
    output.tag_configure("bold", font=("Courier New", 12, "bold"))
    output.pack(padx=15, pady=10, fill=tk.BOTH, expand=True)

    # ---- Bind Enter Key ----
    entry.bind("<Return>", ask_question)

    root.mainloop()

# ==============================
# MAIN
# ==============================
if __name__ == "__main__":
    create_sales_db("sales.db", n=5000)
    ro_conn = sqlite3.connect("file:sales.db?mode=ro", uri=True)
    schema = get_schema_info(ro_conn)
    schema_text = format_schema(schema)
    start_gui(ro_conn, schema_text)
