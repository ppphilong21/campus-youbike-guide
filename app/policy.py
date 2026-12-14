"""YouBike screen messages and return problems, answered from structured data.

data/screen_messages.csv holds the on-bike screen messages explained by the Taipei City
Department of Transportation (what each message means, what to do, its causes). The same rows
become ScreenMessage instances in the ontology KG (scripts/build_kg.py). Hybrid answers a
question about a screen message or a failed return from these rows, given to the model as
Facts, plus the text of graphrag/input/faq_screen_messages_and_return_problems.txt. This works
without re-indexing GraphRAG.
"""
import csv
import re
from functools import lru_cache

import hybrid

MESSAGES = hybrid.ROOT / "data" / "screen_messages.csv"
FAQ_FILE = hybrid.ROOT / "graphrag" / "input" / "faq_screen_messages_and_return_problems.txt"

SOURCE_URL = "https://dot.gov.taipei/News_Content.aspx?n=8AF5CCCCF7B8610A&s=5E6FB6D19BA53254"  # = DOT_FAQ in build_kg
SOURCE = ("Taipei City Department of Transportation, FAQ on YouBike 2.0 screen messages (updated 2026-12-03); "
          "the cause of \"Out of service\" as given by the Department to China Times (2026-09-24).")
CONTACT = ("YouBike customer service in Taipei: 1999 extension 5855, or 02-8978-8822 "
           "(normal call charges apply).")
RETURN_CHECK = ("How to check that a return worked: after the lock is in the dock, the bike's screen shows "
                "the charge and the remaining balance (IC card) or a \"Thank You\" screen (QR code). "
                "The YouBike 2.0 app lists every rental under Member, Card management, Transaction records.")
STATION_OFF = ("A whole station can also be out of service: the live YouBike data marks each station as in "
               "service or not, but gives no reason. The app shows this on the station card.")
CAUSE_TEXT = {"low_battery": "low battery", "communication_fault": "communication fault",
              "card_read_failure": "card not read", "insufficient_balance": "balance too low",
              "abnormal_card_record": "abnormal card record", "not_pulled_in_time": "bike not pulled out within 30 s",
              "no_return_record": "no return record for the last rental", "re_rent_same_station": "renting again at the same station",
              "card_not_registered": "card not registered", "unpaid_previous_fee": "unpaid earlier fee",
              "different_card": "a different card used to return", "different_phone_or_bike": "different phone or wrong bike",
              "different_card_or_bike": "different card or wrong bike"}
OPERATION_TEXT = {"rental": "when renting", "return": "when returning", "temporary_parking": "during temporary parking"}

# words for each message, in English, Chinese and Vietnamese
PATTERNS = {
    "out_of_service": r"out[- ]of[- ]service|not in service|暫停服務|暫停營運|停止服務|ngừng (hoạt động|phục vụ)|ngưng (hoạt động|phục vụ)|tạm ngừng",
    "tap_again": r"tap (the )?(ic )?card again|tap again|重新靠卡|再感應|chạm (thẻ )?lại|quẹt (thẻ )?lại",
    "balance_insufficient": r"balance (is )?insufficient|insufficient balance|not enough (balance|money|credit)|餘額不足|không đủ (tiền|số dư)|hết tiền trong thẻ",
    "card_locked": r"card (is |was )?locked|卡片已鎖定|卡片鎖定|thẻ bị kho[áa]",
    "timeout": r"\btime ?out\b|超時未取車|quá (thời gian|giờ) (lấy|rút) xe",
    "card_in_use": r"card in use|卡片借車中|thẻ đang (được )?(dùng|thuê)",
    "rental_limit": r"rental limit|續借限制|giới hạn thuê|(can'?t|cannot) rent again",
    "card_not_registered": r"not registered|卡片未註冊|chưa đăng ký",
    "previous_charge": r"previous charge|補扣|trừ bù|trừ tiền chuyến trước",
    "wrong_card": r"wrong card|錯卡|nhầm thẻ|sai thẻ|different card",
    "unlock_phone": r"original phone|借車手機|điện thoại (ban đầu|gốc|đã thuê)",
    "unlock_card": r"original (ic )?card|借車卡片|thẻ (ban đầu|gốc|đã thuê)",
}
RETURN_WORDS = r"\breturn|\bdock(ed|ing)?\b|還車|trả xe"
# something went wrong with a return that happened (not "could returning be a problem?")
PROBLEM_WORDS = (r"fail(ed|ure|s)?\b|\berror|did ?n[o']?t work|does ?n[o']?t work|not work(ing)?|unsuccessful|"
                 r"not (recorded|registered|accepted)|still (being )?charged|charged twice|stuck|won'?t lock|(did ?n[o']?t|not) lock(ed)?\b|"
                 r"失敗|異常|錯誤|沒成功|不成功|lỗi|không được|không thành công|bị trừ tiền")
