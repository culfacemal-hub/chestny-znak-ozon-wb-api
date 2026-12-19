"""Wildberries Marketplace API: FBS-сборочные задания, поставки, коды «Честного знака», стикеры, остатки.

Токен: кабинет WB → «Настройки → Доступ к API», категория «Маркетплейс». Заголовок Authorization: <токен>.
Хост: https://marketplace-api.wildberries.ru

Порядок FBS: новые задания → создать поставку → положить задания в поставку → коды ЧЗ (sgtin)
→ стикеры 58×40 → закрыть поставку (передать в доставку) → QR поставки.

На чём спотыкаются:
* одиночный PATCH /api/v3/supplies/{id}/orders/{order} отключён — добавляйте пачкой
  PATCH /api/marketplace/v3/supplies/{id}/orders {"orders": [...]};
* 409 FailedToAddSupplyOrder — поставка уже закрыта или задание отменено; проверьте /api/v3/orders/status
  и создайте новую поставку;
* цена в задании — в копейках (convertedPrice / 100 = рубли покупателя);
* в задании только артикул и nmId — название берите из карточек (Content API).
"""
import base64

from chestny_znak import http

WB_API = "https://marketplace-api.wildberries.ru"


class Wildberries:
    def __init__(self, token, api=WB_API):
        self.headers, self.api = {"Authorization": token}, api

    def call(self, method, path, body=None):
        return http.call(method, self.api + path, body, self.headers)

    def new_orders(self):
        return self.call("GET", "/api/v3/orders/new").get("orders") or []

    def create_supply(self, name):
        return self.call("POST", "/api/v3/supplies", {"name": name})["id"]

    def add_to_supply(self, supply_id, order_ids):
        return self.call("PATCH", f"/api/marketplace/v3/supplies/{supply_id}/orders",
                         {"orders": [int(x) for x in order_ids]})

    def set_marks(self, order_id, codes):
        """Коды ЧЗ к сборочному заданию (полные коды со сканера)."""
        return self.call("PUT", f"/api/v3/orders/{order_id}/meta/sgtin", {"sgtins": list(codes)})

    def stickers_png(self, order_ids, width=58, height=40):
        """PNG-стикеры заданий → список байтов (по одному на задание)."""
        answer = self.call("POST", f"/api/v3/orders/stickers?type=png&width={width}&height={height}",
                           {"orders": [int(x) for x in order_ids]})
        return [base64.b64decode(s.get("file") or "") for s in answer.get("stickers") or []]

    def order_statuses(self, order_ids):
        return self.call("POST", "/api/v3/orders/status", {"orders": [int(x) for x in order_ids]}).get("orders") or []

    def deliver_supply(self, supply_id):
        """Закрыть поставку и передать в доставку."""
        return self.call("PATCH", f"/api/v3/supplies/{supply_id}/deliver")

    def set_stocks(self, warehouse_id, stocks):
        """Остатки на своём складе: [{"sku": "баркод", "amount": 5}]. Сверьте поля с документацией WB:
        в 2026 часть методов перевели на chrtId."""
        return self.call("PUT", f"/api/v3/stocks/{warehouse_id}", {"stocks": stocks})
