"""
仓库管理系统（WMS） Web 应用
技术栈：Python 3 + Streamlit + pymysql + MySQL 8.0
运行方式：streamlit run app.py
说明：本地开发连接本机 MySQL；部署到 Streamlit Cloud 时连接 TiDB Cloud，
      账号密码写在 .streamlit/secrets.toml 里，代码中用 st.secrets 读取。
"""

import hashlib
import os
from datetime import date

import pandas as pd
import pymysql
import streamlit as st

st.set_page_config(page_title="仓库管理系统", page_icon="📦", layout="wide")


# ----------------------------------------------------------------------
# 一、数据库连接
# ----------------------------------------------------------------------
def db_config():
    """优先读 secrets，其次读环境变量，最后回落到本地默认值。"""
    cfg = {"host": "127.0.0.1", "port": 3306, "user": "root", "password": "", "db": "wms"}
    try:
        if "mysql" in st.secrets:
            cfg.update(dict(st.secrets["mysql"]))
    except Exception:
        pass
    cfg["host"] = os.getenv("WMS_HOST", cfg["host"])
    cfg["port"] = int(os.getenv("WMS_PORT", cfg["port"]))
    cfg["user"] = os.getenv("WMS_USER", cfg["user"])
    cfg["password"] = os.getenv("WMS_PASSWORD", cfg["password"])
    return cfg


def get_conn():
    c = db_config()
    return pymysql.connect(host=c["host"], port=c["port"], user=c["user"],
                           password=c["password"], database=c["db"],
                           charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor)


def query(sql, args=None):
    """查询，返回 DataFrame。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args or ())
            rows = cur.fetchall()
        return pd.DataFrame(rows)
    finally:
        conn.close()


def execute(sql, args=None):
    """增删改，返回影响行数；出错时把数据库的报错原文抛给界面显示。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            n = cur.execute(sql, args or ())
        conn.commit()
        return n
    finally:
        conn.close()


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------
# 二、登录与权限
# ----------------------------------------------------------------------
ROLE_CN = {"admin": "系统管理员", "keeper": "仓库管理员", "viewer": "查询员"}
# 每个角色能看到的菜单
MENUS = {
    "admin":  ["数据概览", "仓库管理", "货物管理", "供应商管理", "入库业务", "出库业务", "库存查询", "统计分析"],
    "keeper": ["数据概览", "货物管理", "入库业务", "出库业务", "库存查询", "统计分析"],
    "viewer": ["数据概览", "库存查询", "统计分析"],
}


def login_box():
    st.title("📦 仓库管理系统")
    st.caption("物流管理专业课程设计 · MySQL + Streamlit")
    with st.form("login"):
        u = st.text_input("账号")
        p = st.text_input("密码", type="password")
        ok = st.form_submit_button("登录", type="primary")
    if ok:
        if not u or not p:
            st.warning("账号和密码都要填。")
            return
        df = query("SELECT * FROM users WHERE username=%s AND password=%s", (u, sha256(p)))
        if df.empty:
            st.error("账号或密码不对，再试一次。测试账号：admin / admin123")
        else:
            row = df.iloc[0]
            st.session_state["user"] = {"id": row["user_id"], "name": row["real_name"],
                                        "role": row["role"], "account": row["username"]}
            st.rerun()


# ----------------------------------------------------------------------
# 三、公共小工具
# ----------------------------------------------------------------------
def next_no(prefix: str, table: str, col: str) -> str:
    """生成单据号：前缀 + 年月日 + 两位流水号，如 RK2026123001。"""
    head = prefix + date.today().strftime("%Y%m%d")
    df = query(f"SELECT {col} AS no FROM {table} WHERE {col} LIKE %s ORDER BY {col} DESC LIMIT 1", (head + "%",))
    if df.empty:
        return head + "01"
    last = int(df.iloc[0]["no"][-2:])
    return head + f"{last + 1:02d}"


