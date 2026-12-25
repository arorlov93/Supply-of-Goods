# Состояние проекта

Обновлено: 25 декабря 2026.

Статусы: PLANNED, IMPLEMENTED, TESTED, OPERATIONAL, BLOCKED, REQUIRES_HUMAN_ACTION.
Смешивать их нельзя. IMPLEMENTED не значит OPERATIONAL.

| Компонент | Статус | Доказательство |
|---|---|---|
| Аудит окружения | TESTED | Python 3.11.18, Node 22, psql 16, Docker и Redis установлены, но не запущены |
| Модель данных, достоверность | IMPLEMENTED | `backend/models/base.py` |
| Ворота допуска | TESTED | 7 тестов на объектах Gucci, Citibank Tampa, Vericon |
| Агент A, разборщики писем | TESTED | 8 тестов на настоящих письмах декабря, 5 образцов |
| Агент A, дедупликация | PLANNED | |
| Агент A, хранение | PLANNED | |
| Агент C, живой поиск | BLOCKED | нет ключей Tavily, Brave, Firecrawl |
| Агент B, Facebook | BLOCKED | нет доступа к аккаунту, нужен Remote Control или Chrome |
| Три телеграм-бота | BLOCKED | нет токенов BotFather |
| База PostgreSQL | BLOCKED | сервер не запущен, контейнер временный |
| Планировщик, работа без сессии | BLOCKED | нет постоянного сервера |
| Дашборд | PLANNED | |
| Оценщик по чертежам | IMPLEMENTED | рабочий прототип на объекте Gucci, 25.12 |
| База цен и сценарии | BLOCKED | нет таблицы расценок от владельца |

## Что работает прямо сейчас, одной командой

```
cd isp-platform && python scripts/demo_parse.py
```

Разбирает настоящие письма BuildingConnected, COMPASS и BidNet, выводит
проект, пакет, генподрядчика, сметчика с почтой и телефоном, адрес и срок
подачи. Непонятое письмо не теряется, а уходит в очередь на ручной разбор.
