"""聚类与事件构建：同语言标题相似度 + 时间窗 + 来源去重。"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

from .common import db, fingerprint, jaccard, load_yaml, log, tokens
from .entities import entity_anchors, should_merge_anchors

# 区域/地区：中文名、英文名、坐标（用于发生地标注与地图）
COUNTRIES = {
    "CN": (["中国", "我国", "北京", "上海", "广东"], ["China", "Chinese", "Beijing", "Shanghai"], 35.0, 105.0),
    "US": (["美国", "华盛顿", "纽约", "加州"], ["United States", "U.S.", "US ", "America", "American", "Washington", "New York", "California"], 39.0, -98.0),
    "RU": (["俄罗斯", "莫斯科"], ["Russia", "Russian", "Moscow", "Kremlin"], 61.0, 105.0),
    "UA": (["乌克兰", "基辅"], ["Ukraine", "Ukrainian", "Kyiv", "Kiev"], 49.0, 32.0),
    "IL": (["以色列", "耶路撒冷", "加沙"], ["Israel", "Israeli", "Jerusalem", "Gaza"], 31.5, 34.9),
    "IR": (["伊朗", "德黑兰"], ["Iran", "Iranian", "Tehran"], 32.0, 53.0),
    "GB": (["英国", "伦敦"], ["United Kingdom", "UK", "Britain", "British", "London"], 54.0, -2.0),
    "FR": (["法国", "巴黎"], ["France", "French", "Paris"], 46.6, 2.3),
    "DE": (["德国", "柏林"], ["Germany", "German", "Berlin"], 51.0, 10.5),
    "JP": (["日本", "东京"], ["Japan", "Japanese", "Tokyo"], 36.2, 138.3),
    "KR": (["韩国", "首尔"], ["South Korea", "Korean", "Seoul"], 36.5, 127.9),
    "IN": (["印度", "新德里"], ["India", "Indian", "New Delhi", "Mumbai"], 22.0, 79.0),
    "TW": (["中国台湾", "台湾", "台北"], ["Taiwan", "Taipei"], 23.7, 121.0),
    "PK": (["巴基斯坦", "伊斯兰堡"], ["Pakistan", "Islamabad"], 30.4, 69.3),
    "AF": (["阿富汗", "喀布尔"], ["Afghanistan", "Kabul"], 33.9, 67.7),
    "SY": (["叙利亚", "大马士革"], ["Syria", "Syrian", "Damascus"], 34.8, 39.0),
    "SA": (["沙特", "利雅得"], ["Saudi", "Riyadh"], 24.0, 45.0),
    "TR": (["土耳其", "安卡拉", "伊斯坦布尔"], ["Turkey", "Turkish", "Ankara", "Istanbul"], 39.0, 35.0),
    "KZ": (["哈萨克斯坦", "阿斯塔纳", "阿拉木图"], ["Kazakhstan", "Kazakh", "Astana", "Almaty"], 48.0, 66.9),
    "UZ": (["乌兹别克斯坦", "塔什干"], ["Uzbekistan", "Uzbek", "Tashkent"], 41.4, 64.6),
    "KG": (["吉尔吉斯斯坦", "比什凯克"], ["Kyrgyzstan", "Kyrgyz", "Bishkek"], 41.2, 74.8),
    "TJ": (["塔吉克斯坦", "杜尚别"], ["Tajikistan", "Tajik", "Dushanbe"], 38.9, 71.3),
    "TM": (["土库曼斯坦", "阿什哈巴德"], ["Turkmenistan", "Turkmen", "Ashgabat"], 38.9, 59.6),
    "EG": (["埃及", "开罗"], ["Egypt", "Cairo"], 26.8, 30.8),
    "BR": (["巴西", "巴西利亚"], ["Brazil", "Brazilian", "Brasilia"], -10.0, -55.0),
    "MX": (["墨西哥"], ["Mexico", "Mexican"], 23.6, -102.5),
    "CU": (["古巴", "哈瓦那"], ["Cuba", "Cuban", "Havana"], 23.1, -82.4),
    "CA": (["加拿大", "渥太华"], ["Canada", "Canadian", "Ottawa"], 56.1, -106.3),
    "AU": (["澳大利亚", "悉尼", "堪培拉"], ["Australia", "Australian", "Sydney", "Canberra"], -25.3, 133.8),
    "ID": (["印尼", "印度尼西亚", "雅加达"], ["Indonesia", "Jakarta"], -2.5, 118.0),
    "SG": (["新加坡"], ["Singapore"], 1.35, 103.82),
    "TH": (["泰国", "曼谷"], ["Thailand", "Bangkok"], 15.9, 101.0),
    "VN": (["越南", "河内"], ["Vietnam", "Hanoi"], 14.1, 108.3),
    "PH": (["菲律宾", "马尼拉"], ["Philippines", "Manila"], 12.9, 121.8),
    "MY": (["马来西亚", "吉隆坡"], ["Malaysia", "Kuala Lumpur"], 4.2, 101.9),
    "AE": (["阿联酋", "迪拜"], ["UAE", "Emirates", "Dubai", "Abu Dhabi"], 24.0, 54.0),
    "QA": (["卡塔尔", "多哈"], ["Qatar", "Doha"], 25.3, 51.2),
    "ZA": (["南非"], ["South Africa"], -29.0, 24.0),
    "NG": (["尼日利亚"], ["Nigeria"], 9.1, 8.7),
    "KE": (["肯尼亚"], ["Kenya"], 0.0, 37.9),
    "ET": (["埃塞俄比亚"], ["Ethiopia"], 9.1, 40.5),
    "EU": (["欧盟", "布鲁塞尔"], ["European Union", "EU ", "Brussels"], 50.85, 4.35),
    "INT": (["联合国"], ["United Nations", " UN ", "Geneva"], 46.2, 6.1),
    "HK": (["中国香港", "香港"], ["Hong Kong"], 22.32, 114.17),
    "MO": (["中国澳门", "澳门"], ["Macau", "Macao"], 22.20, 113.55),
    "ES": (["西班牙", "马德里"], ["Spain", "Spanish", "Madrid"], 40.42, -3.70),
    "LV": (["拉脱维亚", "里加"], ["Latvia", "Riga"], 56.95, 24.11),
    "CG": (["刚果"], ["Congo"], -4.78, 11.86),
    "AR": (["阿根廷", "布宜诺斯艾利斯"], ["Argentina", "Buenos Aires"], -38.4, -63.6),
    "CO": (["哥伦比亚", "波哥大"], ["Colombia", "Bogota"], 4.6, -74.3),
    "PE": (["秘鲁", "利马"], ["Peru", "Lima"], -9.2, -75.0),
    "CL": (["智利", "圣地亚哥"], ["Chile", "Santiago"], -31.8, -71.5),
}


def detect_countries(text: str) -> list[str]:
    t = (text or "")
    hits = []
    for code, (zh, en, _, _) in COUNTRIES.items():
        if code == "INT":
            continue  # 联合国/国际组织是行为主体或场域，不作为事件“发生国”
        probe = t
        if code == "CN":
            for region in ("中国香港", "中国澳门", "中国台湾"):
                probe = probe.replace(region, " ")
        if any(k.lower() in probe.lower() for k in zh) or any(k.lower() in probe.lower() for k in en):
            hits.append(code)
    return hits


def detect_primary_country(title: str, summary: str = "") -> str | None:
    """判断事件的主要发生国，避免把英国媒体/英国籍当事人一概计入英国发生事件。

    规则：优先标题；地点介词（in/at/在……）和动作目标（strikes/attacks/visits…）后的国家权重最高；
    单独出现的形容词（British/Chinese…）降权；标题无结果再看摘要开头。
    """
    loc_prep = re.compile(r"(?:\b(?:in|at|near|outside|inside|across|throughout|from|within|into|towards?|on|over|inside|visits?|visiting|arrives?\s+in|landed\s+in|strikes?|struck|attacks?|attacked|bombs?|bombed|shells?|shelled|raids?|raided|invades?|invaded|hits?|hit|enters?|entered)\s+(?:the\s+)?|在|于|位于|发生在|从|向|进入|抵达|访问|袭击|空袭|炮击|轰炸|打击|入侵)\s*$", re.I)
    adj_suffix = re.compile(r"(?:ish|ese|ian|ic)$", re.I)
    def scan(text: str):
        low = (text or "").lower()
        best = None
        for code, (zh, en, _, _) in COUNTRIES.items():
            if code == "INT":
                continue  # 联合国等国际组织不作为主要发生国
            keys = list(zh) + list(en)
            for key in keys:
                k = str(key).strip().lower()
                if not k:
                    continue
                start = 0
                while True:
                    pos = low.find(k, start)
                    if pos < 0:
                        break
                    start = pos + max(1, len(k))
                    # 中国香港/中国澳门/中国台湾整体归属特别行政区/地区标签，不再重复计入中国
                    if code == "CN" and any(low.startswith(x, pos) for x in ("中国香港", "中国澳门", "中国台湾")):
                        continue
                    prefix = low[:pos]
                    # avoid substring hits inside an unrelated Latin word
                    if re.match(r"[a-z]", k) and pos > 0 and low[pos - 1].isalnum() and low[pos - 1].isascii():
                        continue
                    if re.match(r"[a-z]", k) and pos + len(k) < len(low) and low[pos + len(k)].isalnum() and low[pos + len(k)].isascii():
                        continue
                    score = 1
                    if loc_prep.search(prefix[-48:]):
                        score += 4
                    is_adj = bool(re.search(r"[a-z]$", k) and adj_suffix.search(k))
                    if is_adj and not loc_prep.search(prefix[-48:]):
                        score -= 2
                    # the target country after a strike/visit verb usually follows the verb directly
                    if re.search(r"(?:strikes?|struck|attacks?|attacked|bombs?|bombed|invades?|invaded|visits?|visiting|arrives?\s+in|hits?|hit)\s+(?:the\s+)?$", prefix[-32:], re.I):
                        score += 2
                    cand = (score, -pos, code)
                    if best is None or cand > best:
                        best = cand
        return best[2] if best and best[0] >= 1 else None
    return scan(title) or scan((summary or "")[:700])



# 非时事噪声：导购/测评/优惠/个人专栏
NOISE = re.compile(
    r"deal|sale|discount|coupon|promo|best .* to buy|review:|review\b|gift guide|prime day|"
    r"black friday|gift|deal of|savings|i tried|we tested|hands-on|our favorite|worth it|"
    r"优惠|促销|折扣|评测|测评|好物|好价|推荐|必买|开箱|上手", re.I)


# ---------------- 领域分类（科技 / 时政 / 社会）
DOMAIN_WORDS = {
    "politics": ["president", "prime minister", "premier", "minister", "pm", "government", "election",
                 "parliament", "congress", "senate", "diplomat", "diplomatic", "diplomacy",
                 "foreign minister", "summit", "sanction", "sanctions", "treaty", "military", "army",
                 "defense", "defence", "war", "conflict", "ceasefire", "cease-fire", "peace", "coup",
                 "nato", "eu", "tariff", "tariffs", "trade deal", "ambassador", "impeach",
                 "legislation", "vote", "coalition", "cabinet", "g20", "g7", "united nations",
                 "trump", "putin", "netanyahu", "zelensky", "xi jinping", "kremlin", "white house",
                 "外交", "总统", "总理", "首相", "选举", "议会", "国会", "政府", "内阁", "部长",
                 "峰会", "制裁", "条约", "军事", "国防", "防务", "战争", "停火", "冲突", "和平",
                 "政变", "联合国", "欧盟", "北约", "关税", "贸易", "大使", "弹劾", "法案", "投票",
                 "习近平", "特朗普", "普京", "泽连斯基", "内塔尼亚胡", "高市早苗", "石破茂",
                 "выбор", "президент", "правительств", "министр", "саммит", "санкц", "войн",
                 "перемири", "арми", "переговор", "eleccion", "electoral", "gobierno", "presidente",
                 "cumbre", "guerra", "alto el fuego", "sancion", "ministro", "首相", "大統領",
                 "選挙", "会談", "防衛", "制裁", "停戦", "政党"],
    "tech": ["ai", "artificial intelligence", "machine learning", "deep learning", "algorithm",
             "robot", "robots", "chip", "chips", "semiconductor", "software", "smartphone", "iphone",
             "android", "google", "apple", "microsoft", "openai", "nvidia", "gemini", "chatgpt",
             "cloud", "data center", "cyber", "cybersecurity", "quantum", "satellite", "rocket",
             "spacex", "biotech", "gene", "genome", "vaccine", "crypto", "blockchain", "internet",
             "technology", "tech", "startup", "llm", "agent", "api", "open source", "social media",
             "platform", "datacenter", "gpu", "chipmaker", "model",
             "人工智能", "大模型", "算法", "机器人", "芯片", "半导体", "软件", "手机", "谷歌",
             "苹果", "微软", "英伟达", "云计算", "数据中心", "网络安全", "量子", "卫星", "火箭",
             "航天", "航空", "航展", "airshow", "航空展", "战斗机", "fighter jet",
             "无人机", "aerospace", "aviation", "防务展", "defense exhibition", "c919", "c929",
             "生物技术", "基因", "疫苗", "区块链", "互联网", "科技", "智能体", "开源",
             "社交平台", "卫星互联网", "发射",
             "технолог", "спутник", "нейросет", "искусственн", "чип", "робот", "ии",
             "inteligencia artificial", "tecnolog", "satélite", "robot", "人工知能", "技術",
             "ロケット", "衛星", "ネット"],
    "society": ["earthquake", "flood", "fire", "explosion", "shooting", "shooter", "killed", "kills",
                "dies", "died", "death", "death toll", "accident", "injury", "injured", "police",
                "crime", "criminal", "court", "trial", "judge", "arrest", "arrested", "murder",
                "prison", "jail", "hospital", "health", "disease", "virus", "outbreak", "school",
                "education", "student", "teacher", "environment", "climate", "weather", "storm",
                "heatwave", "drought", "protest", "community", "society", "celebrity", "influencer",
                "sports", "football", "soccer", "basketball", "olympic", "film", "movie", "music",
                "festival", "culture", "religion", "legend", "obituary", "funeral", "missing",
                "rescue", "aid", "refugee", "homeless", "traffic", "subway", "shot", "attack",
                "pleads", "guilty", "stream", "livestream", "killed",
                "地震", "洪水", "火灾", "爆炸", "枪击", "死亡", "遇难", "遇害", "伤亡", "事故",
                "受伤", "警方", "警察", "犯罪", "法院", "审判", "逮捕", "谋杀", "监狱", "医院",
                "医疗", "疾病", "疫情", "学校", "教育", "学生", "环境", "气候", "天气", "风暴",
                "干旱", "抗议", "社区", "社会", "名人", "体育", "足球", "篮球", "奥运", "电影",
                "音乐", "文化", "宗教", "去世", "逝世", "失踪", "救援", "难民", "交通", "地铁",
                "直播",
                "погиб", "пожар", "взрыв", "полици", "суд", "muere", "muerte", "accidente",
                "policía", "explosión", "incendio", "ataque", "死亡", "事故", "火災", "警察",
                "裁判", "地震"],
}

_DOMAIN_RES = {k: re.compile("|".join(
    re.escape(w) if re.search(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", w)
    else r"(?<![\w])" + re.escape(w) + r"(?![\w])" for w in v), re.I)
    for k, v in DOMAIN_WORDS.items()}


def classify_domain(text: str) -> str:
    t = (text or "").lower()
    scores = {k: len(p.findall(t)) for k, p in _DOMAIN_RES.items()}
    if max(scores.values()) == 0:
        return "society"
    return max(scores, key=lambda k: (scores[k], {"politics": 2, "tech": 1, "society": 0}[k]))


def _norm_plain(s: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", "", (s or "").lower())


def _is_repost(a: dict, b: dict) -> bool:
    """判断同一事件组内两篇是否为同一稿的转载/复制（同语言近似标题或摘要高度一致）。"""
    if a.get("lang") != b.get("lang"):
        return False
    ta, tb = _norm_plain(a.get("title") or ""), _norm_plain(b.get("title") or "")
    if ta and tb:
        if ta == tb:
            return True
        if SequenceMatcher(None, ta, tb).ratio() >= 0.86:
            return True
    sa, sb = _norm_plain(a.get("summary") or ""), _norm_plain(b.get("summary") or "")
    if len(sa) > 40 and len(sb) > 40:
        if SequenceMatcher(None, sa[:300], sb[:300]).ratio() >= 0.78:
            return True
    return False


def _overlap(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def _sim(a: set, b: set) -> float:
    return 0.5 * jaccard(a, b) + 0.5 * _overlap(a, b)


def build_events(days: int = 2, sim_threshold: float = 0.30) -> int:
    conn = db()
    cfg = load_yaml("sources.yml") or {}
    pub_map = {s["id"]: (s.get("publisher") or s["id"]) for s in cfg.get("sources", [])}
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        "SELECT * FROM articles WHERE published >= ? ORDER BY published", (since,)).fetchall()
    arts = [dict(r) for r in rows]
    log(f"cluster input: {len(arts)} articles")

    # 同一来源内标题去重（不同版块重复）；并过滤导购/测评噪声
    seen = set()
    uniq = []
    dropped_noise = 0
    for a in arts:
        if NOISE.search(a["title"] or ""):
            dropped_noise += 1
            continue
        k = (a["source_id"], re.sub(r"\W+", "", a["title"].lower())[:60])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(a)
    log(f"noise dropped: {dropped_noise}, kept: {len(uniq)}")

    # 贪心聚类（不用并查集：链式相似会把所有"特朗普"报道并成一个大簇）
    import math
    toks = [tokens(a["title"]) for a in uniq]
    df = Counter()
    for t in toks:
        df.update(t)
    wcache = {}

    def wt(tk):
        v = wcache.get(tk)
        if v is None:
            v = 1.0 / math.log(2.0 + df[tk])
            wcache[tk] = v
        return v

    def wsim(i, j):
        if uniq[i]["lang"] != uniq[j]["lang"]:
            return 0.0, 0
        a, b = toks[i], toks[j]
        inter = a & b
        if not inter:
            return 0.0, 0
        num = sum(wt(x) for x in inter)
        den = sum(wt(x) for x in (a | b))
        return (num / den if den else 0.0), len(inter)

    clusters = []
    for i, a in enumerate(uniq):
        cjk = bool(re.search(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", a["title"]))
        min_shared = 3 if cjk else 2
        best_ci, best_sc = -1, 0.0
        for ci, c in enumerate(clusters):
            if c["lang"] != a["lang"]:
                continue
            for j in c["members"]:
                sc, shared = wsim(i, j)
                if shared >= min_shared and sc > best_sc:
                    best_sc, best_ci = sc, ci
        if best_ci >= 0 and best_sc >= sim_threshold:
            clusters[best_ci]["members"].append(i)
        else:
            clusters.append({"members": [i], "lang": a["lang"]})

    # 跨语种实体锚点合并：仅对重要事件（共享会议/人物/地名组合）做跨语言合并，
    # 避免同语言粗合并，也避免把仅共享一个宽泛实体的报道并成一簇。
    def _anchors_of(c):
        out = set()
        for i in c["members"]:
            a = uniq[i]
            out |= entity_anchors(a["title"] or "")
        return out

    def _dt(s):
        try:
            return datetime.fromisoformat((s or "").replace("Z", "+00:00"))
        except Exception:  # noqa: BLE001
            return now

    merged = []
    for c in clusters:
        ca = _anchors_of(c)
        ct = [_dt(uniq[i]["published"]) for i in c["members"]]
        cmin, cmax = min(ct), max(ct)
        best = None
        best_score = 0
        if ca:
            for m in merged:
                if not m.get("anchors"):
                    continue
                if m["langs"] == {c["lang"]}:
                    continue
                gap = max((m["tmin"] - cmax).total_seconds(), (cmin - m["tmax"]).total_seconds(), 0.0)
                if gap > 36 * 3600:
                    continue
                if should_merge_anchors(ca, m["anchors"]):
                    sc = len(ca & m["anchors"])
                    if sc > best_score:
                        best, best_score = m, sc
        if best is not None:
            best["members"].extend(c["members"])
            best["langs"].add(c["lang"])
            best["anchors"] &= ca
            best["tmin"] = min(best["tmin"], cmin)
            best["tmax"] = max(best["tmax"], cmax)
        else:
            merged.append({"members": list(c["members"]), "langs": {c["lang"]},
                           "anchors": set(ca), "tmin": cmin, "tmax": cmax})
    clusters = merged

    groups = defaultdict(list)
    for ci, c in enumerate(clusters):
        for i in c["members"]:
            groups[ci].append(uniq[i])

    conn.execute("DELETE FROM events")
    conn.execute("DELETE FROM event_articles")
    conn.execute("UPDATE articles SET is_repost = 0, repost_root = NULL")
    comm = [dict(r) for r in conn.execute("SELECT * FROM community").fetchall()]
    events = []
    for members in groups.values():
        # 转载家族：同语言、标题/摘要高度近似的视为同一稿的转载
        roots, repost_map = [], {}
        for m in sorted(members, key=lambda x: x["published"]):
            root = None
            for r in roots:
                if _is_repost(m, r):
                    root = r
                    break
            if root:
                repost_map[m["id"]] = root["id"]
            else:
                roots.append(m)
        n_reposts = len(repost_map)

        # 按"出版方"去重：同一家的不同 feed 只算一个来源（如 CNBC Tech / CNBC World）
        # 仅转载的出版方贡献权重打 2 折，避免通讯稿转载堆高热度
        pub_weight = {}
        for m in members:
            pub = pub_map.get(m["source_id"], m["source_id"])
            w = float(m["weight"] or 0) * (0.2 if m["id"] in repost_map else 1.0)
            pub_weight[pub] = max(pub_weight.get(pub, 0.0), w)
        n_sources = len(pub_weight)
        rep = max(members, key=lambda m: (m["weight"], -len(m["title"])))
        last_ts = max(m["published"] for m in members)
        try:
            last_dt = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
            age_h = max(0.0, (now - last_dt).total_seconds() / 3600.0)
        except Exception:  # noqa: BLE001
            age_h = 0.0
        decay = 0.5 ** (age_h / 48.0)   # 48 小时半衰期
        heat = (sum(pub_weight.values()) * decay
                + 0.05 * (len(members) - n_reposts) * decay
                + 0.01 * n_reposts * decay)
        cset = Counter()
        for m in members:
            for c in detect_countries(m["title"] + " " + (m["summary"] or "")):
                cset[c] += 1
        primary = detect_primary_country(rep.get("title") or "", rep.get("summary") or "")
        ordered = ([primary] if primary else []) + [c for c, _ in cset.most_common() if c != primary]
        countries = ordered[:3]
        eid = fingerprint(rep["title"] + "|" + min(m["published"] for m in members)[:10])
        text_all = " ".join((m["title"] or "") + " " + (m.get("summary") or "") for m in members)
        domain = classify_domain(text_all)

        # 社区热度：只匹配 HN 等社区条目本身，按 points + 评论加权，同一时间衰减
        en_toks = [tokens(m["title"]) for m in members if m.get("title")]
        ch = 0.0
        comm_sources = set()
        comm_items = []
        if en_toks and comm:
            for c in comm:
                ct = tokens(c["title"])
                if not ct:
                    continue
                best = max((0.5 * jaccard(ct, t) + 0.5 * _overlap(ct, t) for t in en_toks), default=0.0)
                shared = max((len(ct & t) for t in en_toks), default=0)
                if best >= 0.5 or (best >= 0.35 and shared >= 3):
                    pts = float(c.get("discussion_score") or 0) or (float(c.get("points") or 0) + 2.0 * float(c.get("comments") or 0))
                    try:
                        cdt = datetime.fromisoformat((c.get("created") or "").replace("Z", "+00:00"))
                        cage = max(0.0, (now - cdt).total_seconds() / 3600.0)
                    except Exception:  # noqa: BLE001
                        cage = 0.0
                    ch += pts * 0.5 ** (cage / 48.0)
                    comm_sources.add(c.get("source_id") or c.get("source") or "")
                    comm_items.append({"id": c.get("id"), "title": c.get("title"), "url": c.get("url"),
                                       "source": c.get("source"), "source_id": c.get("source_id"),
                                       "points": c.get("points"), "comments": c.get("comments"),
                                       "created": c.get("created"), "score": c.get("discussion_score")})

        comm_items.sort(key=lambda x: float(x.get("score") or 0), reverse=True)
        events.append({
            "id": eid, "title": rep["title"], "n_sources": n_sources, "n_articles": len(members),
            "n_reposts": n_reposts,
            "heat": heat, "countries": ",".join(countries), "domain": domain,
            "community_heat": round(ch, 2),
            "community_sources": ",".join(sorted(x for x in comm_sources if x)),
            "community_items": json.dumps(comm_items[:12], ensure_ascii=False),
            "first_ts": min(m["published"] for m in members),
            "last_ts": last_ts,
            "members": members, "repost_map": repost_map,
        })

    # 排序：多源覆盖优先，其次按（含时间衰减的）热度
    events.sort(key=lambda e: (e["n_sources"] >= 2, e["heat"]), reverse=True)
    for ev in events:
        conn.execute("""INSERT OR REPLACE INTO events
            (id,title,n_sources,n_articles,heat,countries,first_ts,last_ts,built,domain,community_heat,n_reposts,community_sources,community_items)
            VALUES (?,?,?,?,?,?,?,?,datetime('now'),?,?,?,?,?)""",
            (ev["id"], ev["title"], ev["n_sources"], ev["n_articles"], ev["heat"],
             ev["countries"], ev["first_ts"], ev["last_ts"], ev["domain"], ev["community_heat"],
             ev.get("n_reposts", 0), ev.get("community_sources", ""), ev.get("community_items", "[]")))
        for m in ev["members"]:
            conn.execute("INSERT OR IGNORE INTO event_articles VALUES (?,?)", (ev["id"], m["id"]))
            if m["id"] in ev.get("repost_map", {}):
                conn.execute("UPDATE articles SET is_repost=1, repost_root=? WHERE id=?",
                             (ev["repost_map"][m["id"]], m["id"]))
    conn.commit()
    log(f"events built: {len(events)}")
    return len(events)
