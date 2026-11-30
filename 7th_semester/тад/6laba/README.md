# ПР6. Мультиагентное обучение — вариант Б1

Только **MPE2 Simple Spread + PettingZoo Parallel API + PPO Ray RLlib**. FlySwarm, `agent.py`, `reward.py` и четырёхстороннее сравнение R/A/P/C не используются. Условие: [task.md](task.md), [PDF](6%20практическая.pdf), [чеклист](Чеклист.md).

## Выполненная работа

Два полных обучения завершены: по **100 000 шагов среды / 300 000 переходов агентов**. Итоговая оценка — по 20 общим новым seed, везде `local_ratio=0.5`.

| Стратегия | Return, mean ± SD | Расстояние покрытия ↓ | Парные столкновения ↓ |
| --- | --- | --- | --- |
| Random | −56.134 ± 13.484 | 2.221 ± 0.542 | 1.800 ± 1.908 |
| PPO global | −40.944 ± 13.630 | 1.329 ± 0.510 | 23.150 ± 12.432 |
| PPO mixed | −34.486 ± 9.943 | 1.342 ± 0.370 | 2.800 ± 4.491 |

В этой серии mixed уменьшил столкновения относительно global, при слегка большем расстоянии покрытия. Это результат одного обучения на режим, не доказательство устойчивости к другим seed обучения. Повторная оценка совпала точно; отдельно повторено короткое тестовое обучение с совпадением финальных весов (не полный опыт).

Готовы [отчёт Markdown](REPORT.md), [DOCX](report/Гуртякин_ЕА_КИ23-16_1б_ТАД_ПР6.docx), [метрики](output/metrics.csv), [визуальные эпизоды](output/replays/), [вопросы](Вопросы_к_защите.md) и [ответы](Ответы_к_защите.md). Чекпойнты сохранены локально и исключены из Git. Тесты отчёта проверяют целостность полного опыта и пропускаются, если его локальные чекпойнты отсутствуют; остальные тесты самодостаточны.

## Протокол до обучения

[protocol.json](protocol.json) фиксирует гипотезу: смешанная награда может уменьшить столкновения ценой худшего покрытия относительно чисто общей. Неподтверждение гипотезы и отсутствие улучшения над Random — допустимые результаты, не повод изменять тест или бюджет.

- `simple_spread_v3`: 3 агента, 3 цели, 50 совместных шагов, `Discrete(5)`. Наблюдение — 18 чисел: скорость/позиция, относительные позиции целей и соседей, коммуникации соседей.
- Два обучения: `local_ratio=0.0` и `0.5`, seed 42, идентичные начальные веса, одна общая политика `shared` без agent ID. Policy MLP 64–64 tanh, отдельный critic 64–64; critic **не централизованный**.
- На режим **100 000 env steps = 300 000 agent steps**; 50 итераций по 2000 совместных шагов. PPO: 10 SGD-эпох, minibatch 300 агентских переходов, lr 0.0003, gamma 0.99, GAE lambda 0.95, clip 0.2, entropy 0.01; rollout fragment 50. CPU, 2 потока Torch, 0 remote env runners.
- Предварительный Random baseline: seed 1001–1005. Независимая оценка всех трёх стратегий: общие seed 2001–2020, **везде test local_ratio=0.5**. PPO `explore=False`, Random — равномерные действия с отдельным RNG эпизода.
- Оценивается финальный чекпойнт по фиксированному бюджету: нет выбора по тестовым seed и сравнения несопоставимых обучающих наград.

## Изолированное окружение и запуск

Из каталога `6laba`; Python **3.11**, зависимости закреплены в `pyproject.toml` и `uv.lock`. `uv sync --locked` создаёт локальную `.venv`, не устанавливает пакеты в системный Python. Нужен установленный `uv`. Не обновляйте зависимости во время опыта.

