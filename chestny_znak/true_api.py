"""True API ГИС МТ: проверка кодов и документы после ввода в оборот.

* cises_info — сведения о кодах (статус, владелец, GTIN, даты). Только чтение, бесплатно.
* withdraw  — вывод из оборота (LK_RECEIPT): продажа на маркетплейсе FBS/сайте, B2B «для собственных нужд»,
              списание. Для продаж ЧЗ требует цену каждого кода в копейках.
* return_to_turnover — возврат в оборот (LK_RETURN), причина должна соответствовать причине вывода.
* correct   — корректировка сведений (CIS_INFORMATION_CHANGE): дата производства, срок годности, ТН ВЭД.

Документ: JSON → base64 → открепленная подпись КЭП этого JSON → POST /lk/documents/create?pg=<группа>.
Ответ — номер документа; статус — GET /doc/<номер>/info (CHECKED_OK / CHECKED_NOT_OK).
Поля тел — по описанию True API; первый документ каждого вида отправляйте по одному и смотрите ответ.
"""
import base64
import json
from datetime import date

from . import http
from .auth import TRUE_API

STATUS_RU = {
    "EMITTED": "Эмитирован", "APPLIED": "Нанесён", "INTRODUCED": "В обороте", "WRITTEN_OFF": "Списан",
    "RETIRED": "Выбыл", "WITHDRAWN": "Выбыл", "DISAGGREGATION": "Расформирован",
    "INTRODUCED_RETURNED": "Возвращён в оборот",
}
WITHDRAW_REASONS = {
    "REMOTE_SALE": "Дистанционная продажа (маркетплейс FBS, сайт) — нужна цена",
    "RETAIL": "Розничная продажа — нужна цена",
    "OWN_USE": "Для собственных нужд покупателя (B2B)",
    "DAMAGE_LOSS": "Порча или утрата", "DESTRUCTION": "Уничтожение", "UTILIZATION": "Утилизация",
    "DONATION": "Безвозмездная передача", "BEYOND_EEC_EXPORT": "Экспорт за пределы ЕАЭС",
}


class TrueApi:
    def __init__(self, token, product_group, api=TRUE_API):
        self.token, self.pg, self.api = token, product_group, api.rstrip("/")

    def _call(self, method, path, body=None):
        return http.call(method, self.api + path, body, {"Authorization": "Bearer " + self.token})

    def cises_info(self, codes):
        """До 1000 КИ за запрос. Неизвестный код ЦРПТ возвращает с errorMessage."""
        return self._call("POST", "/cises/info", list(codes))

    @staticmethod
    def withdraw_body(inn, reason, codes, doc_number="б/н", doc_date=None, kpp=None):
        """codes: [{"cis": "01…21…", "price": 199.90}] — цена в рублях, уйдёт в копейках."""
        day = (doc_date or date.today()).isoformat() if not isinstance(doc_date, str) else doc_date
        body = {"inn": inn, "action": reason, "action_date": day, "document_type": "OTHER",
                "document_number": doc_number, "document_date": day, "primary_document_custom_name": "Прочее",
                "products": [{"cis": c["cis"], **({"product_cost": int(round(c["price"] * 100))} if c.get("price") else {})}
                             for c in codes]}
        if kpp:
            body["kpp"] = kpp  # КПП места деятельности — ЧЗ требует при продаже
        return json.dumps(body, ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def return_body(inn, return_type, codes, doc_number="б/н", doc_date=None):
        """return_type: REMOTE_SALE_RETURN или RETAIL_RETURN."""
        day = (doc_date or date.today()).isoformat() if not isinstance(doc_date, str) else doc_date
        body = {"trade_participant_inn": inn, "return_type": return_type, "paper_document_number": doc_number,
                "paper_document_date": day, "primary_document_type": "OTHER",
                "primary_document_custom_name": "Возврат от покупателя",
                "products": [{"cis": c["cis"], "paid": bool(c.get("price")),
                              **({"product_cost": int(round(c["price"] * 100))} if c.get("price") else {})} for c in codes]}
        return json.dumps(body, ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def correct_body(inn, cises, production_date=None, expiration_date=None, tnved=None):
        change = {k: v for k, v in (("productionDate", production_date), ("expirationDate", expiration_date),
                                    ("tnved", tnved)) if v}
        if not change:
            raise ValueError("Укажите, что исправить")
        return json.dumps({"participantInn": inn, "codes": [{"code": list(cises), **change}]},
                          ensure_ascii=False, separators=(",", ":"))

    def send(self, doc_type, body, signature):
        """doc_type: LK_RECEIPT, LK_RETURN или CIS_INFORMATION_CHANGE. → номер документа."""
        return self._call("POST", f"/lk/documents/create?pg={self.pg}",
                          {"document_format": "MANUAL", "type": doc_type, "signature": signature,
                           "product_document": base64.b64encode(body.encode()).decode()})

    def doc_status(self, number):
        answer = self._call("GET", f"/doc/{number}/info?pg={self.pg}")
        return answer[0] if isinstance(answer, list) and answer else answer
