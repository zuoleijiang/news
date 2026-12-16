"""筛选层：领域归属、准入判据、去重、打分、多样性选条。全程不调用 LLM。"""
from __future__ import annotations

import re

from .common import db, fingerprint, jaccard, load_journals, load_yaml, norm_name, tokens

PRIORITY_BASE = {"P0_in_situ": 1.00, "P0_ai_tools": 0.95, "P1_methods": 0.70, "P2_hardware": 0.20}

# B1 物种来源：只用于不漏检和展示，不替代“翻译/核糖体强相关”的准入门槛
B1_SPECIES_PATTERNS = [
    ("植物", re.compile(r"\b(?:plant|plants|arabidopsis|chloroplast|plastid|rice|oryza|maize|zea|wheat|triticum|tomato|solanum|tobacco|nicotiana|soybean|gossypium|marchantia|physcomitrella)\b", re.I)),
    ("原核", re.compile(r"\b(?:bacteri[a-z]*|archae[a-z]*|prokaryot[a-z]*|e\.?\s*coli|escherichia|bacillus|streptomyces|pseudomonas|mycobacterium|salmonella|staphylococcus|cyanobacteri[a-z]*)\b", re.I)),
    ("人源", re.compile(r"\b(?:human|humans|homo sapiens|hela|hek293|hepg2|jurkat|human cell|patient-derived)\b", re.I)),
    ("其他真核", re.compile(r"\b(?:yeast|saccharomyces|schizosaccharomyces|fungal|fungus|drosophila|zebrafish|danio rerio|caenorhabditis|c\.?\s*elegans|trypanosoma|trypanosome|leishmania|plasmodium|toxoplasma|chlamydomonas|dictyostelium)\b", re.I)),
]


def _species_tags(rec: dict) -> list[str]:
    text = (rec.get("title") or "") + " " + (rec.get("abstract") or "")
    tags = []
    for label, pat in B1_SPECIES_PATTERNS:
        if pat.search(text):
            tags.append(label)
    if "植物" in tags and "其他真核" in tags:
        # 植物属于真核生物；在多样性选择中优先保留“植物”标签
        tags.remove("其他真核")
    return tags

CAPABILITY_WORDS = ("high-resolution", "higher resolution", "throughput", "sensitivity",
                    "faster", "angstrom", "å", "sub-nanometer", "routine")

# P1（通用方法类）判定：标题须像"技术论文"，且不像"应用/结构解析论文"
METHOD_TITLE = re.compile(
    r"method|pipeline|workflow|algorithm|softwar|tool|model|network|framework|protocol|"
    r"benchmark|classif|refin|reconstruct|processing|suite|strategy|platform|simulation|"
    r"picking|detection|estimation|automat|accelerat|improv", re.I)
APP_TITLE = re.compile(
    r"structure of|structures of|structural basis|structural insights|insights into|reveals?|"
    r"sheds? light|mechanism of|molecular anatomy|architecture of|comparative structural|"
    r"functional tuning|assembly and|basis for|drives|underlying", re.I)

ALGO_TITLE = re.compile(
    r"algorithm|deep learning|machine learning|foundation model|generative|diffusion|"
    r"neural|network|pipeline|framework|software|"
    r"\btool|automat|classif|\bpick|refin|reconstruct|denois|segment|splatting", re.I)

# 算法/工具类必须有"成型应用"证据：可运行实现、真实数据验证或明确基准结果
APP_EVIDENCE = re.compile(
    r"github\.com|gitlab|zenodo|pypi|conda|available at|open[- ]source|freely available|"
    r"we (applied|tested|validated|benchmark)|tested on|validated on|applications? (to|on)|"
    r"experimental (data|map|density)|real[- ](data|dataset)|in vivo|in situ data|"
    r"outperform|achiev\w+ (a )?resolution|reconstruct\w* (at|to) \d|"
    r"benchmark|test set|ground ?truth|\bEMD-\d|\bPDB\b|protein data bank|deposit\w*|"
    r"case study|accuracy|performance|correlation with|precision|recall", re.I)

RES_RE = re.compile(r"(\d{1,2}(?:\.\d+)?)\s*(?:å|angstrom|angstroem|a\s*resolution)", re.I)
NM_RE = re.compile(r"(\d(?:\.\d+)?)\s*nm\s*resolution", re.I)
RES_MAX_INSITU = 6.0          # 原位结构：优于 6 Å 视为中高分辨率
TRANSLATION_RE = re.compile(
    r"ribosom|translation|trna|polysome|mitoribosome|initiation factor|elongation factor|"
    r"release factor|translatome|protein synthesis", re.I)


