"""modules/market_cube.py — 17 市场魔方（全球行情速览）数据层。

v1 `pages/17_市场魔方.py` 复刻微信小程序「市场魔方助手」的四个 tab：
全球（经济 8 卡 + 产业 24 卡）/ 日韩 / 有色 / AI。
本模块把该页的取数与卡片装配抽成后端可复用层，供 v2 `GET /read/market-cube?tab=`。

红线（与 v1 一致）：
- 每路独立降级：单源失败 → 该卡 `status="unavailable"` + 中文原因；
- 缺失绝不补 0、绝不编造行情；板块未命中显式标注；
- 卡片涨跌语义按 A 股红涨绿跌由前端着色，本层只给 `delta_dir`。
"""
from __future__ import annotations

import logging
import time
from datetime import datetime

logger = logging.getLogger(__name__)

COMMODITY_CODES = ["CL", "GC", "SI", "HG", "NG", "CAD", "AHD", "ZSD", "NID", "SND", "PBD"]

INDUSTRIES = [
    ("🧠", "AI算力", ("AI算力", "算力", "东数西算")),
    ("💡", "CPO", ("CPO",)),
    ("🔬", "半导体", ("半导体",)),
    ("🗄", "存储", ("存储",)),
    ("🖥", "数据中心", ("数据中心", "IDC", "东数西算")),
    ("☁️", "云计算", ("云计算",)),
    ("🚀", "商业航天", ("商业航天", "航天")),
    ("🛰", "卫星", ("卫星",)),
    ("🤖", "机器人", ("机器人",)),
    ("🚗", "自动驾驶", ("自动驾驶", "无人驾驶", "智能驾驶")),
    ("⚛️", "核电", ("核电",)),
    ("⚡", "电网", ("电网",)),
    ("🛡", "军工", ("军工", "国防军工")),
    ("🔋", "新能源", ("新能源",)),
    ("☀️", "光伏", ("光伏",)),
    ("🧯", "锂电池", ("锂电池", "锂电")),
    ("🛢", "石油", ("石油", "油气", "油服")),
    ("🔥", "天然气", ("天然气",)),
    ("🟠", "铜 / 有色", ("有色金属", "工业金属", "铜", "有色")),
    ("🥇", "黄金", ("黄金",)),
    ("🏦", "银行金融", ("银行", "金融科技")),
    ("💊", "生物医药", ("生物医药", "创新药", "医药", "生物疫苗")),
    ("🛒", "消费", ("消费",)),
    ("🧲", "稀土", ("稀土",)),
]

_KR_INDUSTRY = [
    ("🗄 存储", ("存储",)), ("🔬 半导体", ("半导体",)), ("🔋 电池", ("电池", "锂电")),
    ("📱 消费电子", ("消费电子",)), ("🌐 互联网", ("互联网",)), ("🚗 汽车", ("汽车",)),
    ("💊 生物医药", ("生物医药", "创新药", "医药")), ("🧪 化工材料", ("化工",)),
]
_JP_INDUSTRY = [
    ("🔧 半导体设备", ("半导体设备", "半导体")), ("🏭 工业自动化", ("工业自动化", "自动化设备")),
    ("⚙️ 精密制造", ("精密制造", "精密", "专用设备")), ("🚙 汽车产业链", ("汽车",)),
    ("📱 消费电子", ("消费电子",)), ("🧱 半导体材料", ("半导体材料", "材料")),
    ("🔌 电子元件", ("电子元件", "元器件", "被动元件", "消费电子")),
    ("🎮 游戏娱乐", ("游戏", "传媒")),
]
_AI_ITEMS = [
    ("🧠 云算力", ("东数西算", "算力")), ("🪙 Token", ("数字货币",)),
    ("💾 DRAM", ("DRAM", "存储芯片")), ("💽 NAND", ("NAND", "闪存", "存储芯片")),
    ("🔥 HBM", ("HBM", "存储芯片")), ("💽 SSD", ("SSD", "固态硬盘", "存储芯片")),
    ("🔦 光模块", ("光模块", "光通信", "CPO")), ("🧵 光纤", ("光纤", "光通信")),
    ("🟩 PCB", ("PCB",)), ("🔩 MLCC", ("MLCC",)),
    ("🎮 GPU", ("GPU", "英伟达", "算力")), ("💻 CPU", ("CPU", "国产芯片", "芯片")),
    ("⚙️ 先进制程", ("先进制程", "晶圆", "半导体")), ("📦 封装", ("先进封装", "封测")),
    ("⚡ 电力", ("电力",)), ("🔌 电力设备", ("电力设备", "电网设备", "电源设备")),
    ("🌬 散热", ("散热", "液冷")), ("🖥 算力租赁", ("算力租赁", "IDC")),
]