```bash
uv sync --locked
# Полный реальный опыт (два обучения, оценка, повтор оценки, графики/GIF)
uv run --locked python experiment.py
# Продолжение при тех же коде, зависимостях и протоколе
uv run --locked python experiment.py --resume
# Отчёт из завершённых реальных результатов, без обучения
uv run --locked python report.py --output ./output
```

```bash
# Короткая проверка интеграции, НЕ итоговые результаты
uv run --locked python experiment.py --smoke
uv run --locked python experiment.py --smoke --resume
# Отдельный каталог полного опыта
uv run --locked python experiment.py --output ./output-another
uv run --locked python experiment.py --output ./output-another --resume
uv run --locked python report.py --output ./output-another
# Тестирование и стиль
uv run --locked pytest -q
uv run --locked ruff check spread.py experiment.py report.py tests
uv run --locked ruff format --check spread.py experiment.py report.py tests
```

По умолчанию полный опыт пишет в `output`, smoke — в `output-smoke` относительно каталога скрипта; `report.py` читает `ROOT/output`. `--output` не меняет место отчёта: он всегда создаётся в `6laba/REPORT.md` и `6laba/report/Гуртякин_ЕА_КИ23-16_1б_ТАД_ПР6.docx`, титульные данные — из `../sfu.toml`. Успешная повторная генерация заменяет предыдущий отчёт. При отказе старый отчёт не считается результатом новых входных данных.

`--resume` повторно использует **только завершённые стадии** обучения. Незавершённый режим обучается заново, не продолжается с середины итерации. `config.json` должен совпадать по протоколу, smoke и SHA-256 `experiment.py`, `spread.py`, `protocol.json`, `pyproject.toml`, `uv.lock`. При изменении настроек нужен новый каталог; не подменяйте метрики или маркеры завершения.

### Почему именно эти версии

Python 3.11, MPE2 **1.1.0**, PettingZoo 1.25.0, `ray[rllib]` 2.40.0, Torch 2.5.1, NumPy 1.26.4. MPE2 1.1.0 намеренно закреплён: содержит `simple_spread_v3`; в 1.2.0 этого модуля нет. Не заменять на v4. Для Ray явно выбран старый API (RLModule/Learner и ConnectorV2 отключены). `Algorithm` работает локально с `NoopLogger`, **без `ray.init`, кластера и удалённых акторов**. Отсутствие кластера не означает отсутствие RLlib. Сохраняется полный RLlib checkpoint; `Policy.from_checkpoint(...)["shared"]` загружает политику для теста. Хэши весов до сохранения и после загрузки проверяются. Для безэкранного рендера скрипты устанавливают SDL dummy-драйверы.

## Метрики: единицы важнее названий

Для шага t: `D_t = sum_landmarks min_agents distance`, `C_t = sum_{i<j} I(distance < radius_i+radius_j)`. Награда агента: `r_i=-(1-a)D_t-a*c_i`, где `c_i` считает других перекрывающихся агентов, самостолкновений нет.

- **team_return**: `sum_t mean_3 reward_i(t)`, а не сумма наград трёх агентов. RLlib логирует сумму агентов; при записи `train_team_return` она делится на 3.
- **coverage_distance**: среднее по 50 post-step состояниям от `D_t`; меньше лучше. Это **расстояние, не процент покрытия**.
- **collision_pairs**: сумма `C_t` за 50 шагов, пара учитывается один раз за шаг, максимум 150. Длительный контакт учитывается повторно; это не число уникальных аварий или агентов.
- **final_coverage_distance**: `D_50`, не начальное расстояние и не среднее.
- При test ratio=0.5: **`team_return = -25*coverage_distance - collision_pairs/3`**. Report проверяет связь на каждом эпизоде.
- Итог — среднее и **выборочное SD (ddof=1)** по эпизодам. Парные разности — `mixed − global`, на тех же seed; для return лучше положительная, для расстояний/столкновений отрицательная.

