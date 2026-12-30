# -*- coding: utf-8 -*-
"""云端演示入口（Streamlit Community Cloud 用这个文件启动）。

数据库换成 demo.db，是一个 SQLite 快照，内容跟本地 MySQL 版一模一样（106 条业务数据）。
界面、页面函数、权限菜单全部复用 app.py，这里只做三件事：
1. 把 app.py 里的数据库连接换成本地 SQLite 文件；
2. 把 %s 占位符和 DATE_FORMAT 这类 MySQL 方言翻译成 SQLite 能认的写法；
3. 在侧边栏挂一句说明，免得看的人以为连的是云端 MySQL。
"""
import datetime
import decimal
import os
import re
import sqlite3

import streamlit as st

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "demo.db")


def _conv(args):
    """把 date / datetime / Decimal 这些 sqlite3 不认的参数转成字符串或浮点数。"""
    out = []
    for a in (args or ()):
        if isinstance(a, datetime.datetime):
            out.append(a.isoformat(sep=" "))
        elif isinstance(a, datetime.date):
            out.append(a.isoformat())
        elif isinstance(a, decimal.Decimal):
            out.append(float(a))
        else:
            out.append(a)
    return tuple(out)


def _dialect(sql):
    """只翻译用到的两种方言：%s 占位符和 DATE_FORMAT。"""
    sql = re.sub(r"DATE_FORMAT\(\s*([A-Za-z_][\w.]*)\s*,\s*'%Y-%m'\s*\)",
                 r"strftime('%Y-%m', \1)", sql)
    return sql.replace("%s", "?")


class _Cursor:
    def __init__(self, conn):
        self.cur = conn.raw.cursor()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.cur.close()
        return False

    def execute(self, sql, args=()):
        self.cur.execute(_dialect(sql), _conv(args))
        return self.cur.rowcount

    def fetchall(self):
        cols = [d[0] for d in (self.cur.description or [])]
        return [dict(zip(cols, r)) for r in self.cur.fetchall()]


class _Conn:
    """仿 pymysql 连接的最小接口：cursor / commit / close。"""

    def __init__(self):
        self.raw = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False)

    def cursor(self):
        return _Cursor(self)

    def commit(self):
        self.raw.commit()

    def close(self):
        self.raw.close()


# 读入 app.py 源码，去掉末尾那句 main()，在独立命名空间里执行
with open(os.path.join(BASE, "app.py"), encoding="utf-8") as f:
    _src = f.read()
_src = re.sub(r"\nmain\(\)\s*$", "\n", _src)
_ns = {"__name__": "app_base", "__file__": os.path.join(BASE, "app.py")}
exec(compile(_src, "app.py", "exec"), _ns)

_ns["get_conn"] = _Conn

_main = _ns["main"]
_login = _ns["login_box"]


def login_box_demo():
    _login()
    st.caption("演示数据是 SQLite 快照，页面和逻辑跟 MySQL 版一模一样。")


_ns["login_box"] = login_box_demo


def main_demo():
    st.sidebar.caption("云端演示版：数据库为 SQLite 快照（4 用户 / 15 货物 / 51 张单据）")
    _main()


main_demo()
