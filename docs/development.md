# Сборка и команды

[Быстрый запуск](../README.md) · [Игроки и сценарии](guide.md)

Команды ниже выполняются в PowerShell из корня проекта. Создайте окружение и установите зависимости по [инструкции запуска](../README.md). Для команд в этом разделе активируйте окружение в текущем окне.

```powershell
.\.venv\Scripts\Activate.ps1
```

Если окружение не активировано, замените `python` на `.\.venv\Scripts\python.exe`.

## Сборка для Windows

```powershell
python -m pip install -r scripts/requirements-build.txt
python -m scripts.build_windows
```

Скрипт собирает автономный файл и проверяет отрисовку окна для встроенной экономики и простой [модели Python](python-model.md) в отдельном процессе. Результат появится в `dist\EconomySimulator.exe`. Если Windows блокирует замену открытого приложения, новая сборка получит имя `EconomySimulator-new.exe`. В репозитории хранятся исходники и скрипт сборки.

## Запуск без интерфейса

```powershell
python -m economy.simulator scenarios/default.json --output output/default.json
python -m economy.diagnostics output/default.json
python -m economy.reports.plot_results output/default.json --output output/default.png
```

Первая команда запускает тот же [пример](../scenarios/default.json), что и приложение. Диагностика проверяет, успели ли игроки к сроку, были ли покупки за весь период и после срока. Для изменения порога успеха добавьте, например, `--min-success 60`. По умолчанию порог равен 50%.

График строится из сохранённой истории. Он показывает средний остаток золота и долю купивших предмет по дням. Выходные пути считаются от рабочей папки. Повторный запуск перезаписывает результат по тому же пути.

## Сравнение двух сценариев

```powershell
python -m economy.simulator
python -m economy.compare output/results.json
```

Без аргументов симулятор запускает [вариант A](../scenarios/config_A.json) и [вариант B](../scenarios/config_B.json). Каждый профиль представлен одним игроком. В A инвестор покупает меч в день 4 и заканчивает с 25 золота, в B покупает меч в день 5 и заканчивает с нулевым балансом. Накопитель в обоих случаях покупает меч в день 5.

Результат сравнения шести метрик по каждому профилю сохраняется в `output/comparison.json`. Разница считается как B − A. Для своих вариантов задайте разные `name` и одинаковый набор активных профилей.

### Пример со случайными наградами

```powershell
python -m economy.simulator scenarios/stochastic_A.json scenarios/stochastic_B.json --output output/stochastic-results.json
python -m economy.compare output/stochastic-results.json --output output/stochastic-comparison.json
python -m economy.diagnostics output/stochastic-results.json
```

В каждом варианте три группы по 1 000 игроков. Цена улучшения меняется с 20 до 30. При вероятности награды 0,8 игрок за пять дней получает в среднем четыре выплаты. Одинаковый `seed` позволяет повторить случайные события по дням. Для наград, характеристик и решений используются независимые последовательности.

## Отчёт и замер производительности

```powershell
python -m economy.reports.run_report
python -m economy.reports.run_report --benchmark
```

По умолчанию сравниваются `stochastic_A.json` и `stochastic_B.json`. Чтобы проверить другую пару, передайте два пути к JSON в порядке A, B. Результаты сохраняются в `output/acceptance/`.

| Файл | Содержимое |
| --- | --- |
| `report.md` | Итоги, распределение золота (P10, медиана, P90), причины решений и ссылки на графики и данные |
| `results.json`, `comparison.json`, `progress.png` | Истории, разница между вариантами и график прогресса |
| `diagnostic-controls.json` | Настройки, истории и предупреждения для шести проблемных экономик и контрольного сценария |
| `benchmark.json` | При флаге `--benchmark` сохраняются параметры, версия Python, платформа и время расчёта с записью JSON |

Для собственных контрольных сценариев повторите аргумент `--diagnostic-case путь_к_файлу.json` для каждого файла. У сценариев должны быть разные имена.

Флаг `--benchmark` дополнительно запускает 10 002 игрока на 30 дней, по 3 334 игрока на профиль. Лимит замера — 300 секунд. Полная история этого прогона хранится во временной папке до записи метрик.

## Перебор цен улучшения

