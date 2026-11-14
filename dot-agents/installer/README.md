# Подключение к Codex

[Шаблон хука](templates/codex-hooks.json.template) запускает загрузчик при старте сессии.
Параметры — пути относительно корня целевого Git-проекта:

| Параметр | Путь при подключении репозитория в `.agents/ergo` |
| --- | --- |
| `session_start_path` | `.agents/ergo/dot-agents/framework/src/session_start.py` |
| `config_path` | `.agents/modules.yaml` |

Поле `config_path` указывает на [конфигурацию подключённых модулей](../framework/configuration.md).

`additionalContextLimit: 0` запрашивает передачу контекста без усечения.

## Проверка шаблона

Из корня репозитория:

```bash
python3 -m pytest -q dot-agents/installer/tests
```
