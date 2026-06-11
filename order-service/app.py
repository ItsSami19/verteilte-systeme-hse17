from flask import Flask, jsonify, request
from flask_cors import CORS
import psycopg2, psycopg2.extras, os, time, uuid, requests

app = Flask(__name__)
CORS(app)

PRODUCT_SERVICE_URL = os.getenv("PRODUCT_SERVICE_URL", "http://product-service:5001")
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
            cur = conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    id           TEXT PRIMARY KEY,
                    product_id   INT NOT NULL,
                    product_name TEXT NOT NULL,
                    quantity     INT NOT NULL,
                    total_price  NUMERIC(10,2) NOT NULL,
                    status       TEXT NOT NULL DEFAULT 'confirmed',
                    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
            """)
            conn.commit(); cur.close(); conn.close()
            print("DB initialisiert.", flush=True)
            return
        except Exception as e:
            print(f"DB nicht bereit ({attempt+1}/15): {e}", flush=True)
            time.sleep(3)
    raise RuntimeError("PostgreSQL nach 15 Versuchen nicht erreichbar.")


@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "order-service"})


@app.route("/orders", methods=["GET"])
def get_orders():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM orders ORDER BY created_at DESC;")
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    for r in rows:
        r["total_price"] = float(r["total_price"])
        r["created_at"] = r["created_at"].isoformat()
    return jsonify(rows)


@app.route("/orders", methods=["POST"])
def create_order():
    data = request.get_json(force=True)
    if not data or "product_id" not in data or "quantity" not in data:
        return jsonify({"error": "product_id and quantity required"}), 400

    pid = int(data["product_id"])
    qty = int(data["quantity"])

    try:
        resp = requests.get(f"{PRODUCT_SERVICE_URL}/products/{pid}", timeout=5)
        if resp.status_code != 200:
            return jsonify({"error": "Product not found"}), 404
        product = resp.json()
    except Exception as e:
        return jsonify({"error": f"product-service nicht erreichbar: {e}"}), 503

    if product["stock"] < qty:
        return jsonify({"error": "Insufficient stock", "available": product["stock"]}), 409

    try:
        sr = requests.post(
            f"{PRODUCT_SERVICE_URL}/products/{pid}/reduce-stock",
            json={"quantity": qty}, timeout=5
        )
        if sr.status_code == 409:
            return jsonify(sr.json()), 409
        if not sr.ok:
            return jsonify({"error": "Lagerbestand konnte nicht aktualisiert werden"}), 502
    except Exception as e:
        return jsonify({"error": f"Stock-Update fehlgeschlagen: {e}"}), 503

    order_id = str(uuid.uuid4())[:8]
    total    = round(product["price"] * qty, 2)
    conn = get_conn()
    cur  = conn.cursor()
    cur.execute(
        """INSERT INTO orders (id, product_id, product_name, quantity, total_price)
           VALUES (%s, %s, %s, %s, %s) RETURNING *;""",
        (order_id, pid, product["name"], qty, total)
    )
    row = dict(cur.fetchone())
    conn.commit(); cur.close(); conn.close()
    row["total_price"] = float(row["total_price"])
    row["created_at"]  = row["created_at"].isoformat()
    return jsonify(row), 201


@app.route("/orders/<order_id>", methods=["GET"])
def get_order(order_id):
    conn = get_conn()
    cur  = conn.cursor()
    cur.execute("SELECT * FROM orders WHERE id = %s;", (order_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return jsonify({"error": "Order not found"}), 404
    row = dict(row)
    row["total_price"] = float(row["total_price"])
    row["created_at"]  = row["created_at"].isoformat()
    return jsonify(row)


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5002, debug=False)
