# Deel reconcile

Сверка тоталов между вкладкой **Deel invoices** (документ 1) и вкладкой **payments**
(документ 2, «Deel template 2026») по ключу *Invoice Document / File name*, с покраской
совпавших сумм.

Суммы `Payment amount` из Deel invoices группируются по `Document #` и сверяются с
`Payment Amount (Payment Currency)` из payments (допуск настраивается, по умолчанию ±1).

## Два варианта

### 1. Google Apps Script — `deel_reconcile.gs`
Без установки чего-либо. Открыть таблицу → **Extensions → Apps Script**, вставить код,
заполнить `INVOICES_ID` / `PAYMENTS_ID`, запустить `reconcileDeel`. В меню таблицы
появится «Сверка Deel» (Сверить и покрасить / Снять покраску). Совпавшие ячейки суммы
в payments красятся зелёным.

### 2. Python — `deel_reconcile.py`
Через Google Sheets API.

```bash
pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib

export DEEL_INVOICES_SHEET_ID=...   # ID документа 1
export DEEL_PAYMENTS_SHEET_ID=...   # ID документа 2

python3 deel_reconcile.py                 # отчёт
python3 deel_reconcile.py --color         # + покраска совпавших в payments
python3 deel_reconcile.py --check         # код выхода 0/1 для CI
python3 deel_reconcile.py --out hist.csv  # сохранить отчёт (CSV дописывается, JSON — снимок)
python3 deel_reconcile.py --tolerance 0   # точное равенство
```

**Авторизация:** либо service account (`GOOGLE_APPLICATION_CREDENTIALS=/path/sa.json`,
расшарить обе таблицы на его email; для `--color` — с правом редактирования), либо OAuth
(`credentials.json` рядом со скриптом, токен сохранится в `token.json`).

## Конфиг
ID таблиц, имена вкладок, заголовки колонок, допуск и цвет — в блоке `КОНФИГ` сверху каждого
файла. Колонки ищутся по названию заголовка, а не по номеру.

## Безопасность
ID таблиц и любые креды (`credentials.json`, `token.json`, service-account ключи) **не**
коммитятся — см. `.gitignore`. ID задаются через переменные окружения / константы локально.
Выгрузки отчётов (`*.csv`, `*.json`) тоже игнорируются, т.к. содержат суммы.
