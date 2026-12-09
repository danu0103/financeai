"""수수료·환율·숙소 할인·가상 페르소나 파일 읽기."""
import json
from pathlib import Path

from .models import InputError, Rate

DATA = Path(__file__).resolve().parents[2] / "data"


def _read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def load_fees():
    return _read("fees.json")["methods"]


def load_stays():
    """({카드 id: 이름}, [숙소 할인 행사])"""
    raw = _read("stay_offers.json")
    return raw["cards"], raw["offers"]


def load_fx():
    """(정보, {통화: Rate}). JPY처럼 100단위로 고시되는 통화는 1단위로 바꾼다."""
    raw = _read("fx_rates.json")
    rates = {}
    for cur, r in raw["rates"].items():
        u = r["unit"]
        rates[cur] = Rate(*(r[k] / u for k in ("base", "tts", "ttb", "cash_buy", "cash_sell")))
    info = {k: raw[k] for k in ("bank", "base_date", "announced_at", "checked_at", "source_url")}
    return info, rates


def load_persona(pid):
    for p in _read("personas.json")["personas"]:
        if p["id"] == pid:
            return p
    raise InputError(f"페르소나 {pid}가 없습니다.")


def persona_ids():
    return [p["id"] for p in _read("personas.json")["personas"]]
