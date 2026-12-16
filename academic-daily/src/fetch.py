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
    'OR "cryo-electron" OR "electron cryo-microscopy" OR "RNA tertiary structure" '
    'OR "RNA 3D structure" OR "RNA structure prediction" OR "RNA tertiary ensembles" '
    'OR "chemical probing" OR "chemical reactivity" OR "LLM-guided" OR "LLM agent" '
    'OR "large language model")'
)


TERMS_B4 = (
    '(("stress response" OR stress OR "heat shock" OR "oxidative stress" OR "ER stress" OR '
    '"unfolded protein response" OR "integrated stress response" OR "osmotic stress" OR starvation OR '
    'hypoxia OR proteostasis OR "stress granule" OR "DNA damage" OR UPR OR eIF2 OR GCN2 OR PERK OR IRE1 OR ATF4) '
    'AND (translation OR ribosome OR ribosomal OR tRNA OR polysome OR "translation initiation" OR '
    '"translation elongation" OR "translation termination" OR "translation regulation" OR "ribosome profiling" OR '
    '"ribosome quality control" OR "translation factor"))'
)


TERMS_B5 = (
    '(("ribosome hibernation" OR "ribosome dormancy" OR "hibernating ribosome" OR '
    '"dormant ribosome" OR "100S ribosome" OR "hibernation factor" OR "dormancy factor" OR '
    '"ribosome hibernation factor" OR RaiA OR YfiA OR HPF OR RMF OR Stm1 OR Balon OR SerZ) OR '
    '(ribosome AND (hibernation OR dormancy OR dormant OR hibernating)))'
)


def _epmc_affiliation(it: dict) -> str:
    affs = []
    for a in ((it.get("authorList") or {}).get("author") or []):
        for aa in ((a.get("authorAffiliationDetailsList") or {}).get("authorAffiliation") or []):
            v = (aa.get("affiliation") or "").strip()
            if v:
                affs.append(v)
    if affs:
        return affs[-1]
    return (it.get("affiliation") or "").strip()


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
        "affiliation": _epmc_affiliation(it),
        "url": url,
        "is_preprint": src == "PPR",
        "cited_by": int(it.get("citedByCount") or 0),
    }


def fetch_europepmc(days: int = 4, limit: int = 300, terms: str | None = None,
                    domain: str = "B3", preprints_only: bool = False) -> list[dict]:
    s = session()
    base_terms = terms or TERMS_B3
    q = f"{base_terms} AND (FIRST_PDATE:[{_from(days)} TO {_to()}])"
    if preprints_only:
        q += " AND SRC:PPR"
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


# PubMed 直接检索（作为 Europe PMC 的补充，按 PMID/DOI 在后续统一去重）
PUBMED_ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"


