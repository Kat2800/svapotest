#!/usr/bin/env python3
"""
Cloud District: ricevitore ordini + interfaccia minima.

Si iscrive al topic MQTT su cui il sito pubblica gli ordini, li salva in SQLite
e li mostra in una pagina web protetta da password.

Avvio in locale:
    pip install -r requirements.txt
    python ordini_server.py
Su Render parte con gunicorn (vedi render.yaml).
    -> apri http://127.0.0.1:5000  (utente: admin, password: clouddd)

Variabili opzionali: ADMIN_USER, ADMIN_PASSWORD, BROKER_HOST, BROKER_PORT, ORDER_TOPIC, DB_PATH, HOST, PORT
"""
import json
import os
import re
import secrets
import sqlite3
import threading
from datetime import datetime

import paho.mqtt.client as mqtt
from flask import Flask, Response, redirect, render_template_string, request, url_for

BROKER_HOST = os.getenv("BROKER_HOST", "broker.emqx.io")
BROKER_PORT = int(os.getenv("BROKER_PORT", "1883"))
# Deve essere identico a ORDER_TOPIC in index_1.html
ORDER_TOPIC = os.getenv("ORDER_TOPIC", "cloud-district-torino/ordini/d65ecea6d2fe558c")
DB_PATH = os.getenv("DB_PATH", "ordini.db")
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "5000"))

ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "clouddd")
# Online la pagina espone gli ordini dei clienti: niente password di default.
if os.getenv("RENDER") and ADMIN_PASSWORD in ("clouddd", "", "admin"):
    raise SystemExit("ADMIN_PASSWORD non sicura: impostala nelle Environment di Render.")

ID_RE = re.compile(r"^CD-\d{4}-[A-Z0-9]{5}$")
STATI = ["da preparare", "pronto", "ritirato", "annullato"]

db_lock = threading.Lock()


def db():
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


con = db()
con.execute(
    """CREATE TABLE IF NOT EXISTS ordini (
        id TEXT PRIMARY KEY,
        ricevuto TEXT NOT NULL,
        creato TEXT,
        items TEXT NOT NULL,
        totale REAL NOT NULL,
        anomalia TEXT,
        stato TEXT NOT NULL DEFAULT 'da preparare'
    )"""
)
con.commit()


# ---------- MQTT ----------
def valida(payload):
    """Il broker è pubblico: chiunque conosca il topic può scrivere. Controlla tutto."""
    o = json.loads(payload)
    if not isinstance(o, dict) or not ID_RE.match(str(o.get("id", ""))):
        raise ValueError("numero ordine non valido")
    righe = o.get("items")
    if not isinstance(righe, list) or not 1 <= len(righe) <= 50:
        raise ValueError("righe non valide")
    puliti, calcolato = [], 0.0
    for r in righe:
        nome = str(r.get("name", ""))[:120]
        qty = int(r.get("qty", 0))
        prezzo = float(r.get("price", -1))
        if not nome or not 1 <= qty <= 99 or not 0 <= prezzo <= 5000:
            raise ValueError("riga non valida")
        puliti.append({"name": nome, "qty": qty, "price": round(prezzo, 2)})
        calcolato += qty * prezzo
    dichiarato = round(float(o.get("total", -1)), 2)
    calcolato = round(calcolato, 2)
    anomalia = None if abs(dichiarato - calcolato) < 0.01 else f"totale dichiarato {dichiarato:.2f} ≠ calcolato {calcolato:.2f}"
    return o["id"], str(o.get("ts", ""))[:40], puliti, calcolato, anomalia


def on_message(client, userdata, msg):
    try:
        oid, creato, items, totale, anomalia = valida(msg.payload)
    except Exception as e:  # messaggio spazzatura: ignora
        print(f"[mqtt] scartato: {e}")
        return
    with db_lock:
        c = db()
        # INSERT OR IGNORE: l'invio ripetuto dello stesso ordine non crea doppioni
        cur = c.execute(
            "INSERT OR IGNORE INTO ordini (id, ricevuto, creato, items, totale, anomalia) VALUES (?,?,?,?,?,?)",
            (oid, datetime.now().isoformat(timespec="seconds"), creato, json.dumps(items, ensure_ascii=False), totale, anomalia),
        )
        c.commit()
        c.close()
    if cur.rowcount:
        print(f"[mqtt] nuovo ordine {oid}  €{totale:.2f}")


def avvia_mqtt():
    # Sessione persistente + QoS 1: se il server è spento il broker prova a tenere
    # in coda gli ordini (best effort: un broker pubblico non garantisce nulla).
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="cd-gestionale-" + re.sub(r"\W", "", ORDER_TOPIC)[-16:],
        clean_session=False,
    )
    client.on_connect = lambda c, u, f, rc, p=None: c.subscribe(ORDER_TOPIC, qos=1)
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=2, max_delay=60)
    client.connect_async(BROKER_HOST, BROKER_PORT, keepalive=30)
    client.loop_start()


# ---------- WEB ----------
app = Flask(__name__)