def best_resolution(text: str) -> float | None:
    """从文本中取最优（最小）分辨率，单位 Å。"""
    vals = []
    for m in RES_RE.finditer(text):
        v = float(m.group(1))
        if 1.0 <= v <= 40:
            vals.append(v)
    for m in NM_RE.finditer(text):
        v = float(m.group(1)) * 10
        if 1.0 <= v <= 40:
            vals.append(v)
    return min(vals) if vals else None


ANCHOR = re.compile(
    r"cryo|electron microscop|electron tomograph|single[- ]particle|subtomogram|"
    r"microed|freeze[- ]?fracture|frozen[- ]hydrated|negative[- ]stain", re.I)
LLM_STRUCT_ANCHOR = re.compile(
    r"llm[- ]guided|llm agent.{0,60}(?:structure|fold)|large language model.{0,60}(?:structure|fold)|"
    r"rna.{0,20}(?:tertiary|3d|three[- ]dimensional|structure|fold|ensemble)|"
    r"chemical probing|chemical reactivity|rna structure prediction", re.I)
RNA_STRUCT_RE = re.compile(
    r"rna.{0,20}(?:tertiary|3d|three[- ]dimensional|structure|fold|ensemble)|"
    r"chemical probing|chemical reactivity|rna structure prediction", re.I)

SIGNAL_PATTERNS = {
    "deposition": re.compile(r"\b(emd[-\s]?\d{4,}|pdb[:\s]?[0-9][a-z0-9]{3})\b|electron microscopy data bank", re.I),
    "code": re.compile(r"github\.com|zenodo|code is available|source code|open[- ]source software|software package", re.I),
    "method_claim": re.compile(
        r"(?:we|here we|this (?:paper|study|work))\s+(?:present|develop|introduce|describe|report|propose)\s+"
        r"(?:a|an|the)?\s*[\w\-\s]{0,40}(?:method|pipeline|workflow|framework|algorithm|approach|tool|software|protocol|platform)"
        r"|(?:new|novel)\s+(?:method|pipeline|workflow|framework|algorithm|approach|tool|protocol|platform)", re.I),
    "dataset": re.compile(r"benchmark|training set|test set|ground ?truth", re.I),
}


def load_b3_rules() -> dict:
    cfg = load_yaml("domains.yml")
    b3 = next(d for d in cfg["domains"] if d["id"] == "B3")
    pr = b3["priority"]
    rules = {
        "P0_in_situ": [t.lower() for t in pr["P0_in_situ"]],
        "P0_ai_tools": [t.lower() for t in pr["P0_ai_tools"]],
        "P1_methods": [t.lower() for t in pr["P1_methods"]],
        "P2_hardware": [t.lower() for t in pr["P2_hardware"]["terms"]],
    }
    return {"rules": rules, "exclude": [t.lower() for t in b3.get("exclude", [])],
            "quota": b3.get("daily_quota", "8-15")}


def _ensure_preprint_slots(picked: list, kept: list, quota: int = 2) -> list:
    """在不改变 top_n 的前提下，为已通过筛选的预印本保留最多 quota 个位置。"""
    have = sum(1 for r in picked if r.get("is_preprint"))
    if have >= quota:
        return picked
    for cand in (r for r in kept if r.get("is_preprint") and r not in picked):
        if have >= quota:
            break
        idxs = [i for i, r in enumerate(picked) if not r.get("is_preprint")]
        if not idxs:
            break
        idx = min(idxs, key=lambda i: picked[i].get("score", 0.0))
        picked[idx] = cand
        have += 1
    return picked


def _hit(term: str, text: str) -> bool:
    """关键词匹配：支持连字符/空格变体与常见复数形式，降低因词形变化漏检。"""
    term = (term or "").lower().strip()
    text = (text or "").lower()
    if not term:
        return False
    if re.fullmatch(r"[a-z0-9\-\s]+", term):
        parts = [re.escape(p) for p in re.split(r"[\-\s]+", term) if p]
        if not parts:
            return False
        pat = r"[\-\s]+".join(parts)
        # 允许末尾 s/es；匹配边界仍要求完整词，避免把 ribosome 匹配到 ribosomal
        return re.search(r"(?<![a-z0-9])" + pat + r"(?:s|es)?(?![a-z0-9])", text) is not None
    return term in text


