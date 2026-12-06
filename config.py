"""추적 대상 종목 및 지수 정의."""

KR_STOCKS = {
    "005930": "삼성전자",
    "000660": "SK하이닉스",
    "005380": "현대차",
}

US_STOCKS = {
    "AAPL": "애플",
    "AMZN": "아마존닷컴",
    "AVGO": "브로드컴",
    "GOOGL": "알파벳 A",
    "META": "메타 플랫폼스",
    "MSFT": "마이크로소프트",
    "NVDA": "엔비디아",
    "TSLA": "테슬라",
    "MU": "마이크론",
    "SKHY": "SK하이닉스(나스닥)",
    "SPCX": "스페이스X",
    "ANT": "앤트로픽",
    "LLY": "일라이릴리",
    "COST": "코스트코",
}

# pykrx의 코스피 지수 조회 엔드포인트가 KRX 서버 세션 이슈로 불안정하여,
# 지수는 KOSPI 포함 전부 yfinance로 수집한다 (개별 국내 종목은 pykrx 그대로 사용).
INDICES = {
    "^GSPC": "S&P500",
    "^IXIC": "나스닥",
    "^KS11": "코스피",
    "^KQ11": "코스닥",
}

# 미국 지수의 장 마감 후 흐름을 보여줄 지수 선물(근월물, src/extended_hours.py).
# 나스닥 종합지수 선물은 없어 나스닥100 선물을 쓴다. 국내 지수는 무료 야간 시세가 없어 제외.
INDEX_FUTURES = {
    "^GSPC": ("ES=F", "S&P500 선물"),
    "^IXIC": ("NQ=F", "나스닥100 선물"),
}

RSI_PERIOD = 14

# 지표 계산에 필요한 최소 거래일 확보를 위해 넉넉히 조회
HISTORY_DAYS = 200

# DART corpCode.xml(수 MB)을 매일 다운로드/파싱하지 않도록, OpenDART API로 조회해
# 확인한 고유번호를 고정값으로 저장해둔다 (종목코드-corp_code 매핑은 사실상 불변).
KR_DART_CORP_CODES = {
    "005930": "00126380",  # 삼성전자
    "000660": "00164779",  # SK하이닉스
    "005380": "00164742",  # 현대차(현대자동차)
}

# 블룸버그 종목 뉴스(구글 뉴스 RSS) 검색어. 블룸버그 기사는 티커가 아니라 회사 이름으로
# 쓰여서 종목별 영문 이름을 둔다 (예: 알파벳은 기사에 "Google"로 나온다). 이 이름이 제목에
# 들어간 기사만 남긴다. 목록에 없는 종목은 블룸버그 뉴스를 조회하지 않는다.
BLOOMBERG_NEWS_NAMES = {
    "AAPL": "Apple",
    "AMZN": "Amazon",
    "AVGO": "Broadcom",
    "GOOGL": "Google",
    "META": "Meta",
    "MSFT": "Microsoft",
    "NVDA": "Nvidia",
    "TSLA": "Tesla",
    "MU": "Micron",
    "SKHY": "SK Hynix",
    "SPCX": "SpaceX",
    "ANT": "Anthropic",
    "LLY": "Lilly",
    "COST": "Costco",
}

# 공시(SEC/DART) 조회 기간 (일)
DISCLOSURE_LOOKBACK_DAYS = 2

# 뉴스는 날짜를 화면에 표시하지 않으므로, 며칠 전 기사인지 헷갈리지 않도록
# "최근 몇 시간"으로 판단한다 (달력상 날짜로 자르면 실행 시간대에 따라
# 관련 뉴스가 통째로 비어버릴 수 있어 24시간 롤링 윈도를 사용).
NEWS_LOOKBACK_HOURS = 24

# 주요 지수 카드에 붙일 뉴스 검색 키.
#   - 미국 지수: Yahoo Finance 지수 티커 뉴스 (Seeking Alpha RSS는 지수 티커를
#     지원하지 않아 0건이고, ETF(SPY/QQQ) 피드는 ETF 상품 기사 위주라 쓰지 않는다)
#   - 국내 지수: 네이버 뉴스 검색어(최신순). "~ 마감"/"~ 시황"은 특정 유형 기사만
#     걸려 발송 시점의 최신 뉴스와 거리가 있어 지수명만으로 검색한다.
#   지수 간에 같은 기사가 겹치면 INDICES 순서상 앞 지수에만 남긴다(src/news_client.py).
US_INDEX_NEWS_TICKERS = ("^GSPC", "^IXIC")
KR_INDEX_NEWS_QUERIES = {
    "^KS11": "코스피",
    "^KQ11": "코스닥",
}

