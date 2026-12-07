"""
backend/models.py
-----------------
全部数据模型。
- User        用户（admin / user 两种角色）
- Stock       股票基础信息（代码/名称/市场/拼音索引）
- Watchlist   用户自选股
- SystemConfig 系统键值配置
- OperationLog 操作审计日志
"""
from __future__ import annotations  # noqa: I001
import json
import logging
from werkzeug.security import check_password_hash, generate_password_hash
from .extensions import db
from .utils.timeutil import utc_now as _utcnow, now_bj_date as _now_bj_date


# ------------------------------------------------------------------ User
class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(16), nullable=False, default="user")  # user / admin
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    avatar = db.Column(db.Text, nullable=True)  # 头像数据 URL（base64），按用户持久化
    settings = db.Column(db.Text, nullable=True)  # 用户偏好 JSON（主题/字号等），按账号持久化

    def set_password(self, raw: str) -> None:
        self.password_hash = generate_password_hash(raw, method="pbkdf2:sha256")

    def verify_password(self, raw: str) -> bool:
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, raw)

    @staticmethod
    def _settings_dict(raw) -> dict:
        """把 settings 列（JSON 文本）安全解析为 dict。"""
        if not raw:
            return {}
        try:
            v = json.loads(raw)
            return v if isinstance(v, dict) else {}
        except Exception as e:
            logging.getLogger(__name__).debug("用户配置解析失败，降级为 {}: %s", e)
            return {}

    def to_public(self) -> dict:
        """对外可见字段——绝不返回 password_hash。"""
        return {
            "id": self.id,
            "username": self.username,
            "role": self.role,
            "created_at": self.created_at.isoformat() + "Z",
            "is_active": self.is_active,
            "avatar": self.avatar,
            "settings": User._settings_dict(self.settings),
        }


# ------------------------------------------------------------------ Stock
class Stock(db.Model):
    """A股基础信息表，支持拼音首字母 + 全拼搜索。"""
    __tablename__ = "stocks"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(16), unique=True, nullable=False, index=True)  # 600519
    name = db.Column(db.String(64), nullable=False, index=True)               # 贵州茅台
    market = db.Column(db.String(8), nullable=False, default="A")             # SH / SZ / A
    asset_type = db.Column(db.String(16), nullable=False, default="stock")     # stock/index/fund/etf/bond
    pinyin_initials = db.Column(db.String(32), nullable=False, default="", index=True)  # gzmt
    pinyin_full = db.Column(db.String(128), nullable=False, default="", index=True)     # guizhoumaotai
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    updated_at = db.Column(db.DateTime, default=_utcnow, onupdate=_utcnow)

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "name": self.name,
            "market": self.market,
            "asset_type": self.asset_type,
            "pinyin_initials": self.pinyin_initials,
            "pinyin_full": self.pinyin_full,
        }


# ------------------------------------------------------------------ Watchlist
class Watchlist(db.Model):
    """用户自选股。"""
    __tablename__ = "watchlist"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    stock_code = db.Column(db.String(16), nullable=False, index=True)
    note = db.Column(db.String(256), default="")
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    __table_args__ = (db.UniqueConstraint("user_id", "stock_code", name="uq_user_stock"),)


# ------------------------------------------------------------------ PriceAlert
class PriceAlert(db.Model):
    """用户自选股预警（价格 / 技术形态 / 成交量异动 / 公告触发）。"""
    __tablename__ = "price_alert"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    stock_code = db.Column(db.String(16), nullable=False, index=True)
    stock_name = db.Column(db.String(64), default="")
    alert_type = db.Column(db.String(16), nullable=False, default="price")  # price/pattern/volume/announcement
    condition = db.Column(db.String(8), nullable=False, default="above")  # above / below（price 用）
    target_price = db.Column(db.Float, nullable=False, default=0.0)
    params = db.Column(db.Text, nullable=True)  # 类型参数 JSON：pattern_name / volume_ratio / keyword 等
    active = db.Column(db.Boolean, default=True)
    triggered = db.Column(db.Boolean, default=False)
    triggered_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "stock_code": self.stock_code,
            "stock_name": self.stock_name,
            "alert_type": self.alert_type,
            "condition": self.condition,
            "target_price": self.target_price,
            "params": self.params,
            "active": self.active,
            "triggered": self.triggered,
            "triggered_at": self.triggered_at.isoformat() if self.triggered_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ------------------------------------------------------------------ SystemConfig