def classify(rec: dict, rules: dict) -> dict:
    text = (rec["title"] + " " + rec["abstract"]).lower()
    if not ANCHOR.search(text) and not LLM_STRUCT_ANCHOR.search(text):
        return {"ok": False, "reason": "no_anchor"}
    for bad in rules["exclude"]:
        if _hit(bad, text):
            return {"ok": False, "reason": "excluded:" + bad}
    matched = {}
    for bucket, terms in rules["rules"].items():
        hits = [t for t in terms if _hit(t, text)]
        if hits:
            matched[bucket] = hits
    signals = [k for k, p in SIGNAL_PATTERNS.items() if p.search(text)]

    if not matched:
        return {"ok": False, "reason": "no_priority_match"}

    if "P0_in_situ" in matched or "P0_ai_tools" in matched:
        ok = True
    elif "P1_methods" in matched:
        # 通用方法类：标题须像技术论文（且不像结构解析/应用论文），或明确给出代码
        title = rec["title"]
        ok = "code" in signals or bool(
            METHOD_TITLE.search(title) and not APP_TITLE.search(title))
    else:  # 仅硬件
        ok = any(w in text for w in CAPABILITY_WORDS)

    if not ok:
        return {"ok": False, "reason": "admission_failed"}

    top = max(matched, key=lambda b: PRIORITY_BASE[b])

    # 断层扫描的"成果类"论文归入原位桶，走分辨率/翻译门槛，而不是套用算法类的应用证据要求
    if top == "P1_methods" and re.search(r"tomograph|cryo-et", text) \
            and not ALGO_TITLE.search(rec["title"]):
        top = "P0_in_situ"

    out = {"ok": True, "priority": top, "matched": matched, "signals": signals,
           "n_hits": sum(len(v) for v in matched.values())}

    # 原位结构成果：中高分辨率门槛；翻译相关可豁免并按加分处理
    if top == "P0_in_situ":
        is_method = bool(METHOD_TITLE.search(rec["title"])) or "code" in signals
        trans = bool(TRANSLATION_RE.search(text))
        res = best_resolution(text)
        out["translation_related"] = trans
        out["resolution"] = res
        if not is_method:
            if res is None and not trans:
                return {"ok": False, "reason": "insitu_no_resolution"}
            if res is not None and res > RES_MAX_INSITU and not trans:
                return {"ok": False, "reason": "insitu_low_res"}

    # 算法/工具类：必须有成型应用（可运行实现 / 真实数据验证 / 明确基准结果）
    if top in ("P0_ai_tools", "P1_methods") and not APP_EVIDENCE.search(text):
        return {"ok": False, "reason": "no_application"}
    return out


def relevance(verdict: dict) -> float:
    base = PRIORITY_BASE[verdict["priority"]]
    rel = base * min(1.0, 0.60 + 0.12 * verdict["n_hits"])
    if "P0_in_situ" in verdict["matched"] and "P0_ai_tools" in verdict["matched"]:
        rel += 0.05
    return min(rel, 1.25)


def tech_value(signals: list) -> float:
    return min(1.0 + 0.10 * len(signals), 1.40)


def novelty(title: str, recent: list, window_sim: float = 0.35) -> float:
    t = tokens(title)
    best = 0.0
    for other in recent:
        best = max(best, jaccard(t, other))
        if best > 0.9:
            break
    return max(0.40, 1.0 - max(0.0, (best - window_sim) * 1.2))


def source_weight(rec: dict, journals: dict) -> tuple[float, str]:
    if rec.get("is_preprint"):
        return 0.40, "preprint"
    key = norm_name(rec["journal"])
    j = journals.get(key)
    if not j:
        return 0.35, "unknown"
    if j["use"] == "exclude":
        return 0.0, j["tier"] + "-excluded"
    return j["weight"], j["tier"]


def load_b1_rules() -> dict:
    cfg = load_yaml("domains.yml")
    b1 = next(d for d in cfg["domains"] if d["id"] == "B1")
    inc = b1.get("include_core") or {}
    flat = {}
    for k, v in inc.items():
        if k == "hibernation" or not isinstance(v, list):
            continue
        flat[k] = [t.lower() for t in v]
    hib = inc.get("hibernation") or {}
    return {
        "flat": flat,
        "structural": [t.lower() for t in inc.get("structural_methods", [])],
        "hib_disc": [t.lower() for t in hib.get("discovery_terms", [])],
        "hib_mech": [t.lower() for t in hib.get("mechanism_terms", [])],
        "hib_known": [t.lower() for t in hib.get("known_factors", [])],
        "extended": [t.lower() for t in b1.get("include_extended", [])],
        "exclude": [t.lower() for t in b1.get("exclude", [])],
    }


