# -*- coding: utf-8 -*-
"""从本地 MySQL(3307) 的 wms 库导出数据，生成云端演示用的 SQLite 快照 demo.db。
表结构、视图、触发器和 MySQL 版一一对应，只是方言换了。"""
import os
import decimal
import sqlite3
import pymysql

HOST, PORT, USER, PWD, DB = "127.0.0.1", 3307, "root", "", "wms"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo.db")

DDL = """
DROP TABLE IF EXISTS users; DROP TABLE IF EXISTS warehouse; DROP TABLE IF EXISTS supplier;
DROP TABLE IF EXISTS goods; DROP TABLE IF EXISTS inbound; DROP TABLE IF EXISTS outbound;
DROP TABLE IF EXISTS inventory; DROP VIEW IF EXISTS v_stock; DROP VIEW IF EXISTS v_stock_warn;

CREATE TABLE users (
    user_id INTEGER PRIMARY KEY, username TEXT, password TEXT,
    real_name TEXT, role TEXT, created_at TEXT);
CREATE TABLE warehouse (
    wh_id TEXT PRIMARY KEY, wh_name TEXT, location TEXT,
    area REAL, manager TEXT, status TEXT);
CREATE TABLE supplier (
    sup_id TEXT PRIMARY KEY, sup_name TEXT, contact TEXT,
    phone TEXT, addr TEXT, rating TEXT);
CREATE TABLE goods (
    goods_id TEXT PRIMARY KEY, goods_name TEXT, category TEXT, spec TEXT,
    unit TEXT, price REAL, safety_stock INTEGER);
CREATE TABLE inbound (
    in_id TEXT PRIMARY KEY, goods_id TEXT, wh_id TEXT, sup_id TEXT,
    qty INTEGER, in_date TEXT, operator TEXT, remark TEXT);
CREATE TABLE outbound (
    out_id TEXT PRIMARY KEY, goods_id TEXT, wh_id TEXT,
    qty INTEGER, out_date TEXT, receiver TEXT, operator TEXT, remark TEXT);
CREATE TABLE inventory (
    inv_id INTEGER PRIMARY KEY AUTOINCREMENT, goods_id TEXT, wh_id TEXT,
    qty INTEGER, last_update TEXT, UNIQUE (goods_id, wh_id));
"""

# 视图和触发器放在数据导入之后建，否则导入出入库单时触发器会先把库存写乱
DDL_POST = """
CREATE VIEW v_stock AS
SELECT i.inv_id, g.goods_id, g.goods_name, g.category, g.unit,
       g.safety_stock, w.wh_id, w.wh_name, i.qty,
       (i.qty * g.price) AS amount, i.last_update
  FROM inventory i
  JOIN goods g ON g.goods_id = i.goods_id
  JOIN warehouse w ON w.wh_id = i.wh_id;

CREATE VIEW v_stock_warn AS SELECT * FROM v_stock WHERE qty < safety_stock;

-- 出库前校验库存（对应 MySQL 的 trg_out_check）
CREATE TRIGGER trg_out_check BEFORE INSERT ON outbound
WHEN IFNULL((SELECT qty FROM inventory
              WHERE goods_id = NEW.goods_id AND wh_id = NEW.wh_id), -1) < NEW.qty
BEGIN
    SELECT RAISE(ABORT, '库存不足，出库被拒绝');
END;

-- 入库单新增，库存增加
CREATE TRIGGER trg_in_after_insert AFTER INSERT ON inbound
BEGIN
    INSERT INTO inventory (goods_id, wh_id, qty, last_update)
    VALUES (NEW.goods_id, NEW.wh_id, NEW.qty, datetime('now', 'localtime'))
    ON CONFLICT (goods_id, wh_id)
    DO UPDATE SET qty = qty + NEW.qty, last_update = datetime('now', 'localtime');
END;

-- 入库单删除，库存回退
CREATE TRIGGER trg_in_after_delete AFTER DELETE ON inbound
BEGIN
    UPDATE inventory SET qty = MAX(qty - OLD.qty, 0), last_update = datetime('now', 'localtime')
     WHERE goods_id = OLD.goods_id AND wh_id = OLD.wh_id;
END;

-- 入库单改数量，按差额调整
CREATE TRIGGER trg_in_after_update AFTER UPDATE ON inbound
BEGIN
    UPDATE inventory SET qty = MAX(qty - OLD.qty + NEW.qty, 0), last_update = datetime('now', 'localtime')
     WHERE goods_id = OLD.goods_id AND wh_id = OLD.wh_id;
END;

-- 出库单新增，库存减少
CREATE TRIGGER trg_out_after_insert AFTER INSERT ON outbound
BEGIN
    UPDATE inventory SET qty = qty - NEW.qty, last_update = datetime('now', 'localtime')
     WHERE goods_id = NEW.goods_id AND wh_id = NEW.wh_id;
END;

-- 出库单删除，库存回退
CREATE TRIGGER trg_out_after_delete AFTER DELETE ON outbound
BEGIN
    UPDATE inventory SET qty = qty + OLD.qty, last_update = datetime('now', 'localtime')
     WHERE goods_id = OLD.goods_id AND wh_id = OLD.wh_id;
END;
"""

TABLES = [
    ("users", "user_id, username, password, real_name, role, created_at"),
    ("warehouse", "wh_id, wh_name, location, area, manager, status"),
    ("supplier", "sup_id, sup_name, contact, phone, addr, rating"),
    ("goods", "goods_id, goods_name, category, spec, unit, price, safety_stock"),
    ("inbound", "in_id, goods_id, wh_id, sup_id, qty, in_date, operator, remark"),
    ("outbound", "out_id, goods_id, wh_id, qty, out_date, receiver, operator, remark"),
    ("inventory", "inv_id, goods_id, wh_id, qty, last_update"),
]


def dump():
    conn = pymysql.connect(host=HOST, port=PORT, user=USER, password=PWD,
                           database=DB, charset="utf8mb4",
                           cursorclass=pymysql.cursors.DictCursor)
    data = {}
    try:
        with conn.cursor() as cur:
            for name, cols in TABLES:
                cur.execute(f"SELECT {cols} FROM {name}")
                data[name] = cur.fetchall()
    finally:
        conn.close()
    return data


def build(data):
    if os.path.exists(OUT):
        os.remove(OUT)
    conn = sqlite3.connect(OUT)
    try:
        conn.executescript(DDL)
        for name, cols in TABLES:
            rows = data[name]
            if not rows:
                continue
            keys = [c.strip() for c in cols.split(",")]
            sql = "INSERT INTO {} ({}) VALUES ({})".format(
                name, ", ".join(keys), ", ".join("?" * len(keys)))
            conn.executemany(sql, [[to_text(r[k]) for k in keys] for r in rows])
        conn.executescript(DDL_POST)
        conn.commit()
    finally:
        conn.close()


def to_text(v):
    if isinstance(v, decimal.Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat(sep=" ") if hasattr(v, "hour") else v.isoformat()
    if isinstance(v, float):
        return round(v, 2)
    return v


if __name__ == "__main__":
    d = dump()
    build(d)
    c = sqlite3.connect(OUT)
    for t, _ in TABLES:
        print(t, c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
    print("库存总量", c.execute("SELECT SUM(qty) FROM v_stock").fetchone()[0])
    print("预警条数", c.execute("SELECT COUNT(*) FROM v_stock_warn").fetchone()[0])
    c.close()
    print("saved:", OUT)
