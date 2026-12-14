"""에이전트끼리 주고받는 데이터의 모양."""
from dataclasses import dataclass, field


class InputError(ValueError):
    """사용자 입력이 잘못됐을 때. 사용자에게 그대로 보여줄 수 있는 문장을 담는다."""


@dataclass
class Rate:
    """1 현지통화당 원화 환율."""
    base: float       # 매매기준율
    tts: float        # 전신환매도율 (카드 청구에 쓰임)
    ttb: float        # 전신환매입률
    cash_buy: float   # 현찰 살 때
    cash_sell: float  # 현찰 팔 때


@dataclass
class Trip:
    """① 일정 분석이 만든 여행 정보. 금액은 모두 현지통화."""
    currency: str
    days: int
    methods: list            # 보유 결제수단 id
    card_need: float         # 카드로 낼 수 있는 지출 합계
    cash_need: float         # 현금이 꼭 필요한 지출 합계
    buffer: float            # 쓰지 않고 남을 수 있는 예비비
    atm_operator_fee: float | None = None   # 현지 ATM 운영사 수수료(1회). None이면 ATM을 쓰지 않음
    cash_discount: float = 0.0              # 현금 환율 우대율
    caps: dict = field(default_factory=dict)  # 수단별 최대 사용액(현지통화)
    items: list = field(default_factory=list)


@dataclass
class Plan:
    """배분안. 금액은 모두 현지통화."""
    pay: dict = field(default_factory=dict)  # 카드 지출: 수단 -> 금액
    exchange: float = 0.0                    # 출국 전 현금 환전(예비비 제외)
    atm: dict = field(default_factory=dict)  # ATM 인출: 수단 -> 금액 (수단마다 1회 인출로 가정)
    buffer: dict = field(default_factory=dict)  # 예비비: 수단 -> 금액 (여러 곳에 나눠 담을 수 있음)


@dataclass
class Cost:
    """매매기준율로만 바꿨을 때보다 더 드는 돈(원)."""
    card_fee: float = 0.0         # 카드 결제 수수료와 전신환 스프레드
    exchange_spread: float = 0.0  # 현금 환전 스프레드
    atm_fee: float = 0.0          # 카드사 + 현지 운영사 인출 수수료
    refund_loss: float = 0.0      # 남은 외화를 되바꿀 때의 손실
    unknown: list = field(default_factory=list)  # 요율을 몰라 계산하지 못한 수단

    @property
    def total(self):
        return self.card_fee + self.exchange_spread + self.atm_fee + self.refund_loss


@dataclass
class Issue:
    """⑤ 검증이 찾은 문제."""
    level: str      # "error" | "warning"
    code: str
    message: str
    retry_from: str | None = None  # "cost" | "optimize"
    ban: tuple | None = None       # 다시 최적화할 때 제외할 선택지
