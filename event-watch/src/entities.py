"""跨语言实体锚点：用于重要事件的跨语种合并（人物/地名/会议名别名表）。"""
from __future__ import annotations

import re

# 每个 canonical anchor 对应多语言别名；拉丁词用词边界匹配，其他文字用子串
ANCHOR_ALIASES = {
    "g20": ["g20", "g-20", "二十国集团", "二十國集團", "g20 summit", "g20サミット", "g20峰会"],
    "g7": ["g7", "g-7", "七国集团", "G7サミット"],
    "nato": ["nato", "北约", "北約", "нато", "الناتو", "ナトー"],
    "un": ["united nations", " un ", "联合国", "聯合國", "оон", "الأمم المتحدة", "国連"],
    "trump": ["trump", "特朗普", "川普", "трамп", "ترامب", "トランプ", "트럼프"],
    "putin": ["putin", "普京", "浦亭", "путин", "بوتين", "プーチン", "푸틴"],
    "xi": ["xi jinping", "习近平", "習近平", "си цзиньпин", "شي جين بينغ", "習近平総書記"],
    "zelensky": ["zelensky", "zelenskyy", "泽连斯基", "澤連斯基", "зеленск", "زيلينسكي", "ゼレンスキー", "젤렌스키"],
    "netanyahu": ["netanyahu", "内塔尼亚胡", "内塔尼亞胡", "נתניהו", "نتنياهو", "ネタニヤフ", "네타냐후"],
    "macron": ["macron", "马克龙", "馬克龍", "макрон", "ماكرون", "マクロン", "마크롱"],
    "starmer": ["starmer", "斯塔默", "стармер", "スターマー", "스타머"],
    "meloni": ["meloni", "梅洛尼", "мелони", "ميلوني", "メローニ", "멜로니"],
    "israel": ["israel", "israeli", "以色列", "إسرائيل", "اسرائيل", "イスラエル", "이스라엘", "israël"],
    "iran": ["iran", "iranian", "伊朗", "إيران", "ايران", "イラン", "이란", "irán"],
    "gaza": ["gaza", "加沙", "غزة", "ガザ", "가자"],
    "hamas": ["hamas", "哈马斯", "哈馬斯", "حماس", "ハマス", "하마스"],
    "hezbollah": ["hezbollah", "hizbollah", "真主党", "真主黨", "حزب الله", "ヒズボラ", "헤즈볼라"],
    "lebanon": ["lebanon", "黎巴嫩", "لبنان", "レバノン", "레바논"],
    "syria": ["syria", "叙利亚", "敘利亞", "سوريا", "シリア", "시리아"],
    "yemen": ["yemen", "也门", "也門", "اليمن", "イエメン", "예멘"],
    "houthi": ["houthi", "houthis", "胡塞", "الحوثي", "フーシ", "후티"],
    "saudi": ["saudi", "saudi arabia", "沙特", "السعودية", "サウジ", "사우디"],
    "ukraine": ["ukraine", "ukrainian", "乌克兰", "烏克蘭", "украин", "أوكرانيا", "ウクライナ", "우크라이나"],
    "russia": ["russia", "russian", "俄罗斯", "俄羅斯", "росси", "روسيا", "ロシア", "러시아"],
    "hormuz": ["hormuz", "霍尔木兹", "霍爾木茲", "هرمز", "ホルモズ", "호르무즈"],
    "red_sea": ["red sea", "红海", "紅海", "البحر الأحمر", "紅海", "홍해"],
}

PERSON_ANCHORS = {"trump", "putin", "xi", "zelensky", "netanyahu", "macron", "starmer", "meloni"}
PLACE_ANCHORS = {"israel", "iran", "gaza", "lebanon", "syria", "yemen", "saudi", "ukraine", "russia", "hormuz", "red_sea"}
EVENT_ANCHORS = {"g20", "g7", "nato", "un"}

_LATIN = re.compile(r"^[a-z0-9\-\s]+$")


def _hit(alias: str, text: str) -> bool:
    a = alias.strip().lower()
    if not a:
        return False
    if _LATIN.match(a):
        return re.search(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])", text) is not None
    return a in text


def entity_anchors(text: str) -> set[str]:
    t = (text or "").lower()
    out = set()
    for key, aliases in ANCHOR_ALIASES.items():
        if any(_hit(a, t) for a in aliases):
            out.add(key)
    return out


def should_merge_anchors(a: set[str], b: set[str]) -> bool:
    shared = a & b
    if not shared:
        return False
    if len(shared) >= 2 and len(shared & PERSON_ANCHORS) >= 2:
        return True
    if len(shared) >= 3 and (shared - PLACE_ANCHORS):
        return True
    if len(shared) >= 4:
        return True
    return False