def show_table(df, height=320):
    if df.empty:
        st.info("没有符合条件的记录。")
        return
    st.dataframe(df, width="stretch", height=height, hide_index=True)


def pick(options: dict, label: str, key: str):
    """下拉选择，返回选中的键。options 形如 {'W01': '郑州中心仓'}。"""
    return st.selectbox(label, list(options.keys()), format_func=lambda k: f"{k} {options[k]}", key=key)


def export_btn(df, filename, label="导出为 CSV"):
    if df.empty:
        return
    st.download_button(label, df.to_csv(index=False).encode("utf-8-sig"),
                       file_name=filename, mime="text/csv")


def flash(msg):
    """先暂存提示，页面刷新（st.rerun）之后再显示出来。"""
    st.session_state["_flash"] = msg


def show_flash():
    msg = st.session_state.pop("_flash", None)
    if msg:
        st.success(msg)


# ----------------------------------------------------------------------
# 四、各功能页面
# ----------------------------------------------------------------------
def page_overview():
    st.header("数据概览")
    k1, k2, k3, k4 = st.columns(4)
    total_goods = query("SELECT COUNT(*) AS n FROM goods").iloc[0]["n"]
    total_wh = query("SELECT COUNT(*) AS n FROM warehouse WHERE status='启用'").iloc[0]["n"]
    stock = query("SELECT IFNULL(SUM(qty),0) AS q, IFNULL(SUM(qty*price),0) AS m FROM v_stock").iloc[0]
    warn = query("SELECT COUNT(*) AS n FROM v_stock_warn").iloc[0]["n"]
    k1.metric("在管货物品种", f"{total_goods}")
    k2.metric("启用仓库", f"{total_wh}")
    k3.metric("库存总量", f"{int(stock['q'])}")
    k4.metric("低于安全库存", f"{warn} 项", delta=f"库存金额 {stock['m']:.0f} 元", delta_color="off")

    st.subheader("各仓库库存金额")
    df = query("""SELECT w.wh_name AS 仓库, SUM(i.qty*g.price) AS 库存金额
                    FROM inventory i JOIN goods g ON g.goods_id=i.goods_id
                    JOIN warehouse w ON w.wh_id=i.wh_id
                   GROUP BY w.wh_id, w.wh_name ORDER BY 2 DESC""")
    if not df.empty:
        st.bar_chart(df.set_index("仓库")["库存金额"])

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("近两月出入库量")
        df2 = query("""SELECT DATE_FORMAT(in_date,'%Y-%m') AS 月份, SUM(qty) AS 数量 FROM inbound GROUP BY 1
                       UNION ALL
                       SELECT DATE_FORMAT(out_date,'%Y-%m'), SUM(qty) FROM outbound GROUP BY 1""")
        if not df2.empty:
            pv = df2.groupby("月份").sum()
            st.bar_chart(pv)
    with c2:
        st.subheader("库存品类占比")
        df3 = query("""SELECT g.category AS 类别, SUM(i.qty*g.price) AS 金额 FROM inventory i
                       JOIN goods g ON g.goods_id=i.goods_id GROUP BY g.category""")
        if not df3.empty:
            st.bar_chart(df3.set_index("类别")["金额"])

    st.subheader("库存预警（低于安全库存）")
    show_table(query("""SELECT goods_id AS 货物编号, goods_name AS 名称, wh_name AS 仓库,
                               qty AS 库存, safety_stock AS 安全库存 FROM v_stock_warn"""))