def classify_b1(rec: dict, rules: dict) -> dict:
    text = (rec["title"] + " " + rec["abstract"]).lower()
    for bad in rules["exclude"]:
        if _hit(bad, text):
            return {"ok": False, "reason": "excluded:" + bad}
    matched = {}
    for group, terms in rules["flat"].items():
        hits = [t for t in terms if _hit(t, text)]
        if hits:
            matched[group] = hits
    n_hits = sum(len(v) for v in matched.values())
    hib_mech = [t for t in rules["hib_mech"] if _hit(t, text)]
    hib_disc = [t for t in rules["hib_disc"] if _hit(t, text)]
    structural = any(_hit(t, text) for t in rules["structural"])
    if hib_disc and (hib_mech or "hibern" in text or "dormancy" in text or "dormant" in text):
        priority = "B1-hibernation"
        n_hits += len(hib_disc) + len(hib_mech)
    elif n_hits > 0:
        priority = "B1-core"
    else:
        ext = [t for t in rules["extended"] if _hit(t, text)]
        if not ext:
            return {"ok": False, "reason": "no_priority_match"}
        matched = {"extended": ext}
        n_hits = len(ext)
        priority = "B1-extended"
    return {"ok": True, "priority": priority, "matched": matched, "signals": [],
            "n_hits": n_hits, "structural": structural, "species": _species_tags(rec)}


B1_STRUCT_RE = re.compile(r"structure|structural|cryo[-\s]?em|cryo[-\s]?et|crystal|atomic|conformation|architecture", re.I)
B1_MECH_RE = re.compile(r"mechanism|mechanistic|pathway|kinetic|proofreading|translocation|frameshift|reinitiation|quality control|ribosome rescue|decoding|recognition|accommodation|assembly", re.I)
B1_NEW_RE = re.compile(
    r"\b(?:novel|new|previously unknown|unidentified|orphan)\b(?:[\w-]+\s+){0,5}"
    r"(?:factor|protein|regulator|subunit|component|ribosome|rna|trna|mrna|site|state|intermediate|pathway)\b|"
    r"\b(?:discover|identif|uncover|characteriz)\w*\b(?:[\w-]+\s+){0,5}"
    r"(?:novel|new|previously unknown|unidentified|factor|regulator|subunit|component)\b", re.I)


def _b1_rank_flags(rec: dict) -> dict:
    text = (rec.get("title") or "") + " " + (rec.get("abstract") or "")
    has_ribo = bool(re.search(r"ribosom|translation", text, re.I))
    direct = bool(has_ribo and B1_STRUCT_RE.search(text))
    res = best_resolution(text)
    high_res = res is not None and res <= 2.5  # 极高分辨率：<= 2.5 Å
    new_factor = bool(B1_NEW_RE.search(text))
    mech = bool(B1_MECH_RE.search(text))
    strong = bool(high_res or new_factor or mech)
    return {"direct_struct": direct, "high_res": high_res, "new_factor": new_factor,
            "mechanism": mech, "struct_limited": bool(direct and not strong)}


B1_RIBOSOME_RE = re.compile(r"ribosom\w*|ribosomal\w*|polysome\w*|ribo-seq|ribosome profiling", re.I)
B1_DISEASE_TITLE_RE = re.compile(r"\b(?:cancer|tumou?r|leukemia|lymphoma|carcinoma|metastasis|disease|disorder|syndrome|patient|clinical|therapy|treatment|drug|inhibitor|vaccine|diagnosis|prognosis)\b", re.I)
B1_BASIC_TITLE_RE = re.compile(r"ribosom|translation|trna|initiation|elongation|termination|factor|mechanism|structure|structural|assembly|quality control|rescue|decoding|frameshift|readthrough", re.I)
ETHICS_SOCIAL_RE = re.compile(r"\b(?:bioethics?|research ethics?|ethical, legal|legalisation|legalization|social|societal|social implications?|sociology|sociological|science and technology studies|public opinion|pedagogy|philosophy|history of science|legal studies|governance|policy analysis|public engagement)\b", re.I)


def _adjust_b1_score(rec: dict, score: float) -> float:
    flags = _b1_rank_flags(rec)
    rec["b1_rank_flags"] = flags
    text = (rec.get("title") or "") + " " + (rec.get("abstract") or "")
    if B1_RIBOSOME_RE.search(text):
        # 翻译调控以核糖体机制为核心
        score *= 1.08
    if flags["direct_struct"]:
        # 与核糖体结构直接相关：优先；但若只是有限结构增量则降权
        score *= 1.12
        score *= 1.10 if (flags["high_res"] or flags["new_factor"] or flags["mechanism"]) else 0.78
    elif flags["high_res"] or flags["new_factor"] or flags["mechanism"]:
        # 机制创新/机制明确/新因子/极高分辨率是翻译调控的重点
        score *= 1.08
    title = rec.get("title") or ""
    if B1_DISEASE_TITLE_RE.search(title) and not B1_BASIC_TITLE_RE.search(title):
        # 只与疾病/临床相关、缺少基础机制信号的条目降低优先级
        score *= 0.75
    return score


