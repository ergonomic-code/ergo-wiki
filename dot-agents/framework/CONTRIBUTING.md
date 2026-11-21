# Разработка фреймворка

## Проверка изменений

Для запуска нужны Python 3.10+ и зависимости из [requirements.txt](requirements.txt).
Для тестов также нужен pytest.
Из корня репозитория тесты запускаются командой:

```bash
python3 -m pytest -q dot-agents/framework/tests dot-agents/installer/tests
```

Пример ручного запуска из корня этого репозитория, который выступает одновременно проектом и рабочей копией фреймворка:

```bash
python3 dot-agents/framework/src/session_start.py --project-root "$PWD" --framework-root .
```