# GRAV(Growth Risk-Adjusted Valuation) 모델 입력값.
# 적정주가 = EPS x Target P/E x (1 + g/100) / beta
#   EPS는 가장 최근 분기 영업이익 기반 EPS의 연 환산값(영업이익 x (1 - 실효세율) /
#   희석 주식수 x 365/분기 일수)으로, 미국 종목은 SEC XBRL + 실적 발표 8-K, 국내 종목은
#   DART 정기보고서에서 구한다 (못 구하면 분기 희석 EPS x 4, 그다음 Yahoo 값).
#   Target P/E는 애널리스트 목표주가 평균 / 추정 EPS로, 국내 종목은 네이버페이 증권
#   값에 아래 KOREA_DISCOUNT를 적용하고 미국 종목은 Yahoo 값을 쓴다 (조회 실패 시
#   아래 M_GRAV의 target_pe, 그마저 없으면 라이브 Forward P/E. src/valuation.py 참고).
# g: 3~5년 이익성장률(%) 컨센서스, beta: 시장 대비 변동성 배수
# beta는 실행 시 최근 2년 주간 베타에 블룸 보정(0.67 x 주간 베타 + 0.33)한 값을 자동
# 계산해 쓰고(src/beta.py), 아래 값은 주가 이력이 52주 미만이거나 조회 실패 시 대체값이다.
# 이 두 값은 라이브로 안정적으로 구하기 어려워(특히 g) Yahoo Finance / Finviz
# (EPS next 5Y, Beta) / SimplyWall.st 등을 참고해 사람이 채워둔 값이다.
# 시간이 지나면 정확도가 떨어지므로 주기적으로 갱신해야 한다 (2026-08-28 기준 조사).

# 자체 주가 이력으로 베타를 구하기 어려운 종목은 본주 베타를 쓴다 (종목코드, 시장).
# SKHY(ADR)는 거래 이력이 짧고 불규칙해 주간 베타가 무의미하다(-0.40 +-1.75).
BETA_PROXY = {
    "SKHY": ("000660", "KR"),
}

# 베타 하한. 공식이 beta로 나누는 구조라 1보다 작은 베타는 적정주가를 키우고, 0에
# 가까울수록 폭증한다(예: COST 조정 베타 0.57 -> 적정주가가 현재가의 1.8배).
BETA_FLOOR = 0.8

# 코리아 디스카운트: 국내 종목 GRAV·M-GRAV Target P/E(네이버 목표주가 / 추정 EPS)를 이 비율만큼
# 깎는다 (0.3 = 30% 할인 -> 멀티플 x 0.7).
KOREA_DISCOUNT = 0.3

VALUATION = {
    # --- 국내 ---
    "005930": {"growth_rate": 36.5, "beta": 1.548},   # 삼성전자: g=SimplyWall.st 애널리스트 컨센서스, beta=Yahoo Finance
    "000660": {"growth_rate": 109.12, "beta": 2.395},  # SK하이닉스: g=Finviz(ADR SKHY, 동일기업), beta=Yahoo Finance
    "005380": {"growth_rate": 9.5, "beta": 1.723},    # 현대차: g=SimplyWall.st, beta=Yahoo Finance

    # --- 미국 ---
    "AAPL": {"growth_rate": 12.49, "beta": 1.086},
    "AMZN": {"growth_rate": 24.47, "beta": 1.454},
    "AVGO": {"growth_rate": 56.98, "beta": 1.473},
    "GOOGL": {"growth_rate": 18.16, "beta": 1.237},
    "META": {"growth_rate": 18.43, "beta": 1.243},
    "MSFT": {"growth_rate": 18.29, "beta": 1.099},
    "NVDA": {"growth_rate": 61.95, "beta": 2.215},
    # TSLA(테슬라): 주가가 미래 사업(로보택시·옵티머스) 기대로 움직여 이익 x 멀티플 모델이
    # 현재가보다 크게 낮게 나오므로, 2026-11-20부터 GRAV·M-GRAV를 RSI50 평균가와 함께 표시한다
    # (src/signal.py RSI50_ALONGSIDE_SYMBOLS). g=Finviz EPS next 5Y, beta=Finviz (2026-11-20 조사).
    "TSLA": {"growth_rate": 19.79, "beta": 1.73},
    "MU": {"growth_rate": 173.61, "beta": 2.213},
    "SKHY": {"growth_rate": 109.12, "beta": 2.395},
    # SPCX(스페이스X): Q3 2026 흑자 전환 후 GRAV/M-GRAV로 전환 (2026-10-27).
    # g=SimplyWall.st 애널리스트 이익성장률 컨센서스. 상장(2026-06-12) 1년 미만이라
    # 주간 베타(52주 필요)가 안 나와 config beta를 쓰며, growth_assumptions.yaml의 peer_beta와 같은 값.
    "SPCX": {"growth_rate": 58.0, "beta": 1.2},
    "LLY": {"growth_rate": 30.55, "beta": 0.45},   # Finviz(EPS next 5Y/Beta), 2026-09-25 기준 조사
    "COST": {"growth_rate": 11.03, "beta": 0.88},  # Finviz(EPS next 5Y/Beta), 2026-09-25 기준 조사
}