class SystemConfig(db.Model):
    """系统键值配置，管理员可在线编辑。"""
    __tablename__ = "system_config"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(64), unique=True, nullable=False, index=True)
    value = db.Column(db.Text, nullable=False, default="")
    description = db.Column(db.String(256), default="")
    updated_at = db.Column(db.DateTime, default=_utcnow, onupdate=_utcnow)
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "key": self.key,
            "value": self.value,
            "description": self.description,
            "updated_at": self.updated_at.isoformat() + "Z" if self.updated_at else None,
            "updated_by": self.updated_by,
        }


# ------------------------------------------------------------------ OperationLog
class OperationLog(db.Model):
    """操作审计日志。"""
    __tablename__ = "operation_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    username = db.Column(db.String(64), nullable=False)
    action = db.Column(db.String(64), nullable=False)        # create_user / delete_user / update_config ...
    target = db.Column(db.String(128), default="")
    detail = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "username": self.username,
            "action": self.action,
            "target": self.target,
            "detail": self.detail,
            "created_at": self.created_at.isoformat() + "Z",
        }


# ------------------------------------------------------------------ JunkStock
class JunkStock(db.Model):
    """用户标记的「垃圾股」列表（与自选股对称）。"""
    __tablename__ = "junk_stocks"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    stock_code = db.Column(db.String(16), nullable=False, index=True)
    note = db.Column(db.String(256), default="")
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)

    __table_args__ = (db.UniqueConstraint("user_id", "stock_code", name="uq_user_junk_stock"),)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "stock_code": self.stock_code,
            "note": self.note,
            "created_at": self.created_at.isoformat() + "Z",
        }


# ------------------------------------------------------------------ UserStockScore
class UserStockScore(db.Model):
    """用户对单只股票的自定义打分（0–100），在股票选取/自选股/垃圾股表格中展示。"""
    __tablename__ = "user_stock_scores"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    stock_code = db.Column(db.String(16), nullable=False, index=True)
    stock_name = db.Column(db.String(64), default="")
    score = db.Column(db.Integer, nullable=False, default=50)
    updated_at = db.Column(db.DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)

    __table_args__ = (db.UniqueConstraint("user_id", "stock_code", name="uq_user_stock_score"),)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "stock_code": self.stock_code,
            "stock_name": self.stock_name,
            "score": self.score,
            "updated_at": self.updated_at.isoformat() + "Z",
        }


# ------------------------------------------------------------------ ChatHistory
class ChatHistory(db.Model):
    """星辰 AI 对话历史（按用户维度，单条记录）。

    说明：会话持久化必须走后端，不能依赖浏览器 localStorage。
    components.html 运行在 srcdoc sandbox iframe 中（origin 为 null），
    既无法直接回读父窗口 localStorage，也无法把数据回传给 Python（该构建
    下 components.html 返回 DeltaGenerator 而非组件值，且不支持 key= 参数）。
    故对话历史以 JSON 文本存数据库，按 user_id 唯一。
    """
    __tablename__ = "chat_history"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True, index=True
    )
    messages = db.Column(db.Text, nullable=False, default="[]")  # JSON 数组
    updated_at = db.Column(db.DateTime, default=_utcnow, onupdate=_utcnow)