_CACHE: dict[str, tuple[float, object]] = {}


def _cached(key: str, ttl: int, fn):
    now = time.time()
    hit = _CACHE.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    val = fn()
    _CACHE[key] = (now, val)
    return val


def _unavailable(label: str, reason: str) -> dict:
    return {"label": label, "value": "—", "delta": "暂无数据", "delta_dir": "flat",
            "meta": reason, "status": "unavailable"}


def _pct_card(label: str, price: float, pct: float, meta: str, with_price: bool = True) -> dict:
    up = pct >= 0
    card = {
        "label": label,
        "value": f"{price:,.2f}" if with_price else f"{pct:+.2f}%",
        "delta": f"{'▲' if up else '▼'} {pct:+.2f}%",
        "delta_dir": "up" if up else "down",
        "meta": meta,
        "status": "ok",
    }
    if not with_price:
        card["tone"] = "up" if up else "down"
    return card


# ───────────────────────── 数据源（每路独立降级 + 5~30 分钟缓存）─────────────────────────
def _load_foreign_commodity():
    def _fn():
        import akshare as ak
        last = ""
        for attempt in range(3):
            try:
                df = ak.futures_foreign_commodity_realtime(symbol=COMMODITY_CODES)
                if df is not None and not df.empty:
                    return df, None
                last = "外盘商品实时接口返回空"
            except Exception as e:  # noqa: BLE001
                last = str(e)
            if attempt < 2:
                time.sleep(1.2)
        return None, last
    return _cached("foreign_commodity", 300, _fn)


def _load_global_futures_backup():
    def _fn():
        try:
            import akshare as ak
            df = ak.futures_global_spot_em()
            if df is None or df.empty:
                return None, "全球期货商品接口返回空"
            return df, None
        except Exception as e:  # noqa: BLE001
            return None, str(e)
    return _cached("global_futures", 300, _fn)


def _load_forex():
    def _fn():
        import akshare as ak
        last = ""
        for attempt in range(3):
            try:
                df = ak.forex_spot_em()
                if df is not None and not df.empty:
                    return df, None
                last = "外汇接口返回空"
            except Exception as e:  # noqa: BLE001
                last = str(e)
            if attempt < 2:
                time.sleep(1.2)
        return None, last
    return _cached("forex", 600, _fn)


def _load_vix():
    def _fn():
        try:
            import requests
            r = requests.get("https://qt.gtimg.cn/q=usVIX", timeout=10)
            r.encoding = "gbk"
            body = r.text.split('="', 1)[-1].strip().rstrip('";\r\n ')
            parts = body.split("~")
            if len(parts) < 5 or not parts[3]:
                return None, "VIX 返回字段不足"
            price = float(parts[3])
            prev = float(parts[4]) if parts[4] else price
            pct = (price - prev) / prev * 100 if prev else 0.0
            t = parts[30] if len(parts) > 30 else ""
            return {"price": price, "pct": pct, "name": parts[1] or "标普500波动率指数", "time": t}, None
        except Exception as e:  # noqa: BLE001
            return None, str(e)
    return _cached("vix", 600, _fn)


def _load_dini():
    def _fn():
        try:
            import requests
            r = requests.get("https://qt.gtimg.cn/q=whDINIW", timeout=10)
            r.encoding = "gbk"
            body = r.text.split('="', 1)[-1].strip().rstrip('";\r\n ')
            parts = body.split("~")
            if len(parts) < 14 or not parts[3]:
                return None, "美元指数返回字段不足"
            return {"price": float(parts[3]),
                    "pct": float(parts[13]) if parts[13] else 0.0}, None
        except Exception as e:  # noqa: BLE001
            return None, str(e)
    return _cached("dini", 600, _fn)