# M-GRAV(해자 반영 GRAV) 모델 입력값.
#   적정주가 = EPS x Target P/E x (1 + g/100) / beta^(1/m_factor)
#   EPS는 기존 GRAV와 동일한 값(최근 8-K 분기 희석 EPS x 4)을 쓰고,
#   g(성장률)·beta는 위 VALUATION 값을 그대로 재사용한다.
#   target_pe: 애널리스트 목표주가 / 추정 EPS(네이버·Yahoo) 조회가 실패했을 때만
#     쓰는 대체 멀티플. 출처 데이터 없이 업종·해자를 감안해 추정해 넣은 값이라
#     (2026-09 Claude 추정치) 평소 계산에는 쓰지 않는다. None이면 라이브 forward PE
#     (Yahoo/Finviz 평균)로 대체한다.
#   m_score: 0~100점, 아래 4개 항목을 각 25점 배점으로 정성 평가해 합산한다.
#     1) 기술독점성 & 시장점유율   2) 전환비용 & 생태계 락인(lock-in)
#     3) 영업이익률(OPM) 체력     4) 원가/자본/특허 등 진입장벽
#   m_factor = 1 + m_score/100 (0.0~1.0 -> 1.0~2.0), beta의 지수를 1/m_factor로
#     눌러줘 해자가 강할수록(m_score 높을수록) 베타(변동성) 페널티를 완화한다.
#   정성적 판단 비중이 커서 g/beta보다도 더 자주 재검토가 필요하다.
#   2026-09-26 4개 항목별로 재산정했다. OPM 체력은 최근 4분기 영업이익률 구간으로
#   채점한다 (50%+ 25 / 40~50% 22 / 30~40% 19 / 20~30% 16 / 10~20% 12 / 0~10% 7 / 적자 0).
#   m_score_fci: M-GRAV(FCI)용 해자 점수. 산식은 M-GRAV와 같고 m_score만 이 값을 쓴다.
#     위 4개 항목에 현금흐름 체질을 더한 5개 항목, 각 20점 배점 (2026-10-31 산정).
#     1) 기술독점 & 점유율: 글로벌 1위 독점 20 / 과점 2~3위 15 / 범용 경쟁 10 이하
#     2) 전환비용 & 락인: 독자 생태계 20 / Custom 칩 락인 15 / 범용 규격 10 이하
#     3) OPM 체력(최근 4분기): 40%+ 20 / 25~39% 15 / 15~24% 10 / 15% 미만 5 / 적자 0
#     4) 진입장벽: 수십조 단위 CAPEX & 특허 20 / 첨단 패키징 15 / 범용 10
#     5) 현금흐름 체질(최근 4분기, FCF = 영업현금흐름 - Capex): FCF 마진과 FCF/순이익 중
#        높은 등급. 마진 25%+ 또는 1.1+ 20 / 15~24% 또는 0.9~1.09 15 / 5~14% 또는
#        0.7~0.89 10 / 그 미만 5 / FCF 음수 3(순이익 흑자)·0(순이익 적자)
#     1)·2)·4)는 등급 사이 점수도 쓴다. 종목별 항목 점수와 근거는 m_score_by_stock.csv 참고.
#     기존 M-GRAV와 나란히 보며 비교하는 단계라, 한쪽으로 정리할 때까지 두 점수를 함께 관리한다.
M_GRAV = {
    # --- 국내 ---
    "005930": {"target_pe": None, "m_score": 69, "m_score_fci": 79},  # 삼성전자: 메모리+파운드리+세트 다각화, 부문별 이익률 편차 커 체력/락인 보통. target_pe는 라이브 forward PE 사용
    "000660": {"target_pe": None, "m_score": 87, "m_score_fci": 93},  # SK하이닉스: HBM 기술 선두, 공급 qualification 장벽, 사이클 고점 OPM 우수. target_pe는 라이브 forward PE 사용
    "005380": {"target_pe": 6.0, "m_score": 39, "m_score_fci": 34},   # 현대차: 자본집약 완성차, 브랜드 전환비용 낮고 이익률 얇음
    # --- 미국 ---
    "AAPL": {"target_pe": 27.0, "m_score": 81, "m_score_fci": 86},    # iOS/서비스 생태계 락인, 하드웨어 마진은 준수하나 최상위는 아님
    "AMZN": {"target_pe": 32.0, "m_score": 71, "m_score_fci": 59},    # AWS 락인/규모의 경제 강하지만 커머스 부문 이익률이 전체를 희석
    "AVGO": {"target_pe": 28.0, "m_score": 85, "m_score_fci": 92},    # 통신칩 IP독점 + VMware 인수로 소프트웨어 락인 추가, OPM 최상위권
    "GOOGL": {"target_pe": 22.0, "m_score": 76, "m_score_fci": 71},   # 검색 독점적 지위, 광고주 전환비용은 낮은 편
    "META": {"target_pe": 23.0, "m_score": 73, "m_score_fci": 72},    # SNS 네트워크효과 강하나 광고 플랫폼 자체 전환장벽은 중간
    "MSFT": {"target_pe": 30.0, "m_score": 88, "m_score_fci": 90},    # Office/Windows/Azure 전방위 엔터프라이즈 락인, OPM 최상위권
    "NVDA": {"target_pe": 35.0, "m_score": 94, "m_score_fci": 98},    # CUDA 생태계 독점적 락인 + AI GPU 시장점유율, 진입장벽/OPM 모두 최상위
    "TSLA": {"target_pe": None, "m_score": 45, "m_score_fci": 51},    # EV 점유율 하락, FSD·배터리 기술력 / OPM 4% 수준으로 얇음 (m_score_by_stock.csv 산정값). target_pe는 라이브 forward PE 사용
    "MU": {"target_pe": 12.0, "m_score": 79, "m_score_fci": 87},      # 메모리 3강 중 기술격차 상대적으로 작아 SK하이닉스보다 해자 약함
    "SKHY": {"target_pe": 12.0, "m_score": 87, "m_score_fci": 93},    # SK하이닉스(ADR), 000660과 동일 기업

    # --- 2026-09-25 추가 ---
    "LLY": {"target_pe": 30.0, "m_score": 86, "m_score_fci": 83},     # GLP-1(마운자로/젭바운드) 특허 독점 프랜차이즈, 압도적 마진(EBITDA 52%)·진입장벽. beta<1이라 M-GRAV 공식상 GRAV보다 더 부풀 수 있음(아래 요약 참고)
    "COST": {"target_pe": 35.0, "m_score": 63, "m_score_fci": 66},    # 멤버십 갱신율(~90%+)에서 오는 행동적 락인은 최상위권이나 마진 자체는 유통업 특성상 얇음(EBITDA 5%)
    # --- 2026-10-27 추가 ---
    "SPCX": {"target_pe": None, "m_score": 69, "m_score_fci": 56},    # 기술독점 24(발사·Starlink) + 락인 15 + OPM 7(최근 4분기 0~10%, Q3 단독 19%) + 진입장벽 23. target_pe는 라이브 forward PE 사용
}