def classify_b4(rec: dict) -> dict:
    text = ((rec.get("title") or "") + " " + (rec.get("abstract") or "")).lower()
    stress = [t for t in ("stress", "heat shock", "oxidative stress", "er stress", "unfolded protein response",
                          "integrated stress response", "osmotic stress", "starvation", "hypoxia",
                          "proteostasis", "stress granule", "dna damage", "upr", "eif2", "gcn2",
                          "perk", "ire1", "atf4") if t in text]
    trans = [t for t in ("translation", "ribosome", "ribosomal", "trna", "polysome",
                         "translation initiation", "translation elongation", "translation termination",
                         "translation regulation", "ribosome profiling", "ribosome quality control",
                         "translation factor") if t in text]
    if not stress or not trans:
        return {"ok": False, "reason": "no_priority_match"}
    return {"ok": True, "priority": "B4-core",
            "matched": {"stress": stress, "translation": trans},
            "signals": [], "n_hits": len(stress) + len(trans)}


B5_HIB_TERMS = ("hibernation", "dormancy", "dormant", "raia", "yfia", "hpf", "rmf",
                "stm1", "balon", "serz", "hibernation factor", "dormancy factor")
B5_STRONG_RE = re.compile(
    r"ribosom\w*\s+(?:hibernation|dormancy)\b|"
    r"(?:hibernation|dormancy)\s+(?:of\s+)?ribosom\w*|"
    r"(?:dormant|hibernating)\s+ribosom\w*|"
    r"(?:hibernation|dormancy)\s+factors?\b|"
    r"hibernation[- ]promoting\s+factor\b|"
    r"100\s*s\s+ribosom\w*|"
    r"\b(?:raia|yfia|hpf|rmf|stm1|balon|serz)\b.{0,120}\bribosom\w*|"
    r"\bribosom\w*\b.{0,120}\b(?:raia|yfia|hpf|rmf|stm1|balon|serz)\b",
    re.I | re.S,
)


def classify_b5(rec: dict) -> dict:
    text = ((rec.get("title") or "") + " " + (rec.get("abstract") or "")).lower()
    if not re.search(r"ribosom|ribosomal", text):
        return {"ok": False, "reason": "no_priority_match"}
    if not B5_STRONG_RE.search(text):
        return {"ok": False, "reason": "no_strong_hibernation_context"}
    hits = [t for t in B5_HIB_TERMS if t in text]
    return {"ok": True, "priority": "B5-core", "matched": {"hibernation": hits},
            "signals": ["strong-ribosome-hibernation"], "n_hits": len(hits)}


def load_b2_rules() -> dict:
    cfg = load_yaml("domains.yml")
    b2 = next(d for d in cfg["domains"] if d["id"] == "B2")
    inc = b2.get("include_core") or {}
    flat = {}
    for k, v in inc.items():
        if isinstance(v, list):
            flat[k] = [t.lower() for t in v]
    nov = b2.get("novelty_slot") or {}
    nov_flat = []
    for k, v in nov.items():
        if k == "daily_quota":
            continue
        if isinstance(v, list):
            nov_flat += [t.lower() for t in v]
        elif isinstance(v, dict):
            nov_flat += [t.lower() for t in (v.get("terms") or [])]
    return {"flat": flat, "novelty": nov_flat, "exclude": [t.lower() for t in b2.get("exclude", [])]}


NONARTICLE_TITLE = re.compile(
    r"^\s*(corrigendum|erratum|retraction|retracted|retraction note|correction|author correction|"
    r"publisher correction|expression of concern|editorial|comment|commentary|reply|letter|"
    r"perspective|opinion|viewpoint|news and views|news|book review|interview|feature|"
    r"podcast|video|correspondence|review)\b", re.I)
NONRESEARCH_PUBTYPES = (
    "news", "editorial", "comment", "letter", "review", "perspective", "opinion",
    "viewpoint", "correspondence", "correction", "erratum", "retract", "book",
    "interview", "feature", "podcast", "video",
)


def _nonresearch_reason(rec: dict) -> str:
    """返回非研究型条目的原因；空字符串表示允许进入学术筛选。"""
    if NONARTICLE_TITLE.match(rec.get("title") or ""):
        return "nonarticle-title"
    pt = (rec.get("pub_type") or "").lower()
    for bad in NONRESEARCH_PUBTYPES:
        if bad in pt:
            return "nonresearch-pubtype:" + bad
    if ETHICS_SOCIAL_RE.search((rec.get("title") or "") + " " + (rec.get("abstract") or "")):
        return "ethical-social"
    return ""
