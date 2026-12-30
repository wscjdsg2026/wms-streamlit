# 仓库管理系统（WMS）课程设计

物流管理专业课程设计作业。用 MySQL + Python + Streamlit 做一个小的仓库管理系统，覆盖入库、出库、库存查询、统计图表和角色权限。

## 功能

- 登录与角色菜单（admin / keeper / viewer 三种角色，口令存 SHA256）
- 基础资料：仓库、货物、供应商的增删改查
- 业务处理：入库登记、出库登记（库存不足会被数据库触发器拒绝）、单据查询与删除回退
- 库存查询：按仓库、品类、关键字、低库存预警组合筛选，可导出 CSV
- 统计分析：库存金额分布、入库出库对比、品类占比、供应商供货排名

## 目录

```
app.py                  主程序（单文件）
requirements.txt        依赖清单
sql/01_schema.sql       建库、建表、触发器、视图
sql/02_data.sql         测试数据（4 用户 / 4 仓库 / 6 供应商 / 15 货物 / 28 入库单 / 23 出库单）
.streamlit/secrets.example.toml   云端连接配置示例
```

## 本地运行

```bash
pip install -r requirements.txt
mysql -u root -p < sql/01_schema.sql
mysql -u root -p < sql/02_data.sql
streamlit run app.py
```

默认连本机 3306 的 `wms` 库，root 密码为空。要改的话用环境变量 `WMS_HOST`、`WMS_PORT`、`WMS_USER`、`WMS_PASSWORD`，或者直接改 `db_config()` 里的默认值。

## 部署到 Streamlit Cloud

1. 数据库换成云端 MySQL（这里用的是 TiDB Cloud Serverless，MySQL 协议兼容）。
2. 把 `sql/01_schema.sql`、`sql/02_data.sql` 在云端执行一遍。
3. Streamlit Cloud 新建应用，指向本仓库的 `app.py`，在 Secrets 里填：

```toml
[mysql]
host = "网关地址"
port = 4000
user = "用户名.root"
password = "集群密码"
database = "wms"
```

4. Deploy，等两三分钟拿到公网地址。

## 测试账号

| 账号 | 口令 | 角色 |
| --- | --- | --- |
| admin | admin123 | 系统管理员 |
| keeper | keeper123 | 仓库管理员 |
| viewer | view123 | 查询员 |