```powershell
python -m economy.reports.price_sweep
python -m economy.reports.price_sweep scenarios/stochastic_A.json --prices 10 15 20 21 25 30 40
```

По умолчанию проверяется каждая целая цена от 10 до 40 в `stochastic_A.json`. Скрипт меняет только `upgrade.price`. Доли купивших улучшение и успевших купить цель записываются в `output/price-sweep/results.json`, график — в `output/price-sweep/prices.png`.

В контрольном примере при цене 20 кирка сокращает путь к мечу. При цене 21 нужна ещё одна выплата до покупки кирки. После этого обоим путям требуется одинаковое число выплат, поэтому «Умный игрок» продолжает копить.

## Проверки

```powershell
python -m unittest -v
python -m ruff check .
python -m ruff format --check .
```

Для автоматического форматирования используйте `python -m ruff format .`.

### Контрольные сценарии диагностики

Запустите `python -m unittest tests.test_diagnostics -v`, чтобы проверить ожидаемые сигналы. В одном сценарии могут сработать несколько проверок.

| Сценарий | Ожидаемый результат |
| --- | --- |
| [Нет выплат](../scenarios/blocked.json) | `unreachable_goal` |
| [Дорогой предмет](../scenarios/expensive_item.json) | `too_expensive` |
| [Короткий срок](../scenarios/late_goal.json) | `late_purchases` и `deadline` |
| [Дефицит золота](../scenarios/scarce.json) | `resource_deficit` и `low_success` |
| [Избыток золота](../scenarios/surplus.json) | `resource_surplus` |
| [Лидер](../scenarios/leader.json) | `dominant_strategy` |
| [Контроль](../scenarios/control.json) | Без предупреждений |

Если стартового золота не хватает и заработать нельзя даже с улучшением, диагностика выдаёт `critical`. Остальные сигналы имеют уровень `warning`. Для проверки цены и срока симулятор сравнивает максимальную сумму с улучшением и без него.

- Дефицит возникает, если хотя бы половина группы не купила предмет и к концу симуляции не накопила его цену.
- Избыток возникает, если хотя бы половине покупателей к концу симуляции хватает остатка ещё на одну покупку. Для бесплатного предмета проверки дефицита и избытка пропускаются.
- Стратегия считается доминирующей, если по доле успевших к сроку лучшая группа опережает вторую минимум на 20 процентных пунктов.

Для проверки отдельных сценариев используйте команды ниже.

```powershell
python -m economy.simulator scenarios/expensive_item.json --output output/expensive_results.json
python -m economy.diagnostics output/expensive_results.json
python -m economy.simulator scenarios/late_goal.json --output output/late_results.json
python -m economy.diagnostics output/late_results.json
```

## Структура проекта

| Каталог | Содержимое |
| --- | --- |
| `economy/` | Симуляция, аудитория, метрики, диагностика, сравнение A/B и работа с JSON |
| `economy/ui/` | Окно приложения, формы, вкладки и интерактивные графики |
| `economy/models/` | Открытие Python-моделей, запуск, проверка и анализ результатов |
| `economy/balance/` | [Подбор параметров и проверка стабильности](balance.md) для обоих видов экономики |
| `examples/` | Самостоятельная экономика для загрузки через интерфейс |
| `economy/reports/` | Отчёты HTML и Markdown, эксперимент с ценами и построение PNG |
| `scenarios/` | JSON для демонстрации, сравнения и проверок |
| `tests/` | Тесты модели, интерфейса и командной строки |
| `scripts/` | Сборка Windows и её зависимости |
| `docs/` | Снимки окна и пример результата |
| `output/` | Результаты локальных запусков |
| `build/`, `dist/` | Рабочие файлы сборки и готовое приложение |

В [simulator.py](../economy/simulator.py) функция `validate` проверяет настройки, `run_one` рассчитывает дни одного игрока, `run_batch` запускает группы, а `build_result` собирает результат. Правила аудитории находятся в [audience.py](../economy/audience.py), метрики — в [metrics.py](../economy/metrics.py).

В начале дня начисляется награда, затем игрок делает покупки. Можно купить улучшение и предмет в один день. После покупки цели расчёт продолжается до конца периода. Для каждого дня выполняется равенство `balance_before + earned - spent == balance`.