Уровни обучающих кривых при разных ratio **нельзя сравнивать напрямую**. 20 seed оценки — 20 начальных условий, **не 20 независимых обучений**. `reproducibility.json` повторяет оценку **тех же чекпойнтов**, а не обучение. SD и число seed с улучшением не доказывают статистическую значимость. Один seed обучения и ограниченный бюджет не гарантируют улучшения или устойчивого превосходства.

## Артефакты и схема входа отчёта

| Файл | Назначение / схема |
| --- | --- |
| `protocol.json` | Заранее заданные гипотеза, seed, бюджет и правила выбора |
| `output/config.json` | Протокол, smoke и SHA-256 кода/зависимостей |
| `output/environment.json` | Python, пакеты, ОС/CPU, потоки, API, наблюдения/действия |
| `output/random_baseline.csv`, `random_baseline_summary.json` | 5 предварительных эпизодов и mean/SD |
| `output/training_{ppo_global,ppo_mixed}.csv` | `iteration,env_steps,agent_steps,train_team_return,episode_len_mean,seconds` |
| `output/training_*.json` | Фактический бюджет, seed/ratio, число параметров, время, хэши весов, путь checkpoint |
| `output/checkpoints/<regime>/` | Полный RLlib checkpoint и `completed.json` завершённой стадии |
| `output/evaluation.csv` | `policy,seed,local_ratio,steps,team_return,coverage_distance,collision_pairs,final_coverage_distance`; 60 строк |
| `output/metrics.csv`, `metrics.json` | По политике: `n_episodes`, `{team_return,coverage_distance,collision_pairs}_{mean,std}` |
| `output/paired_differences.csv` | `seed,delta_team_return,delta_coverage_distance,delta_collision_pairs` |
| `output/paired_summary.json` | По метрике: mean_difference, sample_std, mixed_better_episodes, n_episodes |
| `output/reproducibility.json` | Совпадение повторной оценки того же чекпойнта для каждой политики |
| `output/replays/{random,ppo_global,ppo_mixed}_seed2001.gif` | Один предзаданный визуальный эпизод каждой стратегии: 51 кадр по 100 мс; GIF может объединять одинаковые кадры |
| `output/visual_analysis.json` | Policy, seed, путь GIF, средняя/конечная дистанция и число парных контактов того же эпизода |
| `output/comparison.png`, `training.png` | Независимая оценка и отдельные кривые обучения |
| `output/summary.json` | complete/smoke, protocol, environment, training, metrics, paired_differences, visual_analysis, identical_initial_weights |
| `REPORT.md`, `report/*.docx`, `report/figures/*.png` | Производные отчёты и кадры 0/25/50 из реальных GIF |

Генератор не импортирует RLlib и не обучает модели. Он отказывается от smoke, незавершённого опыта, менее 10 тестовых эпизодов (полный протокол требует именно 20), несовпадающих seed/бюджетов/конфигураций/метрик, отсутствующих чекпойнтов, графиков или GIF. Метрики пересчитываются из сырых эпизодов, парные разности и сводки сверяются, история обучения проверяется по всем 50 итерациям. Наличие файлов не заменяет их согласованность. Генератор не доказывает подлинность файлов и не пересоздаёт обучение.

Для каждой обученной политики отчёт анализирует количественные показатели seed 2001, показывает реальные кадры и ссылку на GIF. Не выдумывает роли агентов, монотонное сближение или успешное занятие целей по одной средней дистанции. Подробные качественные наблюдения требуют непосредственного просмотра GIF; при наличии согласованного поля `qualitative_observation` в visual_analysis и summary оно включается как наблюдение автора.

Вопросы и ответы для защиты: [Вопросы_к_защите.md](Вопросы_к_защите.md), [Ответы_к_защите.md](Ответы_к_защите.md). Реальные числа и вывод по гипотезе — только в сгенерированном `REPORT.md`, не в заранее написанном шаблоне.