def _pubmed_date_element(el) -> str:
    if el is None:
        return ""
    y = (el.findtext("Year") or "").strip()
    if not y:
        return ""
    m = (el.findtext("Month") or "").strip()
    d = (el.findtext("Day") or "").strip()
    months = {x: i for i, x in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
    mm = months.get(m[:3].lower(), None)
    if mm is None:
        try:
            mm = int(m)
        except Exception:  # noqa: BLE001
            mm = 1
    dd = int(d) if d.isdigit() else 1
    return f"{y}-{mm:02d}-{dd:02d}"


def _pubmed_date(art) -> str:
    # Prefer online publication date (ArticleDate / History epublish) over future issue date.
    for el in art.findall("./MedlineCitation/Article/ArticleDate"):
        val = _pubmed_date_element(el)
        if val:
            return val
    for el in art.findall("./PubmedData/History/PubMedPubDate"):
        status = (el.get("PubStatus") or "").lower()
        if status in ("epublish", "electronic", "pubmed"):
            val = _pubmed_date_element(el)
            if val:
                return val
    return _pubmed_date_element(art.find(".//Journal/JournalIssue/PubDate"))


def fetch_pubmed(days: int = 5, limit: int = 100, terms: str | None = None,
                 domain: str = "B3") -> list[dict]:
    s = session()
    q = f"({terms or TERMS_B3}) AND (\"last {days} days\"[PDat])"
    r = get(s, PUBMED_ESEARCH, params={
        "db": "pubmed", "term": q, "retmax": limit, "retmode": "json",
        "sort": "pub+date", "tool": "biomed-daily"}, timeout=40)
    ids = ((r.json().get("esearchresult") or {}).get("idlist") or [])
    if not ids:
        return []
    r2 = get(s, PUBMED_EFETCH, params={
        "db": "pubmed", "id": ",".join(ids), "retmode": "xml",
        "tool": "biomed-daily"}, timeout=60)
    root = ET.fromstring(r2.content)
    out = []
    for art in root.findall(".//PubmedArticle"):
        title_el = art.find("./MedlineCitation/Article/ArticleTitle")
        title = re.sub(r"\s+", " ", "".join(title_el.itertext()) if title_el is not None else "").strip()
        if not title:
            continue
        abst = []
        for ae in art.findall("./MedlineCitation/Article/Abstract/AbstractText"):
            txt = "".join(ae.itertext()).strip()
            if txt:
                label = ae.get("Label")
                abst.append((label + ": " if label else "") + txt)
        journal = art.findtext("./MedlineCitation/Article/Journal/Title") or ""
        pmid = art.findtext("./MedlineCitation/PMID") or ""
        doi = ""
        for eid in art.findall("./MedlineCitation/Article/ELocationID"):
            if (eid.get("EIdType") or "").lower() == "doi":
                doi = (eid.text or "").strip()
                break
        if not doi:
            for aid in art.findall("./PubmedData/ArticleIdList/ArticleId"):
                if (aid.get("IdType") or "").lower() == "doi":
                    doi = (aid.text or "").strip()
                    break
        authors = []
        affs = []
        for au in art.findall("./MedlineCitation/Article/AuthorList/Author"):
            ln = (au.findtext("LastName") or "").strip()
            ini = (au.findtext("Initials") or "").strip()
            coll = (au.findtext("CollectiveName") or "").strip()
            if coll:
                authors.append(coll)
            elif ln:
                authors.append((ln + " " + ini).strip())
            for af in au.findall("./AffiliationInfo/Affiliation"):
                v = (af.text or "").strip()
                if v:
                    affs.append(v)
        ptypes = [x.text or "" for x in art.findall("./MedlineCitation/Article/PublicationTypeList/PublicationType")]
        ptype = "; ".join(ptypes)
        rec = {
            "source": "pubmed", "external_id": pmid, "doi": doi, "title": title,
            "abstract": " ".join(abst), "journal": journal, "pub_date": _pubmed_date(art),
            "pub_type": ptype, "authors": ", ".join(authors),
            "affiliation": affs[-1] if affs else "",
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
            "is_preprint": "preprint" in ptype.lower(), "cited_by": 0,
            "domain": domain,
        }
        if rec["title"] and rec["abstract"]:
            out.append(rec)
    log(f"pubmed[{domain}]: {len(out)} records")
    return out[:limit]


ARXIV_QUERY = ('(abs:"cryo-EM" OR abs:"cryo-ET" OR abs:"cryo-electron" OR abs:"subtomogram" '
               'OR abs:"cryoDRGN" OR abs:"particle picking" OR abs:"single-particle" '
               'OR abs:"electron cryo-microscopy" OR abs:"cryo-FIB" OR abs:"MicroED" '
               'OR abs:"cryoSPARC" OR abs:"RELION" OR abs:"3D variability" OR abs:"helical reconstruction" '
               'OR abs:"tomogram segmentation" OR abs:"AlphaFold" OR abs:"foundation model" '
               'OR abs:"deep learning" OR abs:"diffusion model" OR abs:"RNA tertiary structure" '
               'OR abs:"RNA 3D structure" OR abs:"RNA structure prediction" OR abs:"chemical probing" '
               'OR abs:"LLM-guided" OR abs:"LLM agent" OR abs:"large language model")')
ARXIV_NS = {"a": "http://www.w3.org/2005/Atom"}


def fetch_arxiv(limit: int = 300) -> list[dict]:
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