@app.before_request
def auth():
    if request.path == "/healthz":  # controllo di salute di Render, nessun dato
        return "ok"
    a = request.authorization
    ok = a and secrets.compare_digest(a.username or "", ADMIN_USER) and secrets.compare_digest(a.password or "", ADMIN_PASSWORD)
    if not ok:
        return Response("Accesso riservato", 401, {"WWW-Authenticate": 'Basic realm="Cloud District"'})


PAGINA = """<!doctype html><html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="10">
<title>Ordini · Cloud District</title>
<style>
:root{--pk:#ff4fc3;--cy:#19e6ff;--bg:#070714;--mut:#9aa7c0}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#eaf6ff;font:14px/1.5 system-ui,sans-serif;padding:20px;max-width:900px;margin:auto}
h1{font-size:20px;letter-spacing:2px;text-transform:uppercase;margin:0 0 4px}h1 b{color:var(--pk)}
.sub{color:var(--mut);font-size:12px;margin-bottom:16px}
form.f{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:18px}
input,select,button{font:inherit;padding:9px 12px;border-radius:9px;border:1px solid #2a3158;background:#101230;color:#fff}
button{cursor:pointer}button.p{background:linear-gradient(135deg,var(--pk),#b23cff);border:0;font-weight:700}
.o{border:1px solid #2a3158;border-radius:14px;padding:16px;margin-bottom:12px;background:#0e1030}
.o.pronto{border-color:#2ed573}.o.ritirato,.o.annullato{opacity:.55}
.top{display:flex;justify-content:space-between;gap:10px;align-items:baseline;flex-wrap:wrap}
.id{font:800 22px monospace;color:var(--cy)}.tot{font:800 20px system-ui}
.st{font-size:11px;letter-spacing:1px;text-transform:uppercase;color:var(--mut)}
ul{margin:10px 0;padding:0;list-style:none}li{display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px dashed #2a3158}
.warn{color:#ffb347;font-size:12px}.az{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}
</style></head><body>
<h1>Cloud <b>District</b> · Ordini</h1>
<div class="sub">{{ n_nuovi }} da preparare · aggiornamento automatico ogni 10 s · broker {{ broker }}</div>
<form class="f" method="get">
  <input name="q" value="{{ q }}" placeholder="Cerca numero ordine…">
  <select name="stato"><option value="">Tutti gli stati</option>
  {% for s in stati %}<option {{ 'selected' if s==stato }}>{{ s }}</option>{% endfor %}</select>
  <button class="p">Filtra</button>
</form>
{% for o in ordini %}
<div class="o {{ o.stato.split()[0] }}">
  <div class="top"><span class="id">{{ o.id }}</span><span class="tot">{{ '%.2f'|format(o.totale) }} €</span></div>
  <div class="st">{{ o.stato }} · ricevuto {{ o.ricevuto.replace('T',' ') }}</div>
  <ul>{% for i in o.righe %}<li><span>{{ i.qty }} × {{ i.name }}</span><span>{{ '%.2f'|format(i.qty*i.price) }} €</span></li>{% endfor %}</ul>
  {% if o.anomalia %}<div class="warn">⚠ {{ o.anomalia }} (importo ricalcolato dal server)</div>{% endif %}
  <form class="az" method="post" action="{{ url_for('stato', oid=o.id) }}">
    {% for s in stati if s != o.stato %}<button name="stato" value="{{ s }}">{{ s }}</button>{% endfor %}
  </form>
</div>
{% else %}<p class="sub">Nessun ordine{{ ' per questo filtro' if q or stato }}.</p>{% endfor %}
</body></html>"""


@app.get("/")
def home():
    q = request.args.get("q", "").strip().upper()
    stato_f = request.args.get("stato", "")
    sql, args = "SELECT * FROM ordini WHERE 1=1", []
    if q:
        sql += " AND id LIKE ?"
        args.append(f"%{q}%")
    if stato_f in STATI:
        sql += " AND stato = ?"
        args.append(stato_f)
    sql += " ORDER BY ricevuto DESC LIMIT 200"
    c = db()
    rows = c.execute(sql, args).fetchall()
    n_nuovi = c.execute("SELECT COUNT(*) FROM ordini WHERE stato='da preparare'").fetchone()[0]
    c.close()
    ordini = [{**dict(r), "righe": json.loads(r["items"])} for r in rows]
    return render_template_string(PAGINA, ordini=ordini, q=q, stato=stato_f, stati=STATI, n_nuovi=n_nuovi, broker=f"{BROKER_HOST}:{BROKER_PORT}")


@app.post("/ordine/<oid>/stato")
def stato(oid):
    nuovo = request.form.get("stato")
    if nuovo in STATI and ID_RE.match(oid):
        with db_lock:
            c = db()
            c.execute("UPDATE ordini SET stato=? WHERE id=?", (nuovo, oid))
            c.commit()
            c.close()
    return redirect(url_for("home"))


# Con gunicorn il modulo viene importato: la sottoscrizione parte qui (START_MQTT=0 per i test).
if os.getenv("START_MQTT", "1") == "1":
    avvia_mqtt()

if __name__ == "__main__":
    print(f"[ok] interfaccia su http://{HOST}:{PORT}  (utente: {ADMIN_USER}) · topic: {ORDER_TOPIC}")
    app.run(host=HOST, port=PORT, debug=False)