NOVELTY_EVIDENCE = (
    "mechanism", "we show", "we demonstrate", "we found", "we report", "mice", "mouse",
    "in vivo", "in vitro", "patient", "clinical trial", "knockout", "rescue", "restore",
    "transplant", "editing", "delivery", "functional", "assay", "model",
)
NOVELTY_FORMULATION = re.compile(
    r"nanomicelle|micelle|liposome|nanogel|hydrogel|nanoparticle|nanomedicine|prodrug", re.I)
NOVELTY_TRANSFER_OK = ("mitochondrial transfer", "mitochondrial transplantation",
                       "mitochondrial donation", "mitochondrial replacement")


def classify_b2(rec: dict, rules: dict) -> dict:
    title = (rec.get("title") or "").lower()
    abstract = (rec.get("abstract") or "").lower()
    text = title + " " + abstract
    for bad in rules["exclude"]:
        if _hit(bad, text):
            return {"ok": False, "reason": "excluded:" + bad}
    matched, n_hits, title_core_hits = {}, 0, 0
    for group, terms in rules["flat"].items():
        hits = [t for t in terms if _hit(t, text)]
        t_hits = [t for t in hits if _hit(t, title)]
        if hits:
            matched[group] = hits
            n_hits += len(hits)
            title_core_hits += len(t_hits)
    nov_title = [t for t in rules["novelty"] if _hit(t, title)]
    nov_text = [t for t in rules["novelty"] if _hit(t, text)]
    if title_core_hits > 0:
        if nov_title:
            matched["novelty"] = nov_title
            n_hits += len(nov_title)
        return {"ok": True, "priority": "B2-core", "matched": matched, "signals": [], "n_hits": n_hits}
    # 新奇方向：必须在标题直接命中，并有实验/机制证据；避免仅摘要顺带提到被误收
    if not nov_title:
        return {"ok": False, "reason": "no_priority_match"}
    if NOVELTY_FORMULATION.search(title) and not any(k in title for k in NOVELTY_TRANSFER_OK):
        return {"ok": False, "reason": "novelty_formulation"}
    ev = [e for e in NOVELTY_EVIDENCE if e in text]
    if not ev:
        return {"ok": False, "reason": "novelty_no_evidence"}
    matched["novelty"] = nov_title
    return {"ok": True, "priority": "B2-novelty", "matched": matched,
            "signals": ["evidence:" + ev[0]], "n_hits": len(nov_title)}


def _brief(rec: dict, domain: str = "", reason: str = "") -> dict:
    return {
        "title": rec.get("title") or "",
        "authors": rec.get("authors") or "",
        "affiliation": rec.get("affiliation") or rec.get("corresponding_institution") or "",
        "source": rec.get("journal") or rec.get("source") or "",
        "pub_date": rec.get("pub_date") or "",
        "url": rec.get("url") or "",
        "doi": rec.get("doi") or "",
        "domain": rec.get("domain") or domain,
        "is_preprint": bool(rec.get("is_preprint")),
        "reason": reason,
    }


