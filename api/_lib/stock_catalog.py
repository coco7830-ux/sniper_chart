# -*- coding: utf-8 -*-
"""
검증된 국내(KOSPI·KOSDAQ)·미국(S&P100·인기주·ETF)·코인 종목 사전 + 한글 초성/부분일치 검색
- 실시간 네이버·야후 자동완성과 결합해 오타·줄임말·초성 입력 시 정확한 공식 티커를 찾아줍니다.
"""
from universes import KR50_STOCKS, SP100_STOCKS

CHOSUNG_LIST = [
    "ㄱ", "ㄲ", "ㄴ", "ㄷ", "ㄸ", "ㄹ", "ㅁ", "ㅂ", "ㅃ", "ㅅ",
    "ㅆ", "ㅇ", "ㅈ", "ㅉ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ",
]


def to_chosung(text):
    out = []
    for ch in text:
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            out.append(CHOSUNG_LIST[(code - 0xAC00) // 588])
        elif not ch.isspace():
            out.append(ch.lower())
    return "".join(out)


def is_chosung_only(text):
    cleaned = text.replace(" ", "")
    return bool(cleaned) and all(ch in CHOSUNG_LIST for ch in cleaned)


# 국내 시총 상위 50 외에 자주 검색되는 주요 국내/미국/ETF/코인 종목 (실제 검증된 공식 코드)
EXTRA_CATALOG = [
    # 효성 계열
    {"ticker": "004800.KS", "name": "효성", "market": "KR", "exchange": "코스피", "sector": "지주"},
    {"ticker": "298040.KS", "name": "효성중공업", "market": "KR", "exchange": "코스피", "sector": "전력기기·중공업"},
    {"ticker": "298020.KS", "name": "효성티앤씨", "market": "KR", "exchange": "코스피", "sector": "섬유·화학"},
    {"ticker": "298000.KS", "name": "효성화학", "market": "KR", "exchange": "코스피", "sector": "화학"},
    {"ticker": "298050.KS", "name": "HS효성첨단소재", "market": "KR", "exchange": "코스피", "sector": "첨단소재", "aliases": ["효성첨단소재"]},
    {"ticker": "487570.KS", "name": "HS효성", "market": "KR", "exchange": "코스피", "sector": "지주"},

    # 신세계 / 유통 계열
    {"ticker": "004170.KS", "name": "신세계", "market": "KR", "exchange": "코스피", "sector": "유통·백화점"},
    {"ticker": "139480.KS", "name": "이마트", "market": "KR", "exchange": "코스피", "sector": "유통"},
    {"ticker": "031430.KS", "name": "신세계인터내셔날", "market": "KR", "exchange": "코스피", "sector": "패션·뷰티"},
    {"ticker": "031440.KS", "name": "신세계푸드", "market": "KR", "exchange": "코스피", "sector": "식품"},
    {"ticker": "035510.KS", "name": "신세계 I&C", "market": "KR", "exchange": "코스피", "sector": "IT서비스"},
    {"ticker": "069960.KS", "name": "현대백화점", "market": "KR", "exchange": "코스피", "sector": "유통"},
    {"ticker": "023530.KS", "name": "롯데쇼핑", "market": "KR", "exchange": "코스피", "sector": "유통"},
    {"ticker": "282330.KS", "name": "BGF리테일", "market": "KR", "exchange": "코스피", "sector": "편의점·유통"},
    {"ticker": "007070.KS", "name": "GS리테일", "market": "KR", "exchange": "코스피", "sector": "유통"},

    # LG 계열 추가
    {"ticker": "011070.KS", "name": "LG이노텍", "market": "KR", "exchange": "코스피", "sector": "전자부품"},
    {"ticker": "032640.KS", "name": "LG유플러스", "market": "KR", "exchange": "코스피", "sector": "통신"},
    {"ticker": "051900.KS", "name": "LG생활건강", "market": "KR", "exchange": "코스피", "sector": "화장품·생활"},
    {"ticker": "034220.KS", "name": "LG디스플레이", "market": "KR", "exchange": "코스피", "sector": "디스플레이"},
    {"ticker": "037560.KS", "name": "LG헬로비전", "market": "KR", "exchange": "코스피", "sector": "미디어"},

    # 삼성 계열 추가
    {"ticker": "005935.KS", "name": "삼성전자우", "market": "KR", "exchange": "코스피", "sector": "반도체"},
    {"ticker": "010140.KS", "name": "삼성중공업", "market": "KR", "exchange": "코스피", "sector": "조선"},
    {"ticker": "018260.KS", "name": "삼성에스디에스", "market": "KR", "exchange": "코스피", "sector": "IT서비스", "aliases": ["삼성SDS"]},
    {"ticker": "016360.KS", "name": "삼성증권", "market": "KR", "exchange": "코스피", "sector": "증권"},
    {"ticker": "029780.KS", "name": "삼성카드", "market": "KR", "exchange": "코스피", "sector": "금융"},
    {"ticker": "028050.KS", "name": "삼성E&A", "market": "KR", "exchange": "코스피", "sector": "엔지니어링", "aliases": ["삼성엔지니어링"]},
    {"ticker": "008770.KS", "name": "호텔신라", "market": "KR", "exchange": "코스피", "sector": "호텔·면세"},

    # SK 계열 추가
    {"ticker": "402340.KS", "name": "SK스퀘어", "market": "KR", "exchange": "코스피", "sector": "지주·반도체"},
    {"ticker": "326030.KS", "name": "SK바이오팜", "market": "KR", "exchange": "코스피", "sector": "바이오"},
    {"ticker": "302440.KS", "name": "SK바이오사이언스", "market": "KR", "exchange": "코스피", "sector": "바이오"},
    {"ticker": "011790.KS", "name": "SKC", "market": "KR", "exchange": "코스피", "sector": "소재"},
    {"ticker": "018670.KS", "name": "SK가스", "market": "KR", "exchange": "코스피", "sector": "에너지"},
    {"ticker": "001740.KS", "name": "SK네트웍스", "market": "KR", "exchange": "코스피", "sector": "상사·렌탈"},

    # 현대차 / HD현대 계열 추가
    {"ticker": "086280.KS", "name": "현대글로비스", "market": "KR", "exchange": "코스피", "sector": "물류"},
    {"ticker": "000720.KS", "name": "현대건설", "market": "KR", "exchange": "코스피", "sector": "건설"},
    {"ticker": "004020.KS", "name": "현대제철", "market": "KR", "exchange": "코스피", "sector": "철강"},
    {"ticker": "307950.KS", "name": "현대오토에버", "market": "KR", "exchange": "코스피", "sector": "소프트웨어"},
    {"ticker": "011760.KS", "name": "현대코퍼레이션", "market": "KR", "exchange": "코스피", "sector": "상사"},
    {"ticker": "267250.KS", "name": "HD현대", "market": "KR", "exchange": "코스피", "sector": "지주"},
    {"ticker": "010620.KS", "name": "HD현대미포", "market": "KR", "exchange": "코스피", "sector": "조선"},
    {"ticker": "042670.KS", "name": "HD현대인프라코어", "market": "KR", "exchange": "코스피", "sector": "건설기계"},
    {"ticker": "267270.KS", "name": "HD현대건설기계", "market": "KR", "exchange": "코스피", "sector": "건설기계"},

    # 한화 / 두산 / 포스코 / 방산 / 전력 / 원전
    {"ticker": "272210.KS", "name": "한화시스템", "market": "KR", "exchange": "코스피", "sector": "방산·우주"},
    {"ticker": "009830.KS", "name": "한화솔루션", "market": "KR", "exchange": "코스피", "sector": "태양광·화학"},
    {"ticker": "000880.KS", "name": "한화", "market": "KR", "exchange": "코스피", "sector": "지주"},
    {"ticker": "088350.KS", "name": "한화생명", "market": "KR", "exchange": "코스피", "sector": "보험"},
    {"ticker": "000150.KS", "name": "두산", "market": "KR", "exchange": "코스피", "sector": "지주·전자"},
    {"ticker": "241560.KS", "name": "두산밥캣", "market": "KR", "exchange": "코스피", "sector": "건설기계"},
    {"ticker": "454910.KS", "name": "두산로보틱스", "market": "KR", "exchange": "코스피", "sector": "로봇"},
    {"ticker": "003670.KS", "name": "포스코퓨처엠", "market": "KR", "exchange": "코스피", "sector": "2차전지소재"},
    {"ticker": "047050.KS", "name": "포스코인터내셔널", "market": "KR", "exchange": "코스피", "sector": "상사·에너지"},
    {"ticker": "022100.KS", "name": "포스코DX", "market": "KR", "exchange": "코스피", "sector": "IT·스마트팩토리"},
    {"ticker": "047810.KS", "name": "한국항공우주", "market": "KR", "exchange": "코스피", "sector": "방산·항공", "aliases": ["KAI"]},
    {"ticker": "006260.KS", "name": "LS", "market": "KR", "exchange": "코스피", "sector": "지주·전선"},
    {"ticker": "001440.KS", "name": "대한전선", "market": "KR", "exchange": "코스피", "sector": "전선"},
    {"ticker": "103590.KS", "name": "일진전기", "market": "KR", "exchange": "코스피", "sector": "전력기기"},
    {"ticker": "062040.KS", "name": "산일전기", "market": "KR", "exchange": "코스피", "sector": "변압기·전력"},
    {"ticker": "052690.KS", "name": "한전기술", "market": "KR", "exchange": "코스피", "sector": "원전"},
    {"ticker": "051600.KS", "name": "한전KPS", "market": "KR", "exchange": "코스피", "sector": "원전·정비"},
    {"ticker": "036460.KS", "name": "한국가스공사", "market": "KR", "exchange": "코스피", "sector": "유틸리티"},

    # 금융 / 증권 / 플랫폼 / 게임 / 엔터
    {"ticker": "323410.KS", "name": "카카오뱅크", "market": "KR", "exchange": "코스피", "sector": "은행"},
    {"ticker": "377300.KS", "name": "카카오페이", "market": "KR", "exchange": "코스피", "sector": "핀테크"},
    {"ticker": "024110.KS", "name": "기업은행", "market": "KR", "exchange": "코스피", "sector": "은행"},
    {"ticker": "006800.KS", "name": "미래에셋증권", "market": "KR", "exchange": "코스피", "sector": "증권"},
    {"ticker": "039490.KS", "name": "키움증권", "market": "KR", "exchange": "코스피", "sector": "증권"},
    {"ticker": "071050.KS", "name": "한국금융지주", "market": "KR", "exchange": "코스피", "sector": "금융"},
    {"ticker": "005940.KS", "name": "NH투자증권", "market": "KR", "exchange": "코스피", "sector": "증권"},
    {"ticker": "036570.KS", "name": "엔씨소프트", "market": "KR", "exchange": "코스피", "sector": "게임"},
    {"ticker": "251270.KS", "name": "넷마블", "market": "KR", "exchange": "코스피", "sector": "게임"},
    {"ticker": "263750.KQ", "name": "펄어비스", "market": "KR", "exchange": "코스닥", "sector": "게임"},
    {"ticker": "352820.KS", "name": "하이브", "market": "KR", "exchange": "코스피", "sector": "엔터"},
    {"ticker": "035900.KQ", "name": "JYP Ent.", "market": "KR", "exchange": "코스닥", "sector": "엔터", "aliases": ["JYP"]},
    {"ticker": "041510.KQ", "name": "에스엠", "market": "KR", "exchange": "코스닥", "sector": "엔터", "aliases": ["SM"]},
    {"ticker": "122870.KQ", "name": "와이지엔터테인먼트", "market": "KR", "exchange": "코스닥", "sector": "엔터", "aliases": ["YG"]},

    # 반도체 소부장 / 바이오 / 로봇 / 소비재
    {"ticker": "007660.KS", "name": "이수페타시스", "market": "KR", "exchange": "코스피", "sector": "반도체기판"},
    {"ticker": "058470.KQ", "name": "리노공업", "market": "KR", "exchange": "코스닥", "sector": "반도체부품"},
    {"ticker": "403870.KQ", "name": "HPSP", "market": "KR", "exchange": "코스닥", "sector": "반도체장비"},
    {"ticker": "039030.KQ", "name": "이오테크닉스", "market": "KR", "exchange": "코스닥", "sector": "반도체장비"},
    {"ticker": "036930.KQ", "name": "주성엔지니어링", "market": "KR", "exchange": "코스닥", "sector": "반도체장비"},
    {"ticker": "089030.KQ", "name": "테크윙", "market": "KR", "exchange": "코스닥", "sector": "반도체장비"},
    {"ticker": "277810.KQ", "name": "레인보우로보틱스", "market": "KR", "exchange": "코스닥", "sector": "로봇"},
    {"ticker": "128940.KS", "name": "한미약품", "market": "KR", "exchange": "코스피", "sector": "제약"},
    {"ticker": "000250.KQ", "name": "삼천당제약", "market": "KR", "exchange": "코스닥", "sector": "바이오"},
    {"ticker": "087010.KQ", "name": "펩트론", "market": "KR", "exchange": "코스닥", "sector": "바이오"},
    {"ticker": "145020.KQ", "name": "휴젤", "market": "KR", "exchange": "코스닥", "sector": "미용의료"},
    {"ticker": "214150.KQ", "name": "클래시스", "market": "KR", "exchange": "코스닥", "sector": "미용의료"},
    {"ticker": "214450.KQ", "name": "파마리서치", "market": "KR", "exchange": "코스닥", "sector": "바이오·미용"},
    {"ticker": "298380.KQ", "name": "에이비엘바이오", "market": "KR", "exchange": "코스닥", "sector": "바이오"},
    {"ticker": "066970.KS", "name": "엘앤에프", "market": "KR", "exchange": "코스피", "sector": "2차전지소재"},
    {"ticker": "348370.KQ", "name": "엔켐", "market": "KR", "exchange": "코스닥", "sector": "2차전지소재"},
    {"ticker": "004370.KS", "name": "농심", "market": "KR", "exchange": "코스피", "sector": "식품"},
    {"ticker": "271560.KS", "name": "오리온", "market": "KR", "exchange": "코스피", "sector": "식품"},
    {"ticker": "097950.KS", "name": "CJ제일제당", "market": "KR", "exchange": "코스피", "sector": "식품"},
    {"ticker": "001040.KS", "name": "CJ", "market": "KR", "exchange": "코스피", "sector": "지주"},
    {"ticker": "278470.KS", "name": "에이피알", "market": "KR", "exchange": "코스피", "sector": "뷰티", "aliases": ["APR"]},
    {"ticker": "257720.KQ", "name": "실리콘투", "market": "KR", "exchange": "코스닥", "sector": "화장품유통"},
    {"ticker": "078930.KS", "name": "GS", "market": "KR", "exchange": "코스피", "sector": "지주·에너지"},
    {"ticker": "011170.KS", "name": "롯데케미칼", "market": "KR", "exchange": "코스피", "sector": "화학"},
    {"ticker": "004990.KS", "name": "롯데지주", "market": "KR", "exchange": "코스피", "sector": "지주"},
    {"ticker": "003490.KS", "name": "대한항공", "market": "KR", "exchange": "코스피", "sector": "항공"},
    {"ticker": "011200.KS", "name": "HMM", "market": "KR", "exchange": "코스피", "sector": "해운"},

    # 국내 주요 ETF
    {"ticker": "069500.KS", "name": "KODEX 200", "market": "KR", "exchange": "ETF", "sector": "국내지수"},
    {"ticker": "360750.KS", "name": "TIGER 미국S&P500", "market": "KR", "exchange": "ETF", "sector": "미국지수"},
    {"ticker": "379800.KS", "name": "KODEX 미국S&P500", "market": "KR", "exchange": "ETF", "sector": "미국지수"},
    {"ticker": "133690.KS", "name": "TIGER 미국나스닥100", "market": "KR", "exchange": "ETF", "sector": "미국지수"},
    {"ticker": "379810.KS", "name": "KODEX 미국나스닥100", "market": "KR", "exchange": "ETF", "sector": "미국지수"},
    {"ticker": "381170.KS", "name": "TIGER 미국테크TOP10", "market": "KR", "exchange": "ETF", "sector": "미국테크"},

    # 미국 인기 추가주 / 지수 ETF / 코인
    {"ticker": "SPY", "name": "S&P 500 (SPY)", "market": "US", "exchange": "미국ETF", "sector": "지수ETF"},
    {"ticker": "VOO", "name": "Vanguard S&P 500 (VOO)", "market": "US", "exchange": "미국ETF", "sector": "지수ETF"},
    {"ticker": "QQQ", "name": "나스닥 100 (QQQ)", "market": "US", "exchange": "미국ETF", "sector": "지수ETF"},
    {"ticker": "SOXX", "name": "필라델피아 반도체 (SOXX)", "market": "US", "exchange": "미국ETF", "sector": "반도체ETF"},
    {"ticker": "SOXL", "name": "반도체 3배 레버리지 (SOXL)", "market": "US", "exchange": "미국ETF", "sector": "레버리지ETF"},
    {"ticker": "TQQQ", "name": "나스닥 3배 레버리지 (TQQQ)", "market": "US", "exchange": "미국ETF", "sector": "레버리지ETF"},
    {"ticker": "TSM", "name": "TSMC", "market": "US", "exchange": "미국", "sector": "반도체"},
    {"ticker": "ASML", "name": "ASML", "market": "US", "exchange": "미국", "sector": "반도체장비"},
    {"ticker": "ARM", "name": "ARM 홀딩스", "market": "US", "exchange": "미국", "sector": "반도체"},
    {"ticker": "COHR", "name": "코히런트", "market": "US", "exchange": "미국", "sector": "광통신·반도체"},
    {"ticker": "FORM", "name": "폼팩터", "market": "US", "exchange": "미국", "sector": "반도체장비"},
    {"ticker": "IONQ", "name": "아이온큐", "market": "US", "exchange": "미국", "sector": "양자컴퓨터"},
    {"ticker": "RKLB", "name": "로켓랩", "market": "US", "exchange": "미국", "sector": "우주"},
    {"ticker": "MSTR", "name": "스트래티지(마이크로스트래티지)", "market": "US", "exchange": "미국", "sector": "비트코인·SW"},
    {"ticker": "COIN", "name": "코인베이스", "market": "US", "exchange": "미국", "sector": "가상자산"},
    {"ticker": "SMCI", "name": "슈퍼마이크로컴퓨터", "market": "US", "exchange": "미국", "sector": "AI서버"},
    {"ticker": "BTC-USD", "name": "비트코인", "market": "CRYPTO", "exchange": "코인", "sector": "가상자산", "aliases": ["BTC"]},
    {"ticker": "ETH-USD", "name": "이더리움", "market": "CRYPTO", "exchange": "코인", "sector": "가상자산", "aliases": ["ETH"]},
    {"ticker": "SOL-USD", "name": "솔라나", "market": "CRYPTO", "exchange": "코인", "sector": "가상자산", "aliases": ["SOL"]},
    {"ticker": "XRP-USD", "name": "리플", "market": "CRYPTO", "exchange": "코인", "sector": "가상자산", "aliases": ["XRP"]},
]


def _build_catalog():
    seen = {}
    all_raw = []
    for item in KR50_STOCKS:
        x = dict(item)
        x["exchange"] = "코스닥" if x["ticker"].endswith(".KQ") else "코스피"
        all_raw.append(x)
    for item in EXTRA_CATALOG:
        all_raw.append(dict(item))
    for item in SP100_STOCKS:
        x = dict(item)
        x["exchange"] = "미국"
        all_raw.append(x)

    catalog = []
    for x in all_raw:
        tk = x["ticker"].upper()
        if tk in seen:
            continue
        seen[tk] = True
        name = x["name"]
        aliases = x.get("aliases") or []
        norm_name = name.lower().replace(" ", "")
        code_only = tk.split(".")[0].lower()
        catalog.append({
            "ticker": x["ticker"],
            "name": name,
            "market": x.get("market", "US"),
            "exchange": x.get("exchange", "미국"),
            "sector": x.get("sector", ""),
            "norm_name": norm_name,
            "code_only": code_only,
            "chosung": to_chosung(name),
            "aliases_norm": [a.lower().replace(" ", "") for a in aliases],
        })
    return catalog


STOCK_CATALOG = _build_catalog()
CATALOG_BY_TICKER = {x["ticker"].upper(): x for x in STOCK_CATALOG}


def search_local_catalog(query, limit=12):
    """내장 종목 사전에서 정확한 순위로 자동완성 후보 추출"""
    q_raw = (query or "").strip()
    if not q_raw:
        return []
    q = q_raw.lower().replace(" ", "")
    q_cho = is_chosung_only(q_raw)

    scored = []
    for item in STOCK_CATALOG:
        rank = None
        nn = item["norm_name"]
        tk_low = item["ticker"].lower()
        code = item["code_only"]

        if nn == q or tk_low == q or code == q or q in item["aliases_norm"]:
            # 정확 일치 최우선! (예: "LG" -> 한국 지주사 LG 003550.KS 1등!)
            rank = 0
        elif nn.startswith(q) or code.startswith(q) or any(a.startswith(q) for a in item["aliases_norm"]):
            rank = 1
        elif q in nn or any(q in a for a in item["aliases_norm"]):
            rank = 2
        elif q_cho and item["chosung"].startswith(q):
            rank = 3
        elif q_cho and q in item["chosung"]:
            rank = 4

        if rank is not None:
            # 한국 종목 & 짧은 이름(대표 본사 종목: 효성, LG 등)에 약간의 우선 가중치
            kr_bonus = 0 if item["market"] == "KR" else 1
            scored.append((rank, kr_bonus, len(nn), item))

    scored.sort(key=lambda t: (t[0], t[1], t[2]))
    return [
        {
            "ticker": it["ticker"],
            "name": it["name"],
            "market": it["market"],
            "exchange": it["exchange"],
            "sector": it["sector"],
        }
        for _, _, _, it in scored[:limit]
    ]
