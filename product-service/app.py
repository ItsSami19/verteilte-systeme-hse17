from flask import Flask, jsonify, request
from flask_cors import CORS
import psycopg2, psycopg2.extras, os, time

app = Flask(__name__)
CORS(app)

DB_HOST = os.getenv("DB_HOST", "postgres")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "minishop")
DB_USER = os.getenv("DB_USER", "shop")
DB_PASS = os.getenv("DB_PASS", "shoppass")


def get_conn():
    return psycopg2.connect(
        host=DB_HOST, port=DB_PORT, dbname=DB_NAME,
        user=DB_USER, password=DB_PASS,
        cursor_factory=psycopg2.extras.RealDictCursor
    )


def init_db():
    for attempt in range(15):
        try:
            conn = get_conn()
            cur  = conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id         SERIAL PRIMARY KEY,
                    name       TEXT           NOT NULL,
                    price      NUMERIC(10,2)  NOT NULL,
                    stock      INT            NOT NULL DEFAULT 0,
                    category   TEXT           NOT NULL,
                    is_custom  BOOLEAN        NOT NULL DEFAULT FALSE
                );
            """)
            cur.execute("SELECT COUNT(*) AS cnt FROM products WHERE is_custom = FALSE;")
            if cur.fetchone()["cnt"] == 0:
                cur.executemany(
                    "INSERT INTO products (name, price, stock, category, is_custom) VALUES (%s,%s,%s,%s,FALSE)",
                    [
                        ("Mechanical Keyboard",  89.99, 15, "Electronics"),
                        ("USB-C Hub",            34.99, 42, "Electronics"),
                        ("Mousepad XL",          19.99, 30, "Accessories"),
                        ("Webcam HD 1080p",      59.99,  8, "Electronics"),
                        ("Desk Lamp LED",        24.99, 20, "Accessories"),
                        ("Cable Management Kit", 12.99, 50, "Accessories"),
                    ]
                )
            conn.commit()
            cur.close(); conn.close()
            print("DB initialisiert.", flush=True)
            return
        except Exception as e:
            print(f"DB nicht bereit ({attempt+1}/15): {e}", flush=True)
            time.sleep(3)
    raise RuntimeError("PostgreSQL nach 15 Versuchen nicht erreichbar.")


def row_to_dict(r):
    d = dict(r)
    d["price"] = float(d["price"])
    return d

@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "product-service"})


@app.route("/products")
def get_products():
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT * FROM products ORDER BY id;")
    rows = [row_to_dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return jsonify(rows)


@app.route("/products/<int:product_id>")
def get_product(product_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT * FROM products WHERE id = %s;", (product_id,))
    row = cur.fetchone(); cur.close(); conn.close()
    if not row:
        return jsonify({"error": "Product not found"}), 404
    return jsonify(row_to_dict(row))


@app.route("/products/<int:product_id>/reduce-stock", methods=["POST"])
def reduce_stock(product_id):
    data = request.get_json(force=True)
    qty  = int(data.get("quantity", 1))
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT stock FROM products WHERE id = %s FOR UPDATE;", (product_id,))
    row = cur.fetchone()
    if not row:
        conn.rollback(); cur.close(); conn.close()
        return jsonify({"error": "Product not found"}), 404
    if row["stock"] < qty:
        conn.rollback(); cur.close(); conn.close()
        return jsonify({"error": "Insufficient stock", "available": row["stock"]}), 409
    cur.execute(
        "UPDATE products SET stock = stock - %s WHERE id = %s RETURNING stock;",
        (qty, product_id)
    )
    new_stock = cur.fetchone()["stock"]
    conn.commit(); cur.close(); conn.close()
    return jsonify({"product_id": product_id, "new_stock": new_stock})


@app.route("/products", methods=["POST"])
def create_product():
    data = request.get_json(force=True)
    name     = (data.get("name")     or "").strip()
    category = (data.get("category") or "").strip()
    try:
        price = float(data["price"])
        stock = int(data["stock"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "name, price, stock, category erforderlich"}), 400

    if not name or not category:
        return jsonify({"error": "name und category duerfen nicht leer sein"}), 400
    if price < 0:
        return jsonify({"error": "price muss >= 0 sein"}), 400
    if stock < 0:
        return jsonify({"error": "stock muss >= 0 sein"}), 400

    conn = get_conn(); cur = conn.cursor()
    cur.execute(
        """INSERT INTO products (name, price, stock, category, is_custom)
           VALUES (%s, %s, %s, %s, TRUE) RETURNING *;""",
        (name, price, stock, category)
    )
    row = dict(cur.fetchone())
    conn.commit(); cur.close(); conn.close()
    row["price"] = float(row["price"])
    return jsonify(row), 201


@app.route("/products/<int:product_id>", methods=["PUT"])
def update_product(product_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT is_custom FROM products WHERE id = %s;", (product_id,))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return jsonify({"error": "Product not found"}), 404
    if not row["is_custom"]:
        cur.close(); conn.close()
        return jsonify({"error": "Seed-Produkte koennen nicht bearbeitet werden"}), 403

    data = request.get_json(force=True)
    fields = {}
    if "name"     in data and data["name"]:     fields["name"]     = str(data["name"]).strip()
    if "category" in data and data["category"]: fields["category"] = str(data["category"]).strip()
    if "price"    in data:
        try:
            p = float(data["price"])
            if p < 0: raise ValueError
            fields["price"] = p
        except (ValueError, TypeError):
            cur.close(); conn.close()
            return jsonify({"error": "Ungültiger Preis"}), 400
    if "stock" in data:
        try:
            s = int(data["stock"])
            if s < 0: raise ValueError
            fields["stock"] = s
        except (ValueError, TypeError):
            cur.close(); conn.close()
            return jsonify({"error": "Ungültiger Lagerbestand"}), 400

    if not fields:
        cur.close(); conn.close()
        return jsonify({"error": "Keine gültigen Felder zum Aktualisieren"}), 400

    set_clause = ", ".join(f"{k} = %s" for k in fields)
    values     = list(fields.values()) + [product_id]
    cur.execute(f"UPDATE products SET {set_clause} WHERE id = %s RETURNING *;", values)
    updated = dict(cur.fetchone())
    conn.commit(); cur.close(); conn.close()
    updated["price"] = float(updated["price"])
    return jsonify(updated)


@app.route("/products/<int:product_id>", methods=["DELETE"])
def delete_product(product_id):
    conn = get_conn(); cur = conn.cursor()
    cur.execute("SELECT is_custom FROM products WHERE id = %s;", (product_id,))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return jsonify({"error": "Product not found"}), 404
    if not row["is_custom"]:
        cur.close(); conn.close()
        return jsonify({"error": "Seed-Produkte koennen nicht geloescht werden"}), 403

    cur.execute("DELETE FROM products WHERE id = %s;", (product_id,))
    conn.commit(); cur.close(); conn.close()
    return jsonify({"deleted": product_id}), 200


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5001, debug=False)