def page_warehouse():
    st.header("仓库管理")
    tab1, tab2, tab3 = st.tabs(["查询", "新增 / 修改", "删除"])
    with tab1:
        kw = st.text_input("按仓库名称或位置查", key="wh_kw")
        df = query("""SELECT wh_id AS 编号, wh_name AS 仓库名称, location AS 位置,
                             area AS 面积, manager AS 负责人, status AS 状态 FROM warehouse
                      WHERE wh_name LIKE %s OR location LIKE %s ORDER BY wh_id""",
                   (f"%{kw}%", f"%{kw}%"))
        show_table(df)
        export_btn(df, "仓库清单.csv")
    with tab2:
        df = query("SELECT wh_id, wh_name FROM warehouse")
        opt = dict(zip(df["wh_id"], df["wh_name"]))
        mode = st.radio("操作", ["新增", "修改"], horizontal=True, key="wh_mode")
        with st.form("wh_form"):
            if mode == "修改":
                wid = pick(opt, "选择仓库", "wh_pick")
                old = query("SELECT * FROM warehouse WHERE wh_id=%s", (wid,)).iloc[0]
            else:
                wid = st.text_input("仓库编号（3 位，如 W05）", max_chars=3)
                old = {"wh_name": "", "location": "", "area": 0.0, "manager": "", "status": "启用"}
            name = st.text_input("仓库名称", value=old["wh_name"])
            loc = st.text_input("位置", value=old["location"])
            area = st.number_input("面积（平方米）", value=float(old["area"]), min_value=0.0, step=100.0)
            mgr = st.text_input("负责人", value=old["manager"] or "")
            status = st.selectbox("状态", ["启用", "停用"], index=0 if old["status"] == "启用" else 1)
            if st.form_submit_button("保存", type="primary"):
                try:
                    if mode == "新增":
                        execute("INSERT INTO warehouse VALUES (%s,%s,%s,%s,%s,%s)",
                                (wid, name, loc, area, mgr, status))
                        flash(f"仓库 {name} 已新增。")
                    else:
                        execute("""UPDATE warehouse SET wh_name=%s, location=%s, area=%s,
                                   manager=%s, status=%s WHERE wh_id=%s""",
                                (name, loc, area, mgr, status, wid))
                        flash("修改已保存。")
                    st.rerun()
                except Exception as e:
                    st.error(f"保存失败：{e}")
    with tab3:
        df = query("SELECT wh_id, wh_name FROM warehouse")
        opt = dict(zip(df["wh_id"], df["wh_name"]))
        wid = pick(opt, "要删除的仓库", "wh_del")
        used = query("SELECT COUNT(*) AS n FROM inventory WHERE wh_id=%s AND qty>0", (wid,)).iloc[0]["n"]
        confirm = st.checkbox("我确认要删除这个仓库")
        if st.button("删除", type="secondary"):
            if not confirm:
                st.warning("先勾选确认。")
            elif used:
                st.error(f"这个仓库还有 {used} 条库存，不能删。请先把货调走。")
            else:
                try:
                    execute("DELETE FROM warehouse WHERE wh_id=%s", (wid,))
                    flash("已删除。")
                    st.rerun()
                except Exception as e:
                    st.error(f"删除失败：{e}")


