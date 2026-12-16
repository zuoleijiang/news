"""æŠ“å–å±‚ï¼šEurope PMCï¼ˆæœŸåˆŠ + é¢„å°æœ¬ï¼‰+ arXivï¼ˆç‰©ç†/CS ç®—æ³•é¢„å°æœ¬ï¼‰ã€‚"""
from __future__ import annotations

import re
import time
from datetime import datetime
from xml.etree import ElementTree as ET

from .common import get, log, session

EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

# B3 æ£€ç´¢å¼ï¼šåŽŸä½ / AI å·¥å…· / æ–¹æ³•å­¦ã€‚ç¡¬ä»¶è¯å•åˆ—ï¼Œé¿å…æ·¹æ²¡ç»“æžœã€‚
TERMS_B1 = (
    '("translation initiation" OR "translation elongation" OR "translation termination" OR '
    '"translation regulation" OR ribosome OR ribosomal OR polysome OR tRNA OR "eIF2" OR "eIF3" OR '
    '"eIF4E" OR "eIF4G" OR "4E-BP" OR "eEF1" OR "eEF2" OR GCN2 OR uORF OR IRES OR frameshifting OR '
    '"ribosome profiling" OR "Ribo-seq" OR "ribosome rescue" OR "ribosome quality control" OR '
    '"ribosome collision" OR "ribosome heterogeneity" OR "specialized ribosome" OR '
    '"chloroplast ribosome" OR "plastid ribosome" OR "chloroplast translation" OR "plastid translation" OR '
    '"plant translation" OR "bacterial translation" OR "archaeal translation" OR "trypanosome translation" OR '
    '"plasmodium translation" OR '
    '"ribosome hibernation" OR "hibernation factor" OR "dormancy factor" OR "ribosome dormancy" OR '
    'RaiA OR YfiA OR HPF OR RMF OR Stm1 OR Balon OR SerZ OR "stop codon readthrough" OR '
    '"ribosome quality control" OR "no-go decay" OR "translation factor")'
)
TERMS_B2 = (
    '(mitoribosome OR "mitochondrial ribosome" OR "mitoribosome assembly" OR '
    '"mitoribosome quality control" OR "mitoribosome structure" OR "mitochondrial translation" OR '
    '"mt-mRNA" OR "mt-tRNA" OR mtIF2 OR mtIF3 OR mtEFTu OR mtEFG1 OR mtRF1 OR MTRFR OR C12orf65 OR '
    '"mitochondrial codon usage" OR "mitochondrial transfer" OR "mitochondrial transplantation" OR '
    '"tunneling nanotubes" OR MitoCeption OR "extracellular mitochondria" OR '
    '"mitochondria in extracellular vesicles" OR "mitochondrial replacement therapy" OR '
    '"mtDNA editing" OR mitoTALEN OR mitoZFN OR DdCBE OR "TALE-linked deaminase" OR '
    '"mitochondrial medicine" OR "mitochondria-targeted delivery" OR "circulating mtDNA" OR '
    '"mtDNA release" OR "cGAS-STING mitochondria")'
)

TERMS_B3 = (
    '("cryo-EM" OR "cryo-electron microscopy" OR "cryo-ET" OR "cryo-electron tomography" '
    'OR "subtomogram averaging" OR "in situ cryo-ET" OR "single-particle analysis" '
    'OR cryoDRGN OR "particle picking" OR "cryo-FIB" OR lamella OR "visual proteomics" '
    'OR "ModelAngelo" OR "3DFlex" OR "MicroED" OR "phase plate" OR "time-resolved cryo-EM" '
    'OR "cryo-electron" OR "electron cryo-microscopy")'
)


def _epmc_record(it: dict) -> dict | None:
    title = (it.get("title") or "").strip()
    if not title:
        return None
    ji = (it.get("journalInfo") or {}).get("journal") or {}
    journal = ji.get("title") or it.get("bookOrReportDetails", {}).get("publisher") or ""
    doi = it.get("doi") or ""
    src = it.get("source") or ""
    pmid = it.get("pmid") or ""
    ext = it.get("id") or ""
    if src == "PPR":
        url = f"https://europepmc.org/article/PPR/{ext}" if ext else (f"https://doi.org/{doi}" if doi else "")
    else:
        url = f"https://europepmc.org/article/{src}/{ext}" if ext else (f"https://doi.org/{doi}" if doi else "")
    return {
        "source": "europepmc",
        "external_id": ext,
        "doi": doi,
        "title": re.sub(r"\s+", " ", title),
        "abstract": re.sub(r"<[^>]+>", " ", it.get("abstractText") or "").strip(),
        "journal": journal,
        "pub_date": it.get("firstPublicationDate") or it.get("electronicPublicationDate") or "",
        "pub_type": ",".join((it.get("pubTypeList") or {}).get("pubType") or []),
        "authors": it.get("authorString") or "",
        "url": url,
        "is_preprint": src == "PPR",
        "cited_by": int(it.get("citedByCount") or 0),
    }