# ------------------------------------------------------------------ ChatConversation（星辰 AI 多会话，T-311）
class ChatConversation(db.Model):
    """星辰 AI 多会话（按用户维度，一用户多会话）。

    与 ChatHistory（旧单记录）并存：
    - 新读写走本表（/api/chat/conversations*），一用户多行；
    - 旧端点 /api/chat/history 保留原语义，供旧前端 / 降级模式向后兼容；
    - 旧单记录历史由 migrate_add_chat_conversations（或前端首次访问自愈导入）
      一次性导入本表「历史对话」，旧记录此后保留不动、只读兼容。
    """
    __tablename__ = "chat_conversations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    title = db.Column(db.String(120), nullable=False, default="新对话")
    messages = db.Column(db.Text, nullable=False, default="[]")  # JSON 数组
    updated_at = db.Column(db.DateTime, default=_utcnow, onupdate=_utcnow)


# ------------------------------------------------------------------ ForumPost（股吧帖子）
class ForumPost(db.Model):
    """股吧帖子 / 文章：用户可发表言论和文章，其他用户可查看、评论。

    可选关联某只股票（stock_code），便于按股票聚合讨论与跳转个股页。
    """
    __tablename__ = "forum_posts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    username = db.Column(db.String(64), nullable=False, default="")
    title = db.Column(db.String(200), nullable=False, default="")
    content = db.Column(db.Text, nullable=False, default="")
    stock_code = db.Column(db.String(16), default="", index=True)   # 可选：关联股票代码
    stock_name = db.Column(db.String(64), default="")
    likes = db.Column(db.Integer, nullable=False, default=0)
    views = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=_utcnow, onupdate=_utcnow)

    def to_dict(self, with_content: bool = True) -> dict:
        author = db.session.get(User, self.user_id)
        d = {
            "id": self.id,
            "user_id": self.user_id,
            "username": self.username,
            "avatar": author.avatar if (author and author.avatar) else "",
            "title": self.title,
            "stock_code": self.stock_code or "",
            "stock_name": self.stock_name or "",
            "likes": self.likes,
            "views": self.views,
            "created_at": self.created_at.isoformat() + "Z" if self.created_at else None,
        }
        if with_content:
            d["content"] = self.content
        else:
            d["excerpt"] = (self.content or "")[:80]
        return d


# ------------------------------------------------------------------ MarketAlert
class MarketAlert(db.Model):
    """市场指标异动提醒（全局告警，按用户维度记录已读状态）。

    由后端定时调度器扫描 modules.market_drivers 产出，severity ∈ info/warning/danger。
    「已读」状态不落本表，而是记在用户 settings.last_seen_market_alert，
    避免每用户一行 join 表；未读数 = created_at > 该时间戳的条数。
    """
    __tablename__ = "market_alerts"

    id = db.Column(db.Integer, primary_key=True)
    metric_key = db.Column(db.String(32), nullable=False, index=True)   # adl/adr/vix/pcr/...
    metric_name = db.Column(db.String(64), nullable=False)
    severity = db.Column(db.String(16), nullable=False, default="info")  # info/warning/danger
    message = db.Column(db.Text, nullable=False)
    value = db.Column(db.Float, nullable=True)
    threshold = db.Column(db.Float, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "metric_key": self.metric_key,
            "metric_name": self.metric_name,
            "severity": self.severity,
            "message": self.message,
            "value": self.value,
            "threshold": self.threshold,
            "created_at": self.created_at.isoformat() + "Z" if self.created_at else None,
        }