def _load_us_bond():
    def _fn():
        try:
            import akshare as ak
            df = ak.bond_zh_us_rate()
            if df is None or df.empty:
                return None, "美债收益率接口返回空"
            return df, None
        except Exception as e:  # noqa: BLE001
            return None, str(e)
    return _cached("us_bond", 1800, _fn)


def _load_sina_index(symbol: str):
    def _fn():
        try:
            import requests
            r = requests.get(
                f"https://hq.sinajs.cn/list=znb_{symbol}",
                headers={"Referer": "https://finance.sina.com.cn"}, timeout=10)
            r.encoding = "gbk"
            body = r.text.split('="', 1)[-1].strip().rstrip('";\r\n ')
            parts = body.split(",")
            if len(parts) < 4 or not parts[1]:
                return None, f"znb_{symbol} 返回字段不足"
            return {"name": parts[0], "price": float(parts[1]), "pct": float(parts[3])}, None
        except Exception as e:  # noqa: BLE001
            return None, str(e)
    return _cached(f"sina_{symbol}", 300, _fn)


def _load_fx():
    def _fn():
        try:
            import requests
            r = requests.get(
                "https://hq.sinajs.cn/list=fx_susdcnh,fx_susdjpy,fx_susdkrw",
                headers={"Referer": "https://finance.sina.com.cn"}, timeout=10)
            r.encoding = "gbk"
            vals = {}
            for line in r.text.strip().split(";"):
                line = line.strip()
                if '="' not in line:
                    continue
                key = line.split("=")[0].replace("var hq_str_", "")
                fields = line.split('="', 1)[1].rstrip('"').split(",")
                if len(fields) >= 2 and fields[1]:
                    vals[key] = float(fields[1])
            need = ("fx_susdcnh", "fx_susdjpy", "fx_susdkrw")
            missing = [k for k in need if k not in vals]
            if missing:
                return None, f"外汇字段缺失: {missing}"
            return vals, None
        except Exception as e:  # noqa: BLE001
            return None, str(e)
    return _cached("fx", 300, _fn)


def _load_concept_board():
    def _fn():
        import akshare as ak
        try:
            df = ak.stock_board_concept_spot_em()
            if df is not None and not df.empty and "板块名称" in df.columns and "涨跌幅" in df.columns:
                return df[["板块名称", "涨跌幅"]], None
        except Exception:  # noqa: BLE001
            logger.debug("东财概念实时源失败，回退同花顺概念资金流", exc_info=True)
        try:
            df = ak.stock_fund_flow_concept()
            if df is not None and not df.empty and "行业" in df.columns and "行业-涨跌幅" in df.columns:
                out = df.rename(columns={"行业": "板块名称", "行业-涨跌幅": "涨跌幅"})
                return out[["板块名称", "涨跌幅"]], None
        except Exception as e:  # noqa: BLE001
            return None, str(e)
        return None, "概念板块两源均不可用"
    return _cached("concept_board", 300, _fn)


def _load_industry_backup():
    def _fn():
        try:
            import akshare as ak
            df = ak.stock_fund_flow_industry()
            if df is not None and not df.empty and "行业" in df.columns and "行业-涨跌幅" in df.columns:
                out = df.rename(columns={"行业": "板块名称", "行业-涨跌幅": "涨跌幅"})
                return out[["板块名称", "涨跌幅"]], None
            return None, "同花顺行业源返回空"
        except Exception as e:  # noqa: BLE001
            return None, str(e)
    return _cached("industry_backup", 300, _fn)


def _match_row(df, keyword: str, name_col: str):
    if df is None or getattr(df, "empty", True) or name_col not in df.columns:
        return None
    names = df[name_col].astype(str).str.strip()
    hit = df[names == keyword]
    if hit.empty:
        hit = df[names.str.contains(keyword, na=False)]
    return None if hit.empty else hit.iloc[0]


def _pools():
    cd, cd_err = _load_concept_board()
    idb, idb_err = _load_industry_backup()
    pools = [df for df in (cd, idb) if df is not None and "板块名称" in getattr(df, "columns", [])]
    return pools, "；".join(x for x in (cd_err, idb_err) if x)