def fetch_europepmc(days: int = 4, limit: int = 300, terms: str | None = None,
                    domain: str = "B3") -> list[dict]:
    s = session()
    q = f"{terms or TERMS_B3} AND (FIRST_PDATE:[{_from(days)} TO {_to()}])"
    out, cursor, pages = [], "*", 0
    while len(out) < limit and pages < 6:
        params = {"query": q, "format": "json", "pageSize": 100,
                  "resultType": "core", "cursorMark": cursor,
                  "sort": "P_PDATE_D desc"}
        r = get(s, EPMC, params=params)
        d = r.json()
        recs = (d.get("resultList") or {}).get("result") or []
        if not recs:
            break
        for it in recs:
            rec = _epmc_record(it)
            if rec:
                rec["domain"] = domain
                out.append(rec)
        nxt = d.get("nextCursorMark")
        if not nxt or nxt == cursor:
            break
        cursor = nxt
        pages += 1
        time.sleep(0.5)
    log(f"europepmc[{domain}]: {len(out)} records (days={days})")
    return out[:limit]


ARXIV_QUERY = ('(abs:"cryo-EM" OR abs:"cryo-ET" OR abs:"cryo-electron" OR abs:"subtomogram" '
               'OR abs:"cryoDRGN" OR abs:"particle picking" OR abs:"single-particle" '
               'OR abs:"electron cryo-microscopy" OR abs:"cryo-FIB" OR abs:"MicroED")')
ARXIV_NS = {"a": "http://www.w3.org/2005/Atom"}


def fetch_arxiv(limit: int = 150) -> list[dict]:
    """æŒ‰æ‘˜è¦æ£€ç´¢ arXivï¼ˆä¸æŒ‰åˆ†ç±»éåŽ†ï¼‰ï¼Œå‘½ä¸­çŽ‡è¿œé«˜äºŽåˆ†ç±»å…œåº•ã€‚"""
    s = session()
    out = []
    try:
        r = get(s, "http://export.arxiv.org/api/query",
                params={"search_query": ARXIV_QUERY, "sortBy": "submittedDate",
                        "sortOrder": "descending", "max_results": limit})
    except Exception as e:  # noqa: BLE001
        log(f"arxiv failed: {e}")
        return out
    root = ET.fromstring(r.content)
    for e in root.findall("a:entry", ARXIV_NS):
        aid = (e.findtext("a:id", default="", namespaces=ARXIV_NS) or "").rsplit("/", 1)[-1]
        title = re.sub(r"\s+", " ", e.findtext("a:title", default="", namespaces=ARXIV_NS) or "").strip()
        summ = re.sub(r"\s+", " ", e.findtext("a:summary", default="", namespaces=ARXIV_NS) or "").strip()
        pub = (e.findtext("a:published", default="", namespaces=ARXIV_NS) or "")[:10]
        authors = ", ".join(a.findtext("a:name", default="", namespaces=ARXIV_NS)
                            for a in e.findall("a:author", ARXIV_NS))
        cats = [c.get("term") for c in e.findall("a:category", ARXIV_NS) if c.get("term")]
        if not title:
            continue
        out.append({
            "source": "arxiv", "external_id": aid, "doi": "",
            "title": title, "abstract": summ,
            "journal": "arXiv " + (cats[0] if cats else ""),
            "pub_date": pub, "pub_type": "Preprint", "authors": authors,
            "url": f"https://arxiv.org/abs/{aid}", "is_preprint": True, "cited_by": 0,
            "domain": "B3",
        })
    log(f"arxiv: {len(out)} records")
    return out


def _to() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _from(days: int) -> str:
    from datetime import timedelta
    return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- æŽ¨èä¸“é¡¹

def _clean(s: str, n: int = 260) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = re.sub(r"\s+", " ", s).strip()
    return s[:n] + ("â€¦" if len(s) > n else "")


def _txt(e, tag: str) -> str:
    return (e.findtext(tag) or "").strip()


def fetch_recommend(max_per_feed: int = 8) -> list[dict]:
    """å¹³å°æŽ¨èæ–‡ç« ï¼ˆè§£è¯»/è¯„è®º/å®žéªŒå®¤åŠ¨æ€ï¼‰ã€‚ä¸æŠ“å…¨æ–‡ï¼Œåªå–æ ‡é¢˜ã€é¦–æ®µã€é“¾æŽ¥ã€‚"""
    cfg = load_yaml("recommend.yml") or {}
    out, s = [], session()

    for f in cfg.get("feeds") or []:
        url, name = f.get("url"), f.get("name") or "feed"
        if not url:
            continue
        try:
            r = get(s, url, timeout=30)
            root = ET.fromstring(r.content)
        except Exception as e:  # noqa: BLE001
            log(f"recommend feed failed {name}: {e}")
            continue
        entries = root.findall(".//item") or root.findall(".//a:entry", ARXIV_NS)
        for e in entries[: max_per_feed]:
            if e.tag.endswith("item"):
                title, link = _txt(e, "title"), _txt(e, "link")
                desc, pub = _txt(e, "description"), _txt(e, "pubDate")
            else:
                title = (e.findtext("a:title", default="", namespaces=ARXIV_NS) or "").strip()
                lk = e.find("a:link", ARXIV_NS)
                link = lk.get("href", "") if lk is not None else ""
                desc = e.findtext("a:summary", default="", namespaces=ARXIV_NS) or ""
                pub = e.findtext("a:updated", default="", namespaces=ARXIV_NS) or ""
            if not title:
                continue
            out.append({"source": name, "title": _clean(title, 160), "url": link,
                        "summary": _clean(desc, 260), "published": pub[:19]})

    for m in cfg.get("manual") or []:
        if m.get("title"):
            out.append({"source": m.get("source") or "æ‰‹å·¥", "title": m["title"],
                        "url": m.get("url", ""), "summary": _clean(m.get("summary", ""), 260),
                        "published": ""})
    log(f"recommend: {len(out)} items")
    return out
