-- ============================================================
-- 仓库管理系统（WMS）数据库结构脚本
-- 数据库：MySQL 8.0  字符集：utf8mb4
-- 说明：01_schema.sql 只负责建库建表、约束、触发器与视图
-- ============================================================

DROP DATABASE IF EXISTS wms;
CREATE DATABASE wms DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
USE wms;

-- ---------- 1. 用户表 ----------
CREATE TABLE users (
    user_id    INT AUTO_INCREMENT PRIMARY KEY COMMENT '用户编号',
    username   VARCHAR(30)  NOT NULL UNIQUE    COMMENT '登录账号',
    password   CHAR(64)     NOT NULL           COMMENT 'SHA256 加密后的口令',
    real_name  VARCHAR(20)  NOT NULL           COMMENT '真实姓名',
    role       VARCHAR(10)  NOT NULL DEFAULT 'viewer' COMMENT '角色：admin/keeper/viewer',
    created_at DATETIME     DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    CONSTRAINT chk_role CHECK (role IN ('admin','keeper','viewer'))
) ENGINE=InnoDB COMMENT='系统用户表';

-- ---------- 2. 仓库表 ----------
CREATE TABLE warehouse (
    wh_id     CHAR(3)      PRIMARY KEY           COMMENT '仓库编号，如 W01',
    wh_name   VARCHAR(40)  NOT NULL              COMMENT '仓库名称',
    location  VARCHAR(60)  NOT NULL              COMMENT '所在位置',
    area      DECIMAL(8,2) NOT NULL DEFAULT 0    COMMENT '面积（平方米）',
    manager   VARCHAR(20)                        COMMENT '仓库负责人',
    status    VARCHAR(10)  NOT NULL DEFAULT '启用' COMMENT '状态：启用/停用',
    CONSTRAINT chk_area CHECK (area >= 0)
) ENGINE=InnoDB COMMENT='仓库信息表';

-- ---------- 3. 供应商表 ----------
CREATE TABLE supplier (
    sup_id    CHAR(4)      PRIMARY KEY           COMMENT '供应商编号，如 S001',
    sup_name  VARCHAR(50)  NOT NULL UNIQUE       COMMENT '供应商名称',
    contact   VARCHAR(20)                        COMMENT '联系人',
    phone     VARCHAR(20)                        COMMENT '联系电话',
    addr      VARCHAR(80)                        COMMENT '地址',
    rating    CHAR(1)      DEFAULT 'B'           COMMENT '评级：A/B/C',
    CONSTRAINT chk_rating CHECK (rating IN ('A','B','C'))
) ENGINE=InnoDB COMMENT='供应商表';

-- ---------- 4. 货物（物料）表 ----------
CREATE TABLE goods (
    goods_id     CHAR(6)      PRIMARY KEY        COMMENT '货物编号，如 G0001',
    goods_name   VARCHAR(50)  NOT NULL           COMMENT '货物名称',
    category     VARCHAR(20)  NOT NULL           COMMENT '类别：家电/日化/食品/数码/百货',
    spec         VARCHAR(40)                     COMMENT '规格型号',
    unit         VARCHAR(6)   NOT NULL DEFAULT '件' COMMENT '计量单位',
    price        DECIMAL(10,2) NOT NULL DEFAULT 0 COMMENT '单价（元）',
    safety_stock INT          NOT NULL DEFAULT 0 COMMENT '安全库存（低于此值预警）',
    CONSTRAINT chk_price CHECK (price >= 0),
    CONSTRAINT chk_safe  CHECK (safety_stock >= 0)
) ENGINE=InnoDB COMMENT='货物基础信息表';

-- ---------- 5. 入库单表 ----------
CREATE TABLE inbound (
    in_id     CHAR(12)   PRIMARY KEY             COMMENT '入库单号，如 RK2026120101',
    goods_id  CHAR(6)    NOT NULL                COMMENT '货物编号',
    wh_id     CHAR(3)    NOT NULL                COMMENT '入哪个仓库',
    sup_id    CHAR(4)    NOT NULL                COMMENT '供应商编号',
    qty       INT        NOT NULL                COMMENT '入库数量',
    in_date   DATE       NOT NULL                COMMENT '入库日期',
    operator  VARCHAR(20)                        COMMENT '经办人',
    remark    VARCHAR(100)                       COMMENT '备注',
    CONSTRAINT fk_in_goods FOREIGN KEY (goods_id) REFERENCES goods(goods_id),
    CONSTRAINT fk_in_wh    FOREIGN KEY (wh_id)    REFERENCES warehouse(wh_id),
    CONSTRAINT fk_in_sup   FOREIGN KEY (sup_id)   REFERENCES supplier(sup_id),
    CONSTRAINT chk_in_qty  CHECK (qty > 0)
) ENGINE=InnoDB COMMENT='入库单表';