# ------------------------------------------------------------------ ResearchRun（H1+ 自驱研究记录）
class ResearchRun(db.Model):
    """研究智能体「定时自驱盯盘」的研究记录（T-213，AC-B5 可追溯）。

    由 ``backend.research_watch`` 在盯到市场异动时自动产出；``status`` 诚实透传
    research_agent 的判定（ok/partial/unavailable，绝不粉饰）。``citations_json`` /
    ``limitations_json`` 存 JSON 文本，前端可读取并点开溯源。
    """
    __tablename__ = "research_runs"

    id = db.Column(db.Integer, primary_key=True)
    trigger_metric_key = db.Column(db.String(32), nullable=True, index=True)
    trigger_metric_name = db.Column(db.String(64), nullable=True)
    trigger_severity = db.Column(db.String(16), nullable=True)
    alert_id = db.Column(db.Integer, nullable=True)
    question = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(16), nullable=False, default="unavailable")  # ok/partial/unavailable
    answer = db.Column(db.Text, nullable=False, default="")
    citations_json = db.Column(db.Text, nullable=False, default="[]")
    limitations_json = db.Column(db.Text, nullable=False, default="[]")
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False, index=True)

    @staticmethod
    def _loads(s):
        import json as _json
        try:
            return _json.loads(s or "[]")
        except Exception as e:  # noqa: BLE001 - 脏数据兜底为 []
            logging.getLogger(__name__).debug("告警记录解析失败，降级为 []: %s", e)
            return []

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "trigger_metric_key": self.trigger_metric_key,
            "trigger_metric_name": self.trigger_metric_name,
            "trigger_severity": self.trigger_severity,
            "alert_id": self.alert_id,
            "question": self.question,
            "status": self.status,
            "answer": self.answer,
            "citations": self._loads(self.citations_json),
            "limitations": self._loads(self.limitations_json),
            "created_at": self.created_at.isoformat() + "Z" if self.created_at else None,
        }


# ------------------------------------------------------------------ ForumComment（股吧评论）
class ForumComment(db.Model):
    """股吧帖子的评论。"""
    __tablename__ = "forum_comments"

    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("forum_posts.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    username = db.Column(db.String(64), nullable=False, default="")
    content = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False, index=True)

    def to_dict(self) -> dict:
        author = db.session.get(User, self.user_id)
        return {
            "id": self.id,
            "post_id": self.post_id,
            "user_id": self.user_id,
            "username": self.username,
            "avatar": author.avatar if (author and author.avatar) else "",
            "content": self.content,
            "created_at": self.created_at.isoformat() + "Z" if self.created_at else None,
        }


# ================================================================== 实盘交易 & 智能条件单
# 以下 4 个模型均按 user_id 隔离；金额单位：元（float），数量单位：股（int）。
# 与 N_模拟交易（前端本地账本）完全独立，互不影响。

class RealAccount(db.Model):
    """实盘交易账户（每用户一条；含券商配置与 live 模式开关）。

    安全护栏：live_mode 默认 False —— 未显式开启前，一切下单均走模拟账本
    （SimulatedBroker），绝不触发真实资金操作。
    """
    __tablename__ = "real_accounts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True, index=True)
    broker_type = db.Column(db.String(32), nullable=False, default="sim")  # sim / qmt / easytrader
    broker_config = db.Column(db.Text, nullable=True)   # JSON：券商连接参数
    live_mode = db.Column(db.Boolean, nullable=False, default=False)  # True=真实下单（须显式开启）
    cash = db.Column(db.Float, nullable=False, default=1000000.0)     # 模拟账本可用资金
    total_assets = db.Column(db.Float, nullable=False, default=1000000.0)
    # 风控参数
    max_order_amount = db.Column(db.Float, nullable=False, default=50000.0)   # 单笔金额上限（元）
    daily_loss_limit = db.Column(db.Float, nullable=False, default=20000.0)   # 当日亏损停手线（元）
    risk_paused_date = db.Column(db.String(10), nullable=True)                # 触发停手的日期 YYYY-MM-DD
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)

    def config_dict(self) -> dict:
        if not self.broker_config:
            return {}
        try:
            v = json.loads(self.broker_config)
            return v if isinstance(v, dict) else {}
        except Exception:
            return {}

    def to_dict(self) -> dict:
        cfg = self.config_dict()
        # 对外脱敏：密码类字段不回明文
        safe_cfg = {k: ("******" if "pass" in k.lower() or "pwd" in k.lower() else v) for k, v in cfg.items()}
        return {
            "id": self.id,
            "user_id": self.user_id,
            "broker_type": self.broker_type,
            "broker_config": safe_cfg,
            "live_mode": bool(self.live_mode),
            "cash": round(self.cash or 0.0, 2),
            "total_assets": round(self.total_assets or 0.0, 2),
            "max_order_amount": self.max_order_amount,
            "daily_loss_limit": self.daily_loss_limit,
            "risk_paused_date": self.risk_paused_date,
            "created_at": self.created_at.isoformat() + "Z" if self.created_at else None,
            "updated_at": self.updated_at.isoformat() + "Z" if self.updated_at else None,
        }


