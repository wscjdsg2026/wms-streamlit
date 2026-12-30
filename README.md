# 仓库管理系统（WMS）课程设计

物流管理专业课程设计作业。MySQL + Python + Streamlit 做一个小的仓库管理系统，覆盖入库、出库、库存查询、统计图表和角色权限。

在线演示：https://warehouse-demo.streamlit.app/ （账号 admin / admin123）

## 两个入口

| 文件 | 用途 | 数据库 |
| --- | --- | --- |
| `app.py` | 本地提交版，也是报告里讲的版本 | MySQL 8.0（建表、触发器、视图都在 SQL 里） |
| `app_demo.py` | 云端演示版，给 Streamlit Community Cloud 用 | `demo.db`（SQLite 快照，数据跟 MySQL 版一致） |

界面代码是同一份：`app_demo.py` 把 `app.py` 读进来执行，只把连接层换成 SQLite，再翻译 `%s` 和 `DATE_FORMAT` 两种方言。这么绕是因为免费的公网 MySQL 基本都要信用卡，TiDB Cloud 在国内又连不上，演示只好先拿快照顶上。等有条件了，把 `app.py` 连上云端 MySQL，`secrets.toml` 填好，触发器那套逻辑照跑。

## 功能

- 登录与角色菜单（admin / keeper / viewer，口令存 SHA256）
- 基础资料：仓库、货物、供应商的增删改查
- 业务处理：入库登记、出库登记（库存不足会被触发器拒绝）、单据查询与删除回退
- 库存查询：按仓库、品类、关键字、低库存预警组合筛选，可导出 CSV
- 统计分析：库存金额分布、出入库对比、品类占比、供应商供货排名

## 目录

```
app.py                  主程序（MySQL 版，单文件）
app_demo.py             云端演示入口（SQLite 快照）
demo.db                 演示数据快照（4 用户 / 4 仓库 / 6 供应商 / 15 货物 / 28 入库单 / 23 出库单 / 26 条库存）
requirements.txt        依赖清单
01_schema.sql           建库、建表、触发器、视图
02_data.sql             测试数据
make_demo_db.py         从 MySQL 导出 demo.db 的脚本（本机用，云端不需要）
.streamlit/secrets.example.toml   连云端 MySQL 时的配置示例
```

## 本地运行（MySQL 版）

```bash
pip install -r requirements.txt
mysql -u root -p < 01_schema.sql
mysql -u root -p < 02_data.sql
streamlit run app.py
```

默认连本机 3306 的 `wms` 库，root 密码为空。要改的话用环境变量 `WMS_HOST`、`WMS_PORT`、`WMS_USER`、`WMS_PASSWORD`，或者改 `db_config()` 里的默认值。

## 云端演示（SQLite 版）

```bash
streamlit run app_demo.py
```

Streamlit Cloud 新建应用时 Main file path 填 `app_demo.py`，不需要配 Secrets。

## 换回云端 MySQL

如果之后拿到可用的云端 MySQL（TiDB Cloud、学校机房都行）：

1. 把 `01_schema.sql`、`02_data.sql` 在那边跑一遍。TiDB 上要先去掉开头的 `DROP DATABASE` / `CREATE DATABASE` / `USE`，直接用建好的库。
2. Streamlit Cloud 的 Secrets 里填：

```toml
[mysql]
host = "网关地址"
port = 4000
user = "用户名.root"
password = "集群密码"
database = "wms"
```

3. Main file path 改回 `app.py`，重新部署。

## 测试账号

| 账号 | 口令 | 角色 |
| --- | --- | --- |
| admin | admin123 | 系统管理员 |
| keeper | keeper123 | 仓库管理员 |
| viewer | view123 | 查询员 |