-- ---------- 6. 出库单表 ----------
CREATE TABLE outbound (
    out_id   CHAR(12)   PRIMARY KEY              COMMENT '出库单号，如 CK2026120101',
    goods_id CHAR(6)    NOT NULL                 COMMENT '货物编号',
    wh_id    CHAR(3)    NOT NULL                 COMMENT '出哪个仓库',
    qty      INT        NOT NULL                 COMMENT '出库数量',
    out_date DATE       NOT NULL                 COMMENT '出库日期',
    receiver VARCHAR(40)                         COMMENT '领用部门或客户',
    operator VARCHAR(20)                         COMMENT '经办人',
    remark   VARCHAR(100)                        COMMENT '备注',
    CONSTRAINT fk_out_goods FOREIGN KEY (goods_id) REFERENCES goods(goods_id),
    CONSTRAINT fk_out_wh    FOREIGN KEY (wh_id)    REFERENCES warehouse(wh_id),
    CONSTRAINT chk_out_qty  CHECK (qty > 0)
) ENGINE=InnoDB COMMENT='出库单表';

-- ---------- 7. 库存表 ----------
-- 库存不由人工直接录入，由入库单、出库单的触发器自动维护
CREATE TABLE inventory (
    inv_id      INT AUTO_INCREMENT PRIMARY KEY   COMMENT '库存记录编号',
    goods_id    CHAR(6)  NOT NULL                COMMENT '货物编号',
    wh_id       CHAR(3)  NOT NULL                COMMENT '仓库编号',
    qty         INT      NOT NULL DEFAULT 0      COMMENT '当前库存数量',
    last_update DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '最近变动时间',
    UNIQUE KEY uk_goods_wh (goods_id, wh_id),
    CONSTRAINT fk_inv_goods FOREIGN KEY (goods_id) REFERENCES goods(goods_id),
    CONSTRAINT fk_inv_wh    FOREIGN KEY (wh_id)    REFERENCES warehouse(wh_id),
    CONSTRAINT chk_inv_qty  CHECK (qty >= 0)
) ENGINE=InnoDB COMMENT='库存表';

-- ============================================================
-- 触发器：保证库存表与出入库单据始终一致
-- ============================================================

DELIMITER $$

-- 出库前校验库存，不足直接拒绝（SQLSTATE 45000 会被应用层捕获）
CREATE TRIGGER trg_out_check BEFORE INSERT ON outbound
FOR EACH ROW
BEGIN
    DECLARE v_qty INT;
    SELECT qty INTO v_qty FROM inventory
     WHERE goods_id = NEW.goods_id AND wh_id = NEW.wh_id;
    IF v_qty IS NULL OR v_qty < NEW.qty THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '库存不足，出库被拒绝';
    END IF;
END$$

-- 入库单新增，库存增加
CREATE TRIGGER trg_in_after_insert AFTER INSERT ON inbound
FOR EACH ROW
BEGIN
    INSERT INTO inventory (goods_id, wh_id, qty, last_update)
    VALUES (NEW.goods_id, NEW.wh_id, NEW.qty, NOW())
    ON DUPLICATE KEY UPDATE qty = qty + NEW.qty, last_update = NOW();
END$$

-- 入库单删除，库存回退
CREATE TRIGGER trg_in_after_delete AFTER DELETE ON inbound
FOR EACH ROW
BEGIN
    UPDATE inventory SET qty = GREATEST(qty - OLD.qty, 0), last_update = NOW()
     WHERE goods_id = OLD.goods_id AND wh_id = OLD.wh_id;
END$$

-- 入库单改数量，库存按差额调整
CREATE TRIGGER trg_in_after_update AFTER UPDATE ON inbound
FOR EACH ROW
BEGIN
    UPDATE inventory SET qty = GREATEST(qty - OLD.qty + NEW.qty, 0), last_update = NOW()
     WHERE goods_id = OLD.goods_id AND wh_id = OLD.wh_id;
END$$

-- 出库单新增，库存减少
CREATE TRIGGER trg_out_after_insert AFTER INSERT ON outbound
FOR EACH ROW
BEGIN
    UPDATE inventory SET qty = qty - NEW.qty, last_update = NOW()
     WHERE goods_id = NEW.goods_id AND wh_id = NEW.wh_id;
END$$

-- 出库单删除，库存回退
CREATE TRIGGER trg_out_after_delete AFTER DELETE ON outbound
FOR EACH ROW
BEGIN
    UPDATE inventory SET qty = qty + OLD.qty, last_update = NOW()
     WHERE goods_id = OLD.goods_id AND wh_id = OLD.wh_id;
END$$

DELIMITER ;

-- ============================================================
-- 视图：库存明细（带货物名称、仓库名称）与低库存预警
-- ============================================================
CREATE VIEW v_stock AS
SELECT i.inv_id, g.goods_id, g.goods_name, g.category, g.unit,
       g.safety_stock, w.wh_id, w.wh_name, i.qty,
       (i.qty * g.price) AS amount, i.last_update
  FROM inventory i
  JOIN goods     g ON g.goods_id = i.goods_id
  JOIN warehouse w ON w.wh_id    = i.wh_id;

CREATE VIEW v_stock_warn AS
SELECT * FROM v_stock WHERE qty < safety_stock;