def page_goods():
    st.header("货物管理")
    tab1, tab2, tab3 = st.tabs(["查询", "新增 / 修改", "删除"])
    with tab1:
        c1, c2, c3 = st.columns(3)
        kw = c1.text_input("名称 / 编号关键字", key="g_kw")
        cats = ["全部"] + query("SELECT DISTINCT category FROM goods ORDER BY 1")["category"].tolist()
        cat = c2.selectbox("类别", cats, key="g_cat")
        low = c3.checkbox("只看低于安全库存的品种", key="g_low")
        sql = """SELECT goods_id AS 编号, goods_name AS 名称, category AS 类别, spec AS 规格,
                        unit AS 单位, price AS 单价, safety_stock AS 安全库存,
                        IFNULL((SELECT SUM(qty) FROM inventory WHERE goods_id=g.goods_id),0) AS 总库存
                   FROM goods g WHERE (goods_name LIKE %s OR goods_id LIKE %s)"""
        args = [f"%{kw}%", f"%{kw}%"]
        if cat != "全部":
            sql += " AND category=%s"
            args.append(cat)
        if low:
            sql += " AND (SELECT IFNULL(SUM(qty),0) FROM inventory WHERE goods_id=g.goods_id) < safety_stock"
        df = query(sql + " ORDER BY goods_id", tuple(args))
        show_table(df, 380)
        export_btn(df, "货物清单.csv")
    with tab2:
        df = query("SELECT goods_id, goods_name FROM goods")
        opt = dict(zip(df["goods_id"], df["goods_name"]))
        mode = st.radio("操作", ["新增", "修改"], horizontal=True, key="g_mode")
        with st.form("g_form"):
            if mode == "修改":
                gid = pick(opt, "选择货物", "g_pick")
                old = query("SELECT * FROM goods WHERE goods_id=%s", (gid,)).iloc[0]
            else:
                gid = st.text_input("货物编号（6 位，如 G0016）", max_chars=6)
                old = {"goods_name": "", "category": "家电", "spec": "", "unit": "件",
                       "price": 0.0, "safety_stock": 0}
            name = st.text_input("货物名称", value=old["goods_name"])
            cat = st.text_input("类别", value=old["category"])
            spec = st.text_input("规格型号", value=old["spec"] or "")
            unit = st.text_input("单位", value=old["unit"])
            price = st.number_input("单价", value=float(old["price"]), min_value=0.0, step=1.0)
            safe = st.number_input("安全库存", value=int(old["safety_stock"]), min_value=0, step=10)
            if st.form_submit_button("保存", type="primary"):
                try:
                    if mode == "新增":
                        execute("INSERT INTO goods VALUES (%s,%s,%s,%s,%s,%s,%s)",
                                (gid, name, cat, spec, unit, price, safe))
                        flash("货物已新增。")
                    else:
                        execute("""UPDATE goods SET goods_name=%s, category=%s, spec=%s, unit=%s,
                                   price=%s, safety_stock=%s WHERE goods_id=%s""",
                                (name, cat, spec, unit, price, safe, gid))
                        flash("修改已保存。")
                    st.rerun()
                except Exception as e:
                    st.error(f"保存失败：{e}")
    with tab3:
        df = query("SELECT goods_id, goods_name FROM goods")
        opt = dict(zip(df["goods_id"], df["goods_name"]))
        gid = pick(opt, "要删除的货物", "g_del")
        used = query("SELECT COUNT(*) AS n FROM inventory WHERE goods_id=%s", (gid,)).iloc[0]["n"]
        confirm = st.checkbox("我确认要删除这个货物")
        if st.button("删除", key="g_del_btn"):
            if not confirm:
                st.warning("先勾选确认。")
            elif used:
                st.error("这条货物已经有出入库记录，直接删会破坏历史数据，建议改成停用或新建替代编号。")
            else:
                try:
                    execute("DELETE FROM goods WHERE goods_id=%s", (gid,))
                    flash("已删除。")
                    st.rerun()
                except Exception as e:
                    st.error(f"删除失败：{e}")