def _pool_card(label: str, kws: tuple, pools: list, err_hint: str = "") -> dict:
    row = None
    board_name = ""
    for df in pools:
        for kw in kws:
            row = _match_row(df, kw, "板块名称")
            if row is not None:
                board_name = str(row["板块名称"])
                break
        if row is not None:
            break
    if row is None:
        return _unavailable(label, "概念/行业池均未命中" + (f"：{err_hint[:60]}" if err_hint else ""))
    try:
        pct = float(row["涨跌幅"])
    except Exception:  # noqa: BLE001
        return _unavailable(label, "板块数值解析失败")
    return _pct_card(label, pct, pct, f"匹配板块：{board_name}", with_price=False)


# ───────────────────────── 四 tab 装配 ─────────────────────────
def _build_econ_cards() -> list:
    cards = []
    fx, fx_err = _load_foreign_commodity()
    if fx is None:
        fx, fx_err = _load_global_futures_backup()
    trade_time = ""
    if fx is not None and "行情时间" in getattr(fx, "columns", []):
        try:
            trade_time = str(fx["行情时间"].iloc[0])
        except Exception:  # noqa: BLE001
            trade_time = ""

    def _commodity(label: str, primary: str, fallback: str = "") -> dict:
        row = _match_row(fx, primary, "名称")
        note = f" · 行情时间 {trade_time}" if trade_time else ""
        if row is None:
            bdf, _ = _load_global_futures_backup()
            row = _match_row(bdf, primary, "名称")
            if row is not None:
                note = "备源口径" + (f" · {trade_time}" if trade_time else "")
        if row is None and fallback:
            row = _match_row(fx, fallback, "名称")
            if row is not None:
                note = f"{fallback} 口径" + (f" · {trade_time}" if trade_time else "")
        if row is None:
            return _unavailable(label, "外盘商品源未命中" + (f"：{fx_err[:60]}" if fx_err else ""))
        try:
            return _pct_card(label, float(row["最新价"]), float(row["涨跌幅"]), note)
        except Exception:  # noqa: BLE001
            return _unavailable(label, "外盘商品数值解析失败")

    cards.append(_commodity("布伦特原油", "布伦特", fallback="原油"))
    cards.append(_commodity("黄金盎司", "COMEX黄金"))
    cards.append(_commodity("白银盎司", "COMEX白银"))
    cards.append(_commodity("铜", "COMEX铜"))

    vix, vix_err = _load_vix()
    if vix is None:
        cards.append(_unavailable("恐慌指数", "VIX 源暂不可用" + (f"：{vix_err[:60]}" if vix_err else "")))
    else:
        note = f"{vix['name']} · Cboe（腾讯行情）" + (f" · {vix['time']}" if vix.get("time") else "")
        cards.append(_pct_card("恐慌指数", vix["price"], vix["pct"], note))

    fd, fd_err = _load_forex()
    row = _match_row(fd, "美元指数", "名称")
    if row is not None:
        try:
            cards.append(_pct_card("美元强弱", float(row["最新价"]), float(row["涨跌幅"]), "美元指数口径"))
        except Exception:  # noqa: BLE001
            cards.append(_unavailable("美元强弱", "外汇数值解析失败"))
    else:
        din, _ = _load_dini()
        if din is not None:
            cards.append(_pct_card("美元强弱", din["price"], din["pct"], "美元指数（腾讯行情）"))
        else:
            cards.append(_unavailable("美元强弱", "外汇源未命中" + (f"：{fd_err[:60]}" if fd_err else "")))

    bd, bd_err = _load_us_bond()
    col = "美国国债收益率30年"
    if bd is not None and col in bd.columns:
        ser = bd[["日期", col]].dropna().tail(2)
        if len(ser) == 2:
            cur, prev = float(ser[col].iloc[-1]), float(ser[col].iloc[-2])
            diff = cur - prev
            up = diff >= 0
            cards.append({
                "label": "美债长债", "value": f"{cur:.2f}%",
                "delta": f"{'▲' if up else '▼'} {diff:+.2f}pct",
                "delta_dir": "up" if up else "down",
                "meta": "美国 30 年期国债收益率口径（非 TLT 价格）", "status": "ok",
            })
        else:
            cards.append(_unavailable("美债长债", "收益率序列不足两天"))
    else:
        cards.append(_unavailable("美债长债", "收益率源缺失" + (f"：{bd_err[:60]}" if bd_err else "")))

    cards.append(_commodity("天然气", "天然气"))
    return cards


def _build_industry_cards() -> list:
    pools, hint = _pools()
    cards = []
    for emoji, label, kws in INDUSTRIES:
        cards.append(_pool_card(f"{emoji} {label}", kws, pools, hint))
    return cards