# 신규상장으로 이익·주가 이력이 없어 적정주가 모델을 못 쓰는 종목은 상장가(공모가)를
# 적정주가로 표시하고, 애널리스트 목표주가 평균(Yahoo targetMeanPrice)을 목표주가로 함께
# 보여준다 (src/signal.py). 상장 첫날처럼 시세가 하루치뿐이면 전일 종가 대신 이 값으로
# 등락률을 계산한다 (src/us_stocks.py). 단 RSI50_120M_SYMBOLS 종목(ANT)은 적정주가로 120분봉
# RSI50 평균가를 쓰고 상장가는 그 값을 못 구할 때만 쓴다(2026-12-06~).
LISTING_PRICES = {
    "ANT": 83.0,  # 앤트로픽: 2026-11-19 나스닥 상장, 공모가 $83
}

# 신규상장 종목 목표주가 평균에 직접 더할 기관 목표주가 (src/analyst_targets.py).
# Yahoo·Finviz 기관별 목표주가는 자동으로 모으므로, 거기에 안 잡히는 기관(Seeking Alpha 등에서
# 확인한 메이저 증권사 신규 커버리지)이 목표주가를 발표하면 여기에 한 줄씩 추가한다.
# 같은 기관이 자동 수집에도 있으면 날짜가 최근인 쪽 하나만 쓴다(같은 날이면 여기 값 우선).
# 예: {"firm": "Goldman Sachs", "price_target": 140.0, "date": "2026-12-14", "source": "Seeking Alpha"},
ANALYST_TARGETS_MANUAL = {
    "ANT": [
    ],
}