def page_supplier():
    st.header("供应商管理")
    tab1, tab2 = st.tabs(["查询", "新增 / 修改"])
    with tab1:
        kw = st.text_input("按名称或联系人查", key="s_kw")
        df = query("""SELECT sup_id AS 编号, sup_name AS 名称, contact AS 联系人,
                             phone AS 电话, addr AS 地址, rating AS 评级 FROM supplier
                      WHERE sup_name LIKE %s OR contact LIKE %s ORDER BY sup_id""",
                   (f"%{kw}%", f"%{kw}%"))
        show_table(df)
        export_btn(df, "供应商清单.csv")
    with tab2:
        df = query("SELECT sup_id, sup_name FROM supplier")
        opt = dict(zip(df["sup_id"], df["sup_name"]))
        mode = st.radio("操作", ["新增", "修改"], horizontal=True, key="s_mode")
        with st.form("s_form"):
            if mode == "修改":
                sid = pick(opt, "选择供应商", "s_pick")
                old = query("SELECT * FROM supplier WHERE sup_id=%s", (sid,)).iloc[0]
            else:
                sid = st.text_input("供应商编号（4 位，如 S007）", max_chars=4)
                old = {"sup_name": "", "contact": "", "phone": "", "addr": "", "rating": "B"}
            name = st.text_input("名称", value=old["sup_name"])
            contact = st.text_input("联系人", value=old["contact"] or "")
            phone = st.text_input("电话", value=old["phone"] or "")
            addr = st.text_input("地址", value=old["addr"] or "")
            rating = st.selectbox("评级", ["A", "B", "C"], index=["A", "B", "C"].index(old["rating"]))
            if st.form_submit_button("保存", type="primary"):
                try:
                    if mode == "新增":
                        execute("INSERT INTO supplier VALUES (%s,%s,%s,%s,%s,%s)",
                                (sid, name, contact, phone, addr, rating))
                        flash("供应商已新增。")
                    else:
                        execute("""UPDATE supplier SET sup_name=%s, contact=%s, phone=%s,
                                   addr=%s, rating=%s WHERE sup_id=%s""",
                                (name, contact, phone, addr, rating, sid))
                        flash("修改已保存。")
                    st.rerun()
                except Exception as e:
                    st.error(f"保存失败：{e}")


