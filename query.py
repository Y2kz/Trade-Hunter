import sqlite3
import pprint
conn = sqlite3.connect('data/simulations.db')
cur = conn.cursor()
cur.execute("SELECT * FROM paper_trade")
columns = [desc[0] for desc in cur.description]
data = [dict(zip(columns, row)) for row in cur.fetchall()]
pprint.pprint(data)