class RealPosition(db.Model):
    """实盘（或模拟账本）持仓。"""
    __tablename__ = "real_positions"
    __table_args__ = (db.UniqueConstraint("user_id", "stock_code", name="uq_realpos_user_code"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    stock_code = db.Column(db.String(16), nullable=False, index=True)
    stock_name = db.Column(db.String(64), nullable=False, default="")
    quantity = db.Column(db.Integer, nullable=False, default=0)        # 总持仓（股）
    available = db.Column(db.Integer, nullable=False, default=0)       # 可卖数量（T+1）
    locked_qty = db.Column(db.Integer, nullable=False, default=0)      # 当日买入未解禁数量（T+1）
    locked_date = db.Column(db.String(10), nullable=True)              # 锁定对应的北京日期 YYYY-MM-DD
    avg_cost = db.Column(db.Float, nullable=False, default=0.0)        # 摊薄成本
    last_price = db.Column(db.Float, nullable=False, default=0.0)      # 最近一次刷新价
    updated_at = db.Column(db.DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)

    def to_dict(self) -> dict:
        # 诚实红线：last_price 默认 0.0 仅代表「从未刷到报价」，并非真实价格 0。
        # 股价不可能为 0，故 None / 0.0 一律视为「无报价」→ 输出 null，
        # 绝不把「没刷到价」伪装成「价格 = ¥0.000 / 市值 0 / 盈亏 0」。
        lp = self.last_price
        has_quote = lp is not None and lp != 0.0
        if has_quote:
            qty = self.quantity or 0
            cost = qty * (self.avg_cost or 0.0)
            mv = round(qty * lp, 2)
            pnl = round(mv - cost, 2)
            pnl_pct = round(pnl / cost * 100, 2) if cost > 0 else None
            last_price_out: object = round(lp, 3)
            market_value_out: object = mv
            pnl_out: object = pnl
            pnl_pct_out: object = pnl_pct
        else:
            last_price_out = None
            market_value_out = None
            pnl_out = None
            pnl_pct_out = None
        # T+1：已跨日但尚未经下单解锁的持仓，展示可用 = available + locked_qty。
        # 只读计算，不回写；真正落库在下一次下单解锁时。
        available_out = self.available
        if self.locked_qty and self.locked_date and self.locked_date < _now_bj_date():
            available_out = (self.available or 0) + self.locked_qty
        return {
            "id": self.id,
            "stock_code": self.stock_code,
            "stock_name": self.stock_name,
            "quantity": self.quantity,
            "available": available_out,
            "avg_cost": round(self.avg_cost or 0.0, 3),
            "last_price": last_price_out,
            "market_value": market_value_out,
            "pnl": pnl_out,
            "pnl_pct": pnl_pct_out,
            "updated_at": self.updated_at.isoformat() + "Z" if self.updated_at else None,
        }


class RealOrder(db.Model):
    """实盘订单流水（手动下单 + 条件单触发下单统一入口）。"""
    __tablename__ = "real_orders"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    stock_code = db.Column(db.String(16), nullable=False, index=True)
    stock_name = db.Column(db.String(64), nullable=False, default="")
    side = db.Column(db.String(8), nullable=False)                     # buy / sell
    price = db.Column(db.Float, nullable=False, default=0.0)           # 委托/成交价
    quantity = db.Column(db.Integer, nullable=False, default=0)
    amount = db.Column(db.Float, nullable=False, default=0.0)          # 成交金额
    status = db.Column(db.String(16), nullable=False, default="filled")  # filled / rejected / submitted / failed
    mode = db.Column(db.String(8), nullable=False, default="sim")      # sim / live 下单时账户所处模式
    source = db.Column(db.String(16), nullable=False, default="manual")  # manual / conditional
    cond_order_id = db.Column(db.Integer, nullable=True)               # 来源条件单 id
    broker_order_id = db.Column(db.String(64), nullable=True)          # 券商侧委托编号（live 时）
    filled_qty = db.Column(db.Integer, nullable=False, default=0)      # 已回写的累计成交数量（股）
    filled_amount = db.Column(db.Float, nullable=False, default=0.0)   # 已回写的累计成交金额（元）
    broker_status = db.Column(db.String(32), nullable=True)            # 券商原始状态码/文案
    synced_at = db.Column(db.DateTime, nullable=True)                  # 最近一次券商回报同步时间
    message = db.Column(db.String(255), nullable=True)                 # 失败/风控拒绝原因
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "stock_code": self.stock_code,
            "stock_name": self.stock_name,
            "side": self.side,
            "price": round(self.price or 0.0, 3),
            "quantity": self.quantity,
            "amount": round(self.amount or 0.0, 2),
            "status": self.status,
            "mode": self.mode,
            "source": self.source,
            "cond_order_id": self.cond_order_id,
            "broker_order_id": self.broker_order_id,
            "filled_qty": self.filled_qty or 0,
            "filled_amount": round(self.filled_amount or 0.0, 2),
            "broker_status": self.broker_status,
            "synced_at": self.synced_at.isoformat() + "Z" if self.synced_at else None,
            "message": self.message,
            "created_at": self.created_at.isoformat() + "Z" if self.created_at else None,
        }


class ConditionalOrder(db.Model):
    """智能条件单。

    trigger_type：
      - margin_stock   单只股票当日融资买入额 ≥ 阈值（万元）
      - margin_market  全市场（沪+深）当日融资买入额合计 ≥ 阈值（亿元）
      - ma5_break_up   收盘/现价上穿 5 日均线（沿 MA5 上涨突破）
      - ma5_break_down 收盘/现价跌破 5 日均线（沿 MA5 下跌破位）
    trigger_params JSON 示例：
      {"threshold": 5000}      # margin_*：阈值（margin_stock 万元 / margin_market 亿元）
      {"confirm_pct": 0.5}     # ma5_*：突破幅度确认（%），0 表示只要穿越即触发
    """
    __tablename__ = "conditional_orders"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    stock_code = db.Column(db.String(16), nullable=False, index=True)  # margin_market 类型也须指定要交易的股票
    stock_name = db.Column(db.String(64), nullable=False, default="")
    trigger_type = db.Column(db.String(24), nullable=False)            # 见 docstring
    trigger_params = db.Column(db.Text, nullable=True)                 # JSON
    action = db.Column(db.String(8), nullable=False, default="buy")    # 触发后动作 buy / sell
    quantity = db.Column(db.Integer, nullable=False, default=100)      # 下单数量（股）
    status = db.Column(db.String(16), nullable=False, default="pending")  # pending / triggered / filled / failed / cancelled / expired
    active = db.Column(db.Boolean, nullable=False, default=True)
    expire_date = db.Column(db.String(10), nullable=True)              # YYYY-MM-DD 到期自动失效
    triggered_at = db.Column(db.DateTime, nullable=True)
    triggered_info = db.Column(db.String(255), nullable=True)          # 触发时快照说明
    last_checked_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False, index=True)

    def params_dict(self) -> dict:
        if not self.trigger_params:
            return {}
        try:
            v = json.loads(self.trigger_params)
            return v if isinstance(v, dict) else {}
        except Exception:
            return {}

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "stock_code": self.stock_code,
            "stock_name": self.stock_name,
            "trigger_type": self.trigger_type,
            "trigger_params": self.params_dict(),
            "action": self.action,
            "quantity": self.quantity,
            "status": self.status,
            "active": bool(self.active),
            "expire_date": self.expire_date,
            "triggered_at": self.triggered_at.isoformat() + "Z" if self.triggered_at else None,
            "triggered_info": self.triggered_info,
            "last_checked_at": self.last_checked_at.isoformat() + "Z" if self.last_checked_at else None,
            "created_at": self.created_at.isoformat() + "Z" if self.created_at else None,
        }


