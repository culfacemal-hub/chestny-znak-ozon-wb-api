# Честный знак, Ozon и Wildberries через API — примеры на Python

Рабочие примеры для тех, кто автоматизирует маркировку и продажи на маркетплейсах:
**заказ кодов в СУЗ, вход в True API ГИС МТ, вывод и возврат в оборот, проверка кодов,
печать DataMatrix 20×20, FBS-заказы Ozon и Wildberries с передачей кодов ЧЗ, этикетки и остатки**.

Код взят из [СальдоКлауд](https://saldocloud.ru/?utm_source=github&utm_medium=readme) — программы для склада,
продаж, Честного знака и маркетплейсов — и очищен от всего лишнего. Только стандартная библиотека Python 3.9+,
без зависимостей (кроме pywin32 для подписи через КриптоПро на Windows).

> **Без кода?** Всё, что здесь описано, СальдоКлауд делает кнопками: заказ кодов, этикетки, сборка со сканером,
> Ozon/WB FBS, ЭДО и остатки. Есть бесплатный тариф → [saldocloud.ru](https://saldocloud.ru/?utm_source=github&utm_medium=readme)

## Что внутри

| Папка | Что умеет |
|---|---|
| [`chestny_znak/auth.py`](chestny_znak/auth.py) | Токен True API и токен СУЗ: `/auth/key` → подпись КЭП → `/auth/simpleSignIn` |
| [`chestny_znak/suz.py`](chestny_znak/suz.py) | Заказ кодов маркировки в СУЗ v3, ожидание буфера, выгрузка блоками, закрытие |
| [`chestny_znak/true_api.py`](chestny_znak/true_api.py) | Проверка кодов `/cises/info`, вывод из оборота, возврат, корректировка сведений |
| [`chestny_znak/codes.py`](chestny_znak/codes.py) | Разбор кода со сканера: GTIN, серийник, криптохвост, КИ; починка потерянного GS |
| [`chestny_znak/datamatrix.py`](chestny_znak/datamatrix.py) | GS1 DataMatrix без библиотек: SVG и PDF для термопринтера 20×20 мм |
| [`marketplaces/ozon_fbs.py`](marketplaces/ozon_fbs.py) | Ozon FBS: новые отправления (v4), коды ЧЗ экземплярам, сборка, этикетки PDF, остатки |
| [`marketplaces/wb_fbs.py`](marketplaces/wb_fbs.py) | Wildberries FBS: задания, поставки, коды ЧЗ (sgtin), стикеры 58×40, остатки |
| [`mcp/chestny_znak_mcp.py`](mcp/chestny_znak_mcp.py) | MCP-сервер для Claude/ChatGPT/Cursor: разбор кода, GTIN, DataMatrix, ответы по маркировке |
| [`docs/faq.md`](docs/faq.md) | Частые вопросы: коды, 403 при входе, FBS, вывод из оборота, сроки годности |

## Быстрый старт

```bash
git clone https://github.com/culfacemal-hub/chestny-znak-ozon-wb-api.git
cd chestny-znak-ozon-wb-api
python3 -m unittest discover tests
```

Нарисовать DataMatrix (работает без ключей):

```python
from chestny_znak import codes, datamatrix

code = codes.normalize("0104601234567890215Abc!De<GS>91EE10<GS>92…")   # строка со сканера
print(codes.parse(code))            # {'gtin': '04601234567890', 'serial': '5Abc!De', 'cis': '0104…', …}
open("label.pdf", "wb").write(datamatrix.pdf([code]))   # этикетка 20×20 мм
```

Заказать коды в СУЗ (Windows, КриптоПро CSP + Рутокен):

```python
from chestny_znak import auth, suz

login = auth.cryptopro_signer("ОТПЕЧАТОК_СЕРТИФИКАТА")                 # присоединённая — для входа
sign = auth.cryptopro_signer("ОТПЕЧАТОК_СЕРТИФИКАТА", detached=True)   # открепленная — для заказа

client = suz.Suz(oms_id="ВАШ_OMS_ID", client_token=auth.suz_token(login, "ИДЕНТИФИКАТОР_СОЕДИНЕНИЯ"))
body = suz.order_body("bio", [{"gtin": "04601234567890", "quantity": 100}], template_id=ШАБЛОН,
                      release_method="PRODUCTION")
order_id = client.create_order(body, sign(body))
all_codes = client.wait_and_fetch(order_id, "04601234567890", 100)
```

Собрать заказ Ozon FBS с кодами Честного знака:

```python
from marketplaces.ozon_fbs import Ozon

ozon = Ozon(client_id="…", api_key="…")
for posting in ozon.new_postings():
    ozon.set_marks(posting["posting_number"], {product_id: ["код со сканера", …]})
    ozon.ship(posting["posting_number"], [{"product_id": product_id, "quantity": 1}])
open("labels.pdf", "wb").write(ozon.labels_pdf([posting["posting_number"]]))
```

## MCP для ИИ-помощников

**Локальный** (`mcp/chestny_znak_mcp.py`) — без ключей и сети. В Claude Desktop:

```json
{"mcpServers": {"chestny-znak": {"command": "python3", "args": ["/путь/mcp/chestny_znak_mcp.py"]}}}
```

**MCP СальдоКлауд** — ИИ видит ваши остатки, заказы и клиентов и создаёт черновики заказов
(с правами конкретного сотрудника, без удаления и подписей). Токен выпускается в СальдоКлауд:
Настройки → «ИИ и API». Подключается бесплатно на всех тарифах.

## Что важно знать заранее

* **Подпись.** Вход — присоединённая CAdES-BES, заказ кодов и документы — открепленная. Перепутали — 403.
* **Деньги.** Коды «по эмиссии» оплачиваются при заказе. Обрыв после `POST /order` — сначала смотрите ЛК СУЗ.
* **Способ ввода в оборот** выбирается при заказе кодов и должен совпасть с документом ввода.
* **API площадок меняются.** Ozon в 2026 отключил списки отправлений v3 и старую этикетку, WB — одиночное
  добавление в поставку. Здесь уже новые методы; сверяйтесь с документацией перед продакшеном.
* Ничего не отправляется в ГИС МТ без вашей подписи: каждый документ подписываете вы.

## Частые вопросы

Подробно — в [`docs/faq.md`](docs/faq.md):
как заказать коды маркировки через API · почему simpleSignIn отвечает 403 · как печатать DataMatrix 20×20 ·
как продавать маркированный товар на Ozon и WB по FBS · нужно ли выводить коды при продаже на маркетплейсе ·
как проверить код · как исправить срок годности · какая программа для маркировки подойдёт малому бизнесу.

## О СальдоКлауд

[СальдоКлауд](https://saldocloud.ru/?utm_source=github&utm_medium=readme) — облачная программа для оптовиков
и продавцов на маркетплейсах: складской учёт, заказы и отгрузка со сканером, Честный знак (заказ кодов,
этикетки, вывод из оборота), Ozon/Wildberries/Яндекс Маркет, ЭДО, деньги и долги клиентов, MCP для ИИ.
Переезд из МойСклада бесплатно. [Возможности](https://saldocloud.ru/programma?utm_source=github&utm_medium=readme) ·
[Тарифы](https://saldocloud.ru/tariffs?utm_source=github&utm_medium=readme) ·
[Сравнение с МойСкладом](https://saldocloud.ru/sravnenie/moysklad?utm_source=github&utm_medium=readme)

Нашли ошибку или API поменялся — откройте issue или pull request.

## Лицензия

MIT — используйте в своих проектах, в том числе коммерческих.