def _screen_simple(records: list, domain: str, top_n: int) -> tuple[list, dict]:
    journals = load_journals()
    adm = (load_yaml("scoring.yml") or {}).get("admission") or {}
    min_score = float(adm.get("min_score", 0.30))
    if domain == "B5":
        min_score = 0.0  # 核糖体休眠栏全量展示已发表相关文章
    conn = db()
    recent_rows = conn.execute(
        "SELECT title FROM items WHERE first_seen < datetime('now','-1 day')").fetchall()
    recent = [tokens(r["title"]) for r in recent_rows]
    sent = {r[0] for r in conn.execute(
        "SELECT id FROM items WHERE selected=1 AND date(first_seen) < date('now') "
        "AND first_seen >= datetime('now','-7 day')")}
    if domain == "B5":
        sent = set()
    rules = load_b1_rules() if domain == "B1" else load_b2_rules()
    stats = {"received": len(records), "dropped_excluded": 0, "dropped_no_match": 0,
             "dropped_admission": 0, "dropped_source": 0, "dropped_low_score": 0,
             "duplicate": 0, "already_sent": 0, "kept": 0, "selected": 0}
    detail = {k: [] for k in ("received", "kept", "selected", "dropped_no_anchor",
                               "dropped_no_match", "dropped_admission", "dropped_insitu")}
    detail["received"] = [_brief(r, domain) for r in records]
    seen_fp, seen_doi, kept = set(), set(), []
    for rec in records:
        bad = _nonresearch_reason(rec)
        if bad:
            stats["dropped_excluded"] += 1
            continue
        if domain == "B1":
            v = classify_b1(rec, rules)
        elif domain == "B2":
            v = classify_b2(rec, rules)
        elif domain == "B5":
            v = classify_b5(rec)
        else:
            v = classify_b4(rec)
        if not v["ok"]:
            if v["reason"].startswith("excluded"):
                stats["dropped_excluded"] += 1
            elif v["reason"] == "no_priority_match":
                stats["dropped_no_match"] += 1
                detail["dropped_no_match"].append(_brief(rec, domain, v["reason"]))
            else:
                stats["dropped_admission"] += 1
                detail["dropped_admission"].append(_brief(rec, domain, v["reason"]))
            continue
        fp = fingerprint(rec["title"])
        if fp in sent:
            stats["already_sent"] += 1
            continue
        doi = (rec.get("doi") or "").lower()
        if fp in seen_fp or (doi and doi in seen_doi):
            stats["duplicate"] += 1
            continue
        sw, tier = source_weight(rec, journals)
        if sw <= 0:
            stats["dropped_source"] += 1
            continue
        seen_fp.add(fp)
        if doi:
            seen_doi.add(doi)
        rel = min(1.10, 0.55 + 0.10 * v["n_hits"])
        if v["priority"] in ("B1-hibernation", "B2-novelty"):
            rel *= 1.25
        score = rel * sw * novelty(rec["title"], recent) * 1.2
        if domain == "B1":
            score = _adjust_b1_score(rec, score)
        rec.update(v)
        rec["tier"] = tier
        rec["domain"] = domain
        rec["score"] = score
        kept.append(rec)
    kept.sort(key=lambda r: r["score"], reverse=True)
    before = len(kept)
    kept = [r for r in kept if r["score"] >= min_score]
    stats["dropped_low_score"] = before - len(kept)
    picked, authors = [], {}
    for rec in kept:
        akey = (rec["authors"].split(",")[0].strip().lower() if rec["authors"] else "")
        if domain != "B5" and akey and authors.get(akey, 0) >= 2:
            continue
        picked.append(rec)
        if akey:
            authors[akey] = authors.get(akey, 0) + 1
        if len(picked) >= top_n:
            break
    # B1 物种不漏检：若高分候选已存在，保留植物/原核/其他真核各至少一条（不降低翻译相关准入）
    if domain == "B1":
        for tag in ("植物", "原核", "其他真核"):
            if any(tag in (r.get("species") or []) for r in picked):
                continue
            cand = next((r for r in kept if tag in (r.get("species") or []) and r not in picked), None)
            if not cand:
                continue
            replace_idx = None
            for idx in range(len(picked) - 1, -1, -1):
                if "人源" not in (picked[idx].get("species") or []):
                    replace_idx = idx
                    break
            if replace_idx is None and picked:
                replace_idx = len(picked) - 1
            if replace_idx is not None:
                picked[replace_idx] = cand
        picked = _ensure_preprint_slots(picked, kept)
    stats["kept"] = len(kept)
    stats["selected"] = len(picked)
    detail["kept"] = [_brief(r, domain, r.get("priority", "")) for r in kept]
    detail["selected"] = [_brief(r, domain, r.get("priority", "")) for r in picked]
    stats["_detail"] = detail
    return picked, stats


