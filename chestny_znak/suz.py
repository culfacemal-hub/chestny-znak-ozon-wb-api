"""Заказ кодов маркировки в СУЗ (станция управления заказами «Честного знака»), API v3.

Порядок:
    1. Тело заказа (JSON) → открепленная подпись КЭП → POST /order с заголовком X-Signature.
    2. Ждать, пока буфер станет ACTIVE: GET /order/status (обычно минуты, большие заказы — до часа).
    3. Забирать коды блоками: GET /codes?quantity=…&lastBlockId=… (блок до 10 000 кодов).
    4. Закрыть заказ: POST /order/close. После первой выгрузки СУЗ держит заказ 48 часов.

ВАЖНО:
* Подписывается и отправляется ровно один и тот же текст (байт в байт) — поэтому тело сериализуем один раз.
* При оплате «по эмиссии» коды оплачиваются сразу. Если связь оборвалась после POST /order —
  НЕ повторяйте вслепую: сначала проверьте список заказов в ЛК СУЗ, иначе заплатите дважды.
* Ограничения: до 10 GTIN в заказе, до 150 000 кодов на GTIN.

    from chestny_znak import suz, auth
    sign = auth.cryptopro_signer("ОТПЕЧАТОК", detached=True)
    client = suz.Suz(oms_id="…", client_token=auth.suz_token(auth.cryptopro_signer("ОТПЕЧАТОК"), "ID соединения"))
    body = suz.order_body("bio", [{"gtin": "04601234567890", "quantity": 100}], template_id=…)
    order_id = client.create_order(body, sign(body))
    codes = client.wait_and_fetch(order_id, "04601234567890", 100)
"""
import json
import time
import urllib.parse
import uuid

from . import http

SUZ_API = "https://suzgrid.crpt.ru/api/v3"

# releaseMethodType — способ ввода в оборот. Потом ввод в оборот должен совпадать с ним,
# иначе ГИС МТ ответит «Недопустимый способ ввода в оборот».
RELEASE_METHODS = {
    "PRODUCTION": "Произведён в РФ",
    "IMPORT": "Ввезён в РФ (импорт)",
    "CROSSBORDER": "Ввезён из ЕАЭС (нужен exporterTaxpayerId — ИНН/УНП/БИН экспортёра)",
    "REMAINS": "Маркировка остатков",
    "REMARK": "Перемаркировка",
    "COMMISSION": "Принят на комиссию от физлица",
}
PAYMENT_TYPES = {1: "по эмиссии (при заказе)", 2: "по нанесению (при вводе в оборот)"}


def order_body(product_group, lines, template_id, release_method="PRODUCTION", payment_type=1,
               exporter_inn=None, production_order_id=None):
    """Тело заказа строкой. product_group — код товарной группы СУЗ (bio — БАД, perfumery, lp — одежда,
    shoes, milk, water, cosmetics…); template_id — номер шаблона кода из справочника СУЗ для вашей группы."""
    if not 1 <= len(lines) <= 10:
        raise ValueError("В одном заказе от 1 до 10 GTIN")
    attributes = {"releaseMethodType": release_method, "createMethodType": "SELF_MADE",
                  "productionOrderId": production_order_id or uuid.uuid4().hex, "paymentType": payment_type}
    if release_method == "CROSSBORDER":
        if not exporter_inn:
            raise ValueError("Для ввоза из ЕАЭС нужен ИНН (УНП, БИН) экспортёра")
        attributes["exporterTaxpayerId"] = exporter_inn
    body = {"productGroup": product_group,
            "products": [{"gtin": l["gtin"], "quantity": int(l["quantity"]), "serialNumberType": "OPERATOR",
                          "templateId": template_id, "cisType": "UNIT"} for l in lines],
            "attributes": attributes}
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def error_text(raw):
    """СУЗ кладёт ошибки в globalErrors / fieldErrors — достаём человеческий текст."""
    try:
        answer = json.loads(raw)
    except ValueError:
        return raw
    if isinstance(answer, dict):
        for key in ("globalErrors", "fieldErrors"):
            if answer.get(key):
                return "; ".join(str(e.get("error") or e.get("fieldError") or e) if isinstance(e, dict) else str(e)
                                 for e in answer[key])
        return str(answer.get("error") or answer.get("message") or raw)
    return raw


class Suz:
    def __init__(self, oms_id, client_token, api=SUZ_API):
        self.oms_id, self.token, self.api = oms_id, client_token, api.rstrip("/")

    def _call(self, method, path, params=None, body=None, signature=None):
        url = self.api + path + "?" + urllib.parse.urlencode({"omsId": self.oms_id, **(params or {})})
        headers = {"clientToken": self.token}
        if signature:
            headers["X-Signature"] = signature
        try:
            return http.call(method, url, headers=headers, raw_body=body.encode() if isinstance(body, str) else body)
        except http.ApiError as exc:
            raise http.ApiError(exc.status, error_text(exc.text)) from None

    def create_order(self, body, signature):
        """body — строка из order_body(), signature — открепленная подпись этой строки. → orderId СУЗ."""
        answer = self._call("POST", "/order", body=body, signature=signature)
        if not answer.get("orderId"):
            raise RuntimeError(f"СУЗ не вернул номер заказа: {answer!r:.200}")
        return answer["orderId"]

    def status(self, order_id, gtin):
        answer = self._call("GET", "/order/status", {"orderId": order_id, "gtin": gtin})
        buffers = answer if isinstance(answer, list) else answer.get("buffers") or [answer]
        return next((b for b in buffers if b.get("gtin") in (None, gtin)), {})

    def codes(self, order_id, gtin, quantity, last_block_id="0"):
        """Блок кодов. → (список кодов, blockId для следующего запроса)."""
        answer = self._call("GET", "/codes", {"orderId": order_id, "gtin": gtin, "quantity": quantity,
                                              "lastBlockId": last_block_id})
        return [c for c in answer.get("codes", []) if c], str(answer.get("blockId") or last_block_id)

    def close(self, order_id, gtin):
        return self._call("POST", "/order/close", body=json.dumps({"orderId": order_id, "gtin": gtin}))

    def wait_and_fetch(self, order_id, gtin, quantity, pause=30, timeout=3600, block=10_000):
        """Ждёт выпуска и забирает все коды. Коды сохраняйте сразу после каждого блока —
        повторно СУЗ тот же блок не отдаст."""
        got, last, started = [], "0", time.time()
        while len(got) < quantity:
            buffer = self.status(order_id, gtin)
            state = buffer.get("bufferStatus")
            if state == "REJECTED":
                raise RuntimeError("СУЗ отклонил заказ: " + str(buffer.get("rejectionReason") or "без причины"))
            available = int(buffer.get("availableCodes") or 0)
            if state == "ACTIVE" and available > 0:
                codes, last = self.codes(order_id, gtin, min(available, quantity - len(got), block), last)
                got += codes
                continue
            if time.time() - started > timeout:
                raise TimeoutError(f"За {timeout} с получено {len(got)} из {quantity}")
            time.sleep(pause)
        self.close(order_id, gtin)
        return got