def _index_card(label: str, symbol: str, meta: str = "") -> dict:
    d, err = _load_sina_index(symbol)
    if d is None:
        return _unavailable(label, (meta + "；" if meta else "") + (err or "指数源暂不可用"))
    return _pct_card(label, d["price"], d["pct"], meta or d["name"])


def _build_fx_cards() -> list:
    fx, err = _load_fx()
    if fx is None:
        return [_unavailable("汇率", f"外汇源暂不可用：{(err or '')[:60]}")]
    usdcny = fx["fx_susdcnh"]
    usdjpy = fx["fx_susdjpy"]
    usdkrw = fx["fx_susdkrw"]

    def _fx_card(label, value, meta):
        return {"label": label, "value": f"{value:,.2f}", "delta": "即期",
                "delta_dir": "flat", "meta": meta, "status": "ok"}

    return [
        _fx_card("美元/韩元", usdkrw, "美元兑韩元即期"),
        _fx_card("美元/日元", usdjpy, "美元兑日元即期"),
        _fx_card("人民币/韩元", usdkrw / usdcny, "USD/KRW ÷ USD/CNH 换算"),
        _fx_card("人民币/日元", usdjpy / usdcny, "USD/JPY ÷ USD/CNH 换算"),
    ]


def _build_kr_sections() -> list:
    pools, hint = _pools()
    sections = [
        ("韩国综合", [_index_card("KOSPI", "KOSPI"), _index_card("KOSDAQ", "KOSDAQ")]),
        ("韩国核心产业", [_pool_card(label, kws, pools, hint) for label, kws in _KR_INDUSTRY]),
        ("日本综合", [_index_card("日经225", "NKY"),
                    _unavailable("TOPIX", "暂无免费实时源（新浪 znb 无 TOPX），不编造")]),
        ("日本核心产业", [_pool_card(label, kws, pools, hint) for label, kws in _JP_INDUSTRY]),
        ("亚洲综合", [_index_card("越南胡志明", "VNINDEX"), _index_card("孟买SENSEX", "SENSEX")]),
    ]
    fx_cards = _build_fx_cards()
    if fx_cards:
        sections.append(("汇率", fx_cards))
    return sections


def _build_metals_sections() -> list:
    fx, err = _load_foreign_commodity()
    if fx is None:
        fx, err = _load_global_futures_backup()

    def _metal(label, primary):
        row = _match_row(fx, primary, "名称")
        if row is None:
            return _unavailable(label, "外盘源未命中" + (f"：{(err or '')[:60]}" if err else ""))
        try:
            t = str(row.get("行情时间", ""))
            return _pct_card(label, float(row["最新价"]), float(row["涨跌幅"]),
                             f"LME 3个月 · {t}" if t else "LME 3个月")
        except Exception:  # noqa: BLE001
            return _unavailable(label, "数值解析失败")

    return [
        ("金银", [_metal("黄金", "COMEX黄金"), _metal("白银", "COMEX白银")]),
        ("工业金属", [_metal("铜", "LME铜"), _metal("铝", "LME铝"), _metal("锌", "LME锌"),
                    _metal("镍", "LME镍"), _metal("锡", "LME锡"), _metal("铅", "LME铅")]),
        ("其他金属", [_unavailable(f"⚠️ {n}", "战略小金属无免费实时源，暂不编造")
                    for n in ("钨", "钼", "锗", "铟", "锑")]),
    ]


def _build_ai_sections() -> list:
    pools, hint = _pools()
    cards = [_pool_card(label, kws, pools, hint) for label, kws in _AI_ITEMS]
    return [("AI 产品价格", cards[:2]), ("AI 设备价格", cards[2:])]


def build_tab(tab: str) -> list[tuple[str, list[dict]]]:
    """按 tab 返回 [(section_title, cards), ...]；未知 tab 抛 ValueError。"""
    if tab == "global":
        return [("全球经济数据", _build_econ_cards()), ("全球产业数据", _build_industry_cards())]
    if tab == "korea":
        return _build_kr_sections()
    if tab == "metals":
        return _build_metals_sections()
    if tab == "ai":
        return _build_ai_sections()
    raise ValueError(f"未知 tab: {tab}")


def updated_at() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