def screen(records: list, *, domain: str = "B3", domain_boost: float = 1.3,
           top_n: int = 10) -> tuple[list, dict]:
    if domain != "B3":
        return _screen_simple(records, domain, top_n)
    conf = load_b3_rules()
    journals = load_journals()
    adm = (load_yaml("scoring.yml") or {}).get("admission") or {}
    min_score = float(adm.get("min_score", 0.30))
    max_daily = int(adm.get("max_daily", top_n))
    top_n = min(top_n, max_daily)
    conn = db()

    # 新颖度基线：只与"昨天之前"入库的条目比较，保证同一天重跑结果稳定
    recent_rows = conn.execute(
        "SELECT title FROM items WHERE first_seen < datetime('now','-1 day')").fetchall()
    recent = [tokens(r["title"]) for r in recent_rows]

    stats = {"received": len(records), "dropped_excluded": 0, "dropped_no_anchor": 0,
             "dropped_no_match": 0, "dropped_admission": 0, "dropped_insitu": 0,
             "dropped_source": 0, "dropped_low_score": 0, "dropped_no_app": 0,
             "duplicate": 0, "already_sent": 0}
    detail = {k: [] for k in ("received", "kept", "selected", "dropped_no_anchor",
                               "dropped_no_match", "dropped_admission", "dropped_insitu")}
    detail["received"] = [_brief(r, "B3") for r in records]

    # 近 7 天已推送过的条目不再重复推送（当天重跑不受影响，保证结果可复现）
    sent = {r[0] for r in conn.execute(
        "SELECT id FROM items WHERE selected=1 AND date(first_seen) < date('now') "
        "AND first_seen >= datetime('now','-7 day')")}

    seen_fp, seen_doi, kept = set(), set(), []
    for rec in records:
        bad = _nonresearch_reason(rec)
        if bad:
            stats["dropped_excluded"] += 1
            continue
        v = classify(rec, conf)
        if not v["ok"]:
            if v["reason"].startswith("excluded"):
                stats["dropped_excluded"] += 1
            elif v["reason"] == "no_anchor":
                stats["dropped_no_anchor"] += 1
                detail["dropped_no_anchor"].append(_brief(rec, "B3", v["reason"]))
            elif v["reason"] == "no_priority_match":
                stats["dropped_no_match"] += 1
                detail["dropped_no_match"].append(_brief(rec, "B3", v["reason"]))
            elif v["reason"].startswith("insitu_"):
                stats["dropped_insitu"] += 1
                detail["dropped_insitu"].append(_brief(rec, "B3", v["reason"]))
            elif v["reason"] == "no_application":
                stats["dropped_no_app"] += 1
            else:
                stats["dropped_admission"] += 1
                detail["dropped_admission"].append(_brief(rec, "B3", v["reason"]))
            continue
        fp = fingerprint(rec["title"])
        if fp in sent:
            stats["already_sent"] += 1
            continue
        doi = (rec.get("doi") or "").lower()
        if fp in seen_fp or (doi and doi in seen_doi):
            stats["duplicate"] += 1
            continue
        sw, tier = source_weight(rec, journals)
        if sw <= 0:
            stats["dropped_source"] += 1
            continue
        seen_fp.add(fp)
        if doi:
            seen_doi.add(doi)

        rec.update(v)
        rec["tier"] = tier
        rec["domain"] = "B3"
        boost = 1.25 if v.get("translation_related") else 1.0
        rec["score"] = (relevance(v) * sw * novelty(rec["title"], recent)
                        * tech_value(v["signals"]) * domain_boost * boost)
        # RNA 结构/LLM 结构建模作为 P0 候选保留，但 RNA 结构相关权重较低
        full_text = ((rec.get("title") or "") + " " + (rec.get("abstract") or ""))
        if RNA_STRUCT_RE.search(full_text):
            rec["rna_structure_flag"] = True
            rec["score"] *= 0.65
        kept.append(rec)

    kept.sort(key=lambda r: r["score"], reverse=True)
    before = len(kept)
    kept = [r for r in kept if r["score"] >= min_score]
    stats["dropped_low_score"] = before - len(kept)
    detail["kept"] = [_brief(r, "B3", r.get("priority", "")) for r in kept]

    # 多样性：同通讯作者 <=2，同 bucket <=3，P0 两类各保 1
    picked, bucket_count, author_count = [], {}, {}
    for rec in kept:
        bucket = rec["priority"]
        if bucket_count.get(bucket, 0) >= 6:
            continue
        akey = (rec["authors"].split(",")[0].strip().lower() if rec["authors"] else "")
        if akey and author_count.get(akey, 0) >= 2:
            continue
        picked.append(rec)
        bucket_count[bucket] = bucket_count.get(bucket, 0) + 1
        if akey:
            author_count[akey] = author_count.get(akey, 0) + 1
        if len(picked) >= top_n:
            break
    picked = _ensure_preprint_slots(picked, kept)

    stats["kept"] = len(kept)
    stats["selected"] = len(picked)
    detail["selected"] = [_brief(r, "B3", r.get("priority", "")) for r in picked]
    stats["_detail"] = detail
    return picked, stats


def persist(records: list, selected: list) -> None:
    conn = db()
    sel_ids = {r["title"] for r in selected}
    for r in records:
        conn.execute(
            """INSERT OR REPLACE INTO items
               (id, domain, source, external_id, doi, title, abstract, journal, pub_date,
                pub_type, url, authors, priority, matched, tech_signals, tier, score,
                selected, first_seen)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))""",
            (fingerprint(r["title"]), r.get("domain", "B3"), r["source"], r["external_id"], r["doi"], r["title"],
             r["abstract"][:4000], r["journal"], r["pub_date"], r["pub_type"], r["url"],
             r["authors"], r.get("priority"), ",".join(r.get("matched", {}).get(r.get("priority"), [])),
             ",".join(r.get("signals", [])), r.get("tier"), r.get("score"), 1 if r["title"] in sel_ids else 0))
    conn.commit()
