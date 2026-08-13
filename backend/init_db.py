import sqlite3
import os

DB_PATH = "app.db"

def init_db():
    print("Initializing SQLite database...")
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    cursor = conn.cursor()
    
    with open("schema.sql", "r") as f:
        schema_script = f.read()
        
    cursor.executescript(schema_script)
    conn.commit()
    conn.close()
    print("Database initialized successfully at app.db! 🎉")

if __name__ == "__main__":
    init_db()
