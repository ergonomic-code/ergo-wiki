# Разработка Johnny

## Проверка изменений

Для запуска нужны Python 3.10+ и зависимости из [requirements.txt](requirements.txt).
Для тестов также нужен pytest.
Из корня репозитория тесты запускаются командой:

```bash
python3 -m pytest -q johnny
```

Пример ручного запуска из корня этого репозитория:

```bash
python3 johnny/src/session_start.py --project-root "$PWD" --johnny-root johnny
```

## Хук в репозитории Johnny

В [настройке хука этого репозитория](../.codex/config.toml) значением `JOHNNY_ROOT` по умолчанию служит `johnny`.
Если переменная уже задана непустым значением, хук использует его.

## Проверка шаблона

Запустите тесты из корня репозитория:

```bash
python3 -m pytest -q johnny/tests/test_codex_hook_template.py
```