def page_inbound():
    st.header("入库业务")
    st.caption("入库单保存后，库存由数据库触发器自动增加，不需要手工改库存表。")
    tab1, tab2 = st.tabs(["入库登记", "入库单列表"])
    with tab1:
        g = query("SELECT goods_id, goods_name FROM goods")
        w = query("SELECT wh_id, wh_name FROM warehouse WHERE status='启用'")
        s = query("SELECT sup_id, sup_name FROM supplier")
        with st.form("in_form"):
            no = st.text_input("入库单号", value=next_no("RK", "inbound", "in_id"))
            gid = st.selectbox("货物", list(g["goods_id"]),
                               format_func=lambda x: f"{x} {g.set_index('goods_id').loc[x, 'goods_name']}")
            wid = st.selectbox("仓库", list(w["wh_id"]),
                               format_func=lambda x: f"{x} {w.set_index('wh_id').loc[x, 'wh_name']}")
            sid = st.selectbox("供应商", list(s["sup_id"]),
                               format_func=lambda x: f"{x} {s.set_index('sup_id').loc[x, 'sup_name']}")
            qty = st.number_input("数量", min_value=1, value=10, step=1)
            d = st.date_input("入库日期", value=date.today())
            op = st.text_input("经办人", value=st.session_state["user"]["name"])
            rmk = st.text_input("备注", value="")
            if st.form_submit_button("提交入库", type="primary"):
                try:
                    execute("INSERT INTO inbound VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                            (no, gid, wid, sid, qty, d, op, rmk))
                    flash(f"入库成功，{gid} 增加 {qty}。")
                    st.rerun()
                except Exception as e:
                    st.error(f"入库失败：{e}")
    with tab2:
        kw = st.text_input("按单号或货物编号查", key="in_kw")
        df = query("""SELECT i.in_id AS 入库单号, i.goods_id AS 货物, g.goods_name AS 名称,
                             i.wh_id AS 仓库, i.sup_id AS 供应商, i.qty AS 数量,
                             i.in_date AS 日期, i.operator AS 经办人, i.remark AS 备注
                        FROM inbound i JOIN goods g ON g.goods_id=i.goods_id
                       WHERE i.in_id LIKE %s OR i.goods_id LIKE %s
                       ORDER BY i.in_date DESC, i.in_id DESC""", (f"%{kw}%", f"%{kw}%"))
        show_table(df, 360)
        export_btn(df, "入库单明细.csv")
        st.divider()
        no = st.text_input("要删除的入库单号", key="in_del_no")
        confirm = st.checkbox("确认删除（库存会自动回退）", key="in_del_ok")
        if st.button("删除入库单"):
            if not confirm or not no:
                st.warning("单号和勾选都要有。")
            else:
                try:
                    n = execute("DELETE FROM inbound WHERE in_id=%s", (no,))
                    if n:
                        flash(f"删除 {n} 条，库存已回退。")
                    else:
                        st.error("没找到这个单号。")
                    st.rerun()
                except Exception as e:
                    st.error(f"删除失败：{e}")


def page_outbound():
    st.header("出库业务")
    st.caption("出库前会先查库存，数量不够数据库会直接拦住。")
    tab1, tab2 = st.tabs(["出库登记", "出库单列表"])
    with tab1:
        g = query("SELECT goods_id, goods_name FROM goods")
        w = query("SELECT wh_id, wh_name FROM warehouse WHERE status='启用'")
        with st.form("out_form"):
            no = st.text_input("出库单号", value=next_no("CK", "outbound", "out_id"))
            gid = st.selectbox("货物", list(g["goods_id"]),
                               format_func=lambda x: f"{x} {g.set_index('goods_id').loc[x, 'goods_name']}")
            wid = st.selectbox("仓库", list(w["wh_id"]),
                               format_func=lambda x: f"{x} {w.set_index('wh_id').loc[x, 'wh_name']}")
            stock = query("SELECT IFNULL(qty,0) AS q FROM inventory WHERE goods_id=%s AND wh_id=%s", (gid, wid))
            st.info(f"当前库存：{int(stock.iloc[0]['q']) if not stock.empty else 0}")
            qty = st.number_input("数量", min_value=1, value=5, step=1)
            d = st.date_input("出库日期", value=date.today())
            rec = st.text_input("领用部门 / 客户")
            op = st.text_input("经办人", value=st.session_state["user"]["name"])
            rmk = st.text_input("备注", value="")
            if st.form_submit_button("提交出库", type="primary"):
                try:
                    execute("INSERT INTO outbound VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                            (no, gid, wid, qty, d, rec, op, rmk))
                    flash(f"出库成功，{gid} 减少 {qty}。")
                    st.rerun()
                except Exception as e:
                    st.error(f"出库失败：{e}")
    with tab2:
        kw = st.text_input("按单号 / 货物 / 领用单位查", key="out_kw")
        d1, d2 = st.columns(2)
        start = d1.date_input("起始日期", value=date(2026, 11, 1), key="out_d1")
        end = d2.date_input("结束日期", value=date.today(), key="out_d2")
        df = query("""SELECT o.out_id AS 出库单号, o.goods_id AS 货物, g.goods_name AS 名称,
                             o.wh_id AS 仓库, o.qty AS 数量, o.out_date AS 日期,
                             o.receiver AS 领用单位, o.operator AS 经办人
                        FROM outbound o JOIN goods g ON g.goods_id=o.goods_id
                       WHERE (o.out_id LIKE %s OR o.goods_id LIKE %s OR o.receiver LIKE %s)
                         AND o.out_date BETWEEN %s AND %s
                       ORDER BY o.out_date DESC""",
                   (f"%{kw}%", f"%{kw}%", f"%{kw}%", start, end))
        show_table(df, 360)
        export_btn(df, "出库单明细.csv")


def page_stock():
    st.header("库存查询")
    c1, c2, c3 = st.columns(3)
    kw = c1.text_input("货物名称关键字", key="st_kw")
    w = query("SELECT wh_id, wh_name FROM warehouse")
    wopt = {"全部": "全部仓库"}
    wopt.update(dict(zip(w["wh_id"], w["wh_name"])))
    wid = c2.selectbox("仓库", list(wopt.keys()), format_func=lambda x: wopt[x], key="st_wh")
    cats = ["全部"] + query("SELECT DISTINCT category FROM goods ORDER BY 1")["category"].tolist()
    cat = c3.selectbox("类别", cats, key="st_cat")
    only_warn = st.checkbox("只看低于安全库存的", key="st_warn")
    sql = """SELECT goods_id AS 货物编号, goods_name AS 名称, category AS 类别, wh_name AS 仓库,
                    qty AS 库存, safety_stock AS 安全库存, unit AS 单位,
                    ROUND(amount,2) AS 库存金额, last_update AS 最近变动
               FROM v_stock WHERE goods_name LIKE %s"""
    args = [f"%{kw}%"]
    if wid != "全部":
        sql += " AND wh_id=%s"
        args.append(wid)
    if cat != "全部":
        sql += " AND category=%s"
        args.append(cat)
    if only_warn:
        sql += " AND qty < safety_stock"
    df = query(sql + " ORDER BY qty ASC", tuple(args))
    show_table(df, 420)
    if not df.empty:
        st.caption(f"共 {len(df)} 条，库存合计 {int(df['库存'].sum())}，金额合计 {df['库存金额'].sum():,.2f} 元")
    export_btn(df, "库存查询结果.csv")


def page_stats():
    st.header("统计分析")
    st.subheader("供应商供货量排名")
    df = query("""SELECT s.sup_name AS 供应商, SUM(i.qty) AS 供货量, COUNT(*) AS 单数,
                         s.rating AS 评级
                    FROM inbound i JOIN supplier s ON s.sup_id=i.sup_id
                   GROUP BY s.sup_id, s.sup_name, s.rating ORDER BY 2 DESC""")
    show_table(df, 300)
    export_btn(df, "供应商供货统计.csv")

    st.subheader("各仓库出入库对比")
    df2 = query("""SELECT w.wh_name AS 仓库,
                          (SELECT IFNULL(SUM(qty),0) FROM inbound WHERE wh_id=w.wh_id) AS 入库,
                          (SELECT IFNULL(SUM(qty),0) FROM outbound WHERE wh_id=w.wh_id) AS 出库
                     FROM warehouse w ORDER BY w.wh_id""")
    if not df2.empty:
        st.bar_chart(df2.set_index("仓库"))

    st.subheader("库存周转提示")
    df3 = query("""SELECT g.goods_name AS 货物, g.category AS 类别,
                          SUM(o.qty) AS 累计出库, IFNULL(SUM(i.qty),0) AS 当前库存
                     FROM goods g
                     LEFT JOIN outbound o ON o.goods_id=g.goods_id
                     LEFT JOIN inventory i ON i.goods_id=g.goods_id
                    GROUP BY g.goods_id, g.goods_name, g.category
                    HAVING 累计出库 IS NULL OR 累计出库 < 50""")
    st.caption("出库量小的货物可能压库了，可以关注一下。")
    show_table(df3, 260)


# ----------------------------------------------------------------------
# 五、主流程
# ----------------------------------------------------------------------
def main():
    if "user" not in st.session_state:
        login_box()
        return

    u = st.session_state["user"]
    with st.sidebar:
        st.write(f"👤 {u['name']}（{ROLE_CN.get(u['role'], u['role'])}）")
        menu = st.radio("功能菜单", MENUS.get(u["role"], ["数据概览"]))
        st.divider()
        if st.button("退出登录"):
            st.session_state.pop("user", None)
            st.rerun()

    show_flash()
    pages = {"数据概览": page_overview, "仓库管理": page_warehouse, "货物管理": page_goods,
             "供应商管理": page_supplier, "入库业务": page_inbound, "出库业务": page_outbound,
             "库存查询": page_stock, "统计分析": page_stats}
    try:
        pages[menu]()
    except Exception as e:
        st.error(f"页面出错了：{e}")
        st.caption("常见原因：数据库没启动，或者 secrets 里的账号密码写错了。")


main()