# ------------------------------------------------------------------ AiTimelineEvent（批次9 + 批次10）
class AiTimelineEvent(db.Model):
    """研究任务 timeline 事件持久化。

    批次9：timeline 事件写入 SQLite（Flask 重启/多 worker 不丢）
    批次10：追加 data_as_of / citation 列，支撑 LLM 引用溯源审计

    - progress_bus.report() dict event → 本表
    - GET /api/tasks/<id>/timeline 拉全量
    - Flask 启动 db.create_all() 自动建表
    """

    __tablename__ = "ai_timeline_events"

    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.String(64), nullable=False, index=True)
    stage = db.Column(db.String(32), nullable=False, default="research")
    event_type = db.Column(db.String(16), nullable=True)   # tool_start / tool_end / None
    tool_name = db.Column(db.String(64), nullable=True)    # get_market_sentiment / fund_flow / ...
    message = db.Column(db.Text, nullable=False, default="")  # _fmt 可读字符串
    event_json = db.Column(db.Text, nullable=True)         # 原始 dict event JSON
    idx = db.Column(db.Integer, nullable=True)             # 步骤序号
    elapsed_s = db.Column(db.Float, nullable=True)         # tool_end 耗时秒
    status = db.Column(db.String(16), nullable=True)       # tool_end ok/error/rejected/partial
    data_as_of = db.Column(db.String(24), nullable=True)   # 批次10：真实数据日 YYYY-MM-DD（批次10 tool_end.emit 追加）
    citation = db.Column(db.String(128), nullable=True)    # 批次10：[S#] 紧凑引用串，如 "[S1] get_market_sentiment @ 2026-10-30"
    ts = db.Column(db.Float, nullable=False, default=0.0)  # 事件发生时刻
    created_at = db.Column(db.DateTime, default=_utcnow, nullable=False, index=True)

    __table_args__ = (
        db.Index("ix_timeline_task_id_ts", "task_id", "ts"),
    )

    @staticmethod
    def dumps_json(obj) -> str | None:
        """安全 JSON 序列化。None → None，不可序列化 → None（不中断 report）。"""
        if obj is None:
            return None
        import json as _json
        try:
            return _json.dumps(obj, ensure_ascii=False)
        except Exception:  # noqa: BLE001
            return None  # ui_audit_exempt(T-239R2): except 内优雅降级哨兵-已审

    def to_dict(self) -> dict:
        """对外字段——还原 event_json。批次10 返回 data_as_of + citation。"""
        import json as _json
        event = None
        if self.event_json:
            try:
                event = _json.loads(self.event_json)
            except Exception:  # noqa: BLE001
                event = None
        return {
            "id": self.id,
            "task_id": self.task_id,
            "stage": self.stage,
            "event_type": self.event_type,
            "tool_name": self.tool_name,
            "message": self.message,
            "event": event,
            "idx": self.idx,
            "elapsed_s": self.elapsed_s,
            "status": self.status,
            "data_as_of": self.data_as_of,         # 批次10：真实数据日
            "citation": self.citation,             # 批次10：[S#] 紧凑引用
            "ts": self.ts,
            "created_at": self.created_at.isoformat() + "Z" if self.created_at else None,
        }