STATION_WORDS = r"station|trạm|站"


@lru_cache(maxsize=1)
def messages():
    with open(MESSAGES, encoding="utf-8", newline="") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def _has(pattern, text):
    return re.search(pattern, text, re.I) is not None


def match(question):
    """{"ids": [message ids], "return_problem": bool, "station": bool} or None."""
    q = question or ""
    found = [k for k, pat in PATTERNS.items() if _has(pat, q)]
    returning = _has(RETURN_WORDS, q)
    return_problem = returning and _has(PROBLEM_WORDS, q)
    if not found and not return_problem:
        return None
    ids = []
    for k in found:
        if k == "balance_insufficient":   # the same words on the screen mean two things
            ids += (["balance_insufficient_return"] if returning else
                    ["balance_insufficient_rent", "balance_insufficient_return"])
        else:
            ids.append(k)
    if return_problem and not found:     # a failed return without a named message: the return messages
        ids = ["tap_again", "balance_insufficient_return", "wrong_card"]
    return {"ids": list(dict.fromkeys(ids)), "return_problem": return_problem,
            "station": "out_of_service" in found and _has(STATION_WORDS, q)}


def message_fact(m):
    when = " and ".join(OPERATION_TEXT.get(o, o) for o in m["operation"].split("|"))
    text = f'Screen message "{m["message_en"]}" ({m["message_zh"]}), shown {when}: {m["meaning"]}'
    if m["what_to_do"]:
        text += f' What to do: {m["what_to_do"]}'
    causes = [CAUSE_TEXT.get(c, c) for c in m["causes"].split("|") if c]
    if causes:
        text += f' Causes: {", ".join(causes)}.'
    return text


def facts(hit):
    """Facts for the model, in order: the messages, how to check a return, the station note, contact."""
    rows = [messages()[i] for i in hit["ids"] if i in messages()]
    out = [message_fact(m) for m in rows]
    if hit["return_problem"]:
        out.append(RETURN_CHECK)
    if hit["station"]:
        out.append(STATION_OFF)
    if hit["return_problem"] or any(m["contact"] == "yes" for m in rows):
        out.append(CONTACT)
    out.append("Source of these facts: " + SOURCE)
    return out


def card(hit, question=""):
    """What the app shows beside the answer: each message with its meaning, causes and what to do.

    Only for the screen; the model's Facts stay those of facts(). "named" is False when the question
    describes a failed return without naming a message (the three return messages are then shown).
    """
    rows = [messages()[i] for i in hit["ids"] if i in messages()]
    items = [{"id": m["id"], "en": m["message_en"], "zh": m["message_zh"],
              "when": " and ".join(OPERATION_TEXT.get(o, o) for o in m["operation"].split("|")),
              "meaning": m["meaning"], "todo": m["what_to_do"],
              "causes": [CAUSE_TEXT.get(c, c) for c in m["causes"].split("|") if c]} for m in rows]
    return {"messages": items,
            "named": any(_has(p, question) for p in PATTERNS.values()) or not hit["return_problem"],
            "return_check": RETURN_CHECK if hit["return_problem"] else None,
            "station_note": STATION_OFF if hit["station"] else None,
            "contact": CONTACT if hit["return_problem"] or any(m["contact"] == "yes" for m in rows) else None,
            "source_url": SOURCE_URL}


def source_text():
    """The policy file as a source chunk (it is read directly, so it works before re-indexing)."""
    try:
        text = FAQ_FILE.read_text(encoding="utf-8")
    except OSError:
        return []
    return [{"id": "P1", "text": text, "doc": FAQ_FILE.stem}]
