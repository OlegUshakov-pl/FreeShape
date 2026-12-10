# FreeShape 3.1.0 — Аудит проекта и рекомендации

**Дата:** 2026-12-10
**Репозиторий:** `D:\ai_projects\FreeShape` (ветка `dev`)
**Тип аудита:** read-only (исходный код не изменялся, кроме создания本报告)

---

## Содержание

1. [Аудит архитектуры и качества кода](#1-аудит-архитектуры-и-качества-кода)
2. [Рекомендации по библиотеке запасных частей](#2-рекомендации-по-библиотеке-запасных-частей)
3. [Рекомендации по MCP-серверу для Ollama](#3-рекомендации-по-mcp-серверу-для-ollama)
4. [Итоговый приоритетный план](#4-итоговый-приоритетный-план)

---

## 1. Аудит архитектуры и качества кода

### 1.1 Обзор архитектуры

Проект имеет реальную, пусть и неформально закреплённую, слоистую архитектуру:

```
┌─────────────────────────────────────────────────────────────────────────┐
│ Точки входа: start.py → bootstrap.py; python -m freeshape (__main__)     │
│ worker-режимы: --step-worker / --hlr-worker / --sim-worker /            │
│               --blend-worker / --self-test                              │
├─────────────────────────────────────────────────────────────────────────┤
│ UI: freeshape/ui/*  (PySide6 + OpenGL)                                  │
│   mainwindow / viewport / sketcher / dialogs / assembly_ui /            │
│   drawing_ui / simulation_ui / panels / icons / theme …                 │
├─────────────────────────────────────────────────────────────────────────┤
│ Документы / домен:                                                      │
│   document.Document, assembly.AssemblyDoc, drawing.DrawingDoc,          │
│   history, naming, variables, plugins                                    │
├─────────────────────────────────────────────────────────────────────────┤
│ Features: features.py (RUNNERS, reference resolution),                   │
│   sketch.py / sketch_ops.py (solver), sheetmetal.py, simulation.py,     │
│   stdparts.py, mate_connectors.py, measure.py, nesting.py               │
├─────────────────────────────────────────────────────────────────────────┤
│ Геометрия: kernel.py — обёртка над OCP (OpenCascade), mesh, STEP/STL/   │
│   BREP I/O, дисковые кэши, HLR, потоки                                  │
│ Публичный plugin API: api.py (тонкий стабильный фасад над kernel)       │
├─────────────────────────────────────────────────────────────────────────┤
│ Утилиты: expr.py (безопасный AST-парсер + единицы), units.py,          │
│   plugins.py, script.py, updates.py, worker-модули                       │
└─────────────────────────────────────────────────────────────────────────┘
```

Зависимости в основном направлены вниз: UI импортирует домен и kernel, домен — kernel + features, kernel — только OCP/numpy. Нет облачных зависимостей, кроме единственной read-only проверки версии через GitHub.

**Ключевые модули:**

| Модуль | ~строк | Ответственность |
|---|---|---|
| `freeshape/kernel.py` | ~4 230 def | Вся геометрия OCP: примитивы, булевы, скругления, оболочки, sweep/loft, резьбы, mesh, STEP/STL/BREP, кэши, HLR |
| `freeshape/features.py` | ~2 940 | RUNNERS, параметры feature, разрешение ссылок (граней/рёбер/точек/областей) |
| `freeshape/document.py` | ~905 | `Document`: список feature, undo/redo (200 шагов, JSON + дедуп блобов), SHA1-инкрементальный кэш, конфигурации, save/load |
| `freeshape/sketch.py` + `sketch_ops.py` | 868 + 871 | Модель эскиза, solver, region logic |
| `freeshape/assembly.py` / `drawing.py` | 1 600 / 1 727 | Mate-солверы, BOM, чертежи, PDF/DXF |
| `freeshape/plugins.py` | 602 | Загрузка плагинов, реестры, `Host`, script runner |
| `freeshape/api.py` | 239 | Стабильный публичный API (`__all__` из 26 имён) |
| `freeshape/expr.py` | 361 | Безопасный AST-вычислитель с размерным анализом — **без `eval()`** |
| `freeshape/ui/*` | ~22 000 | PySide6 UI; `mainwindow.py` (4 802) — центральный контроллер |
| `freeshape/bootstrap.py` | 150 | Первый запуск: создание `.venv`, pip install, рестарт |

**Точки входа:** `start.py` → `bootstrap.launch()` → `__main__.main()`. Версия объявлена в трёх местах (`pyproject.toml:7`, `freeshape/__init__.py:10`, docs) без автоматической проверки一致性.

### 1.2 Проблемы качества кода

**Структурный долг:**
- `kernel.py` — god-модуль на ~4 200 строк с ~180 функциями (геометрия + I/O + кэши + HLR + потоки в одном пространстве имён). Крупнейший риск поддерживаемости.
- `ui/mainwindow.py` (4 802 строки, ~230 методов); отдельные методы 100–200 строк (`_build_topbar` ~198, `_build_ui` ~139).
- Также очень крупные: `ui/sketcher.py` (3 525), `ui/dialogs.py` (3 329), `ui/viewport.py` (2 660), `features.py` (2 939), `ui/assembly_ui.py` (1 781).

**Дублирование и связанность:**
- Три типа документов (`Document`, `AssemblyDoc`, `DrawingDoc`) реализуют `to_json`/`from_dict`/save/load независимо — паттерны похожи, но разошлись.
- Глобальные мутабельные состояния: `document.PROGRESS`, `plugins.CURRENT_DOC[0]`, `plugins._HOST`, `features.LINK_SOURCE_STAMP`, `kernel._STEP_CACHE`. Поведение зависит от состояния процесса, осложняет тесты и конкурентность.
- Циклические импорты обходятся отложенными импортами внутри методов (`document.py` → `from . import plugins as _P` и т.д.) — рабочий, но хрупкий приём.
- `ui/numparse.py` — чистый re-export `expr.py`; два имени для одного API.

**API и типизация:**
- `api.py` — сильная сторона (малый фасад с контрактом стабильности), но: непоследовательная валидация (`box`/`cylinder` проверяют позитивность, `cone`/`sphere` — нет), `union()` не разворачивает вложенные списки.
- Из ~2 663 функций только ~227 имеют аннотацию возврата. Публичный API почти нетипизирован.
- Магические строки вместо `TypedDict`/dataclass/enum: типы feature, ключи конфигов, ссылки на плоскости.

**Обработка ошибок:**
- Сильные стороны: rebuild-цикл в `document.py:485–512` изолирует ошибки каждой feature с откатом частичных эффектов; атомарное сохранение (`fsync` + `os.replace`); изоляция ошибок плагинов.
- Проблемы:非常 много широких `except Exception` (kernel — 53, mainwindow — 32, dialogs — 13), часто без диагностики; `traceback.print_exc()` в библиотечном коде; `KernelError` — пустой subclass `Exception` без иерархии/кодов.

**Стиль:** нет маркеров `TODO/FIXME/HACK` в исходниках — реально чисто. Есть совместимые шимы без documented horizon (`ui/numparse.py`, `parity.py`, миграции). Много однобуквенных локальных переменных в геометрии.

### 1.3 Тестирование

- **109 тестовых файлов**, ~2 385 assert, ~213 `tmp_path`. `conftest.py` изолирует autosave и отключает плагины/обновления.
- Тесты смешанные: unit + headless GUI (~70 файлов создают `QApplication`, `QT_QPA_PLATFORM=offscreen`).
- **Хорошо покрыто:** параметрическое ядро, скетч-solver (fuzz-тест на 424 строки), undo/redo, save/load/export, плагины, безопасность выражений, симуляции, сотни regressions на реальные баг-репорты.
- **Пробелы:**
  - Нет измерения покрытия (нет `pytest-cov`, coverage-конфига) — нельзя назвать число.
  - **CI запускает pytest только на macOS** (`mac.yml:118–119`); Windows/Linux — только `--self-test` smoke check.
  - Нет отдельного workflow на push/PR — PR не гейтится тестами.
  - Нет property-based testing (Hypothesis); fuzz самописный.
  - `bootstrap.py`, worker-ошибки, `updates.py`, kernel I/O failure paths — вероятно не покрыты.

**CI:** `mac.yml` (сборка Windows/macOS/Linux + release), `deb.yml`, `deb-compatibility.yml` (матри Debian/Ubuntu), `retry-mac.yml`. Версии action закреплены, Python 3.12. Но `pip install --upgrade pip` + непинные requirements → dependency drift между сборками.

### 1.4 Безопасность и зависимости

1. **Непинные зависимости** — только нижние границы (`cadquery-ocp>=7.7`, `PySide6>=6.5`, …). OCP 8 уже хеджируется в `api.py:99–101`, PySide6 7 — нет. Нет lockfile/hash pinning.
2. **Плагины выполняют произвольный Python по дизайну** — `exec_module` (`plugins.py:267–270`), `compile/exec` (`plugins.py:591–598`). Нет запроса доверия, подписи или песочницы. В `.fshape` могут быть `plugin_copies`; открытие чужого файла само по себе код не выполняет, но плагин из папки загрузится.
3. **Выражения безопасны** — allowlisted AST walker в `expr.py`, variable substitution через `float()`, активные инъекционные тесты. Заметная сила.
4. **Нет `pickle`/`marshal`** — сериализация JSON + base64 BREP. `blend_worker` использует `multiprocessing.connection` с `os.urandom(24)` auth key.
5. **Парсинг файлов** — OCP STEP/STL через try/except fallback; нет лимита размера base64-блоба в `.fshape` (злонамеренный файл может встроить гигабайты).
6. **Subprocess** — везде списки аргументов, без `shell=True`, command injection не найден.
7. **Сеть** — `updates.py`: TLS + проверка сертификата, лимит 1 МБ, фиксированный URL, opt-out через `FREESHAPE_NO_UPDATE_CHECK`. Низкий риск.
8. **Лицензия** — GPL-3.0-or-later, `LICENSE` + `THIRD-PARTY-NOTICES.txt` на месте.

### 1.5 Сильные стороны (сохранить)

1. Настоящий B-rep параметрический движок с SHA1-инкрементальным кэшем и изоляцией ошибок feature.
2. Малый стабильный plugin API (`api.py`) + сохранённые копии геометрии, чтобы файлы открывались без плагинов.
3. Безопасная система выражений/единиц (`expr.py`).
4. Offline-first и приватность: нет телеметрии, проверка версии отключаема.
5. Изоляция "неубиваемых" OCP-операций в subprocess (STEP import, HLR, simulation, fillet/chamfer с таймаутом).
6. Атомарные сохранения + дедуп блобов в undo-снимках.
7. Комплексная упаковка/релизы для Windows/macOS/Linux + Debian matrix + self-test с балочной теорией.
8. Большая регрессионная сюита, кодирующая реальные баги пользователей.
9. Нуль `TODO/FIXME` в исходниках; согласованное использование `from __future__ import annotations`.
10. Тщательная документация (`USER_GUIDE.md` 512 строк, release notes, PLUGINS.md, BUILDING.md).

### 1.6 Приоритетные улучшения

#### P0 — сделать первыми (высокая цена, малая/средняя стоимость)

| # | Улучшение | Оценка | Обоснование |
|---|---|---|---|
| 1 | Отдельный CI workflow `tests` на push/PR (Linux + Windows), `pytest-cov`, артефакт отчёта, `requirements-dev.txt` | 0.5–1 день | PR сейчас не тестируются вообще |
| 2 | Пиinning версий / lockfile с хэшами (`<8` для OCP, `<7` для PySide6); унифицировать политику Python в `pyproject.toml` и `bootstrap.py:20` | 0.5–1 день | Предотвращает тихую поломку сборок и supply-chain drift |
| 3 | Устранить дублирование версии: единый источник, стартовый тест согласованности | 2–4 ч | Избегаем рассинхрона релизных метаданных |
| 4 | Явно документировать модель доверия плагинов (README/PLUGINS.md + предупреждение при первом включении) | 0.5 дня | Плагины выполняют произвольный код по дизайну |

#### P1 — следующий уровень (структурные, средняя стоимость)

| # | Улучшение | Оценка |
|---|---|---|
| 5 | Разбить `kernel.py` на пакет (`kernel/geometry.py`, `boolean.py`, `blend.py`, `io.py`, `mesh.py`, `hlr.py`, `caches.py`, `threading.py`) с facade-совместимостью | 1–2 недели |
| 6 | Выделить controller/action-registry из `ui/mainwindow.py` (цель <1 500 строк) | 2–3 недели |
| 7 | Типизированные модели feature-параметров и ссылок (`TypedDict`/dataclass), постепенный `mypy`/`pyright` в CI | 1–2 недели |
| 8 | pytest на всех трёх платформах + marker `@pytest.mark.ui` для разделения headless/GUI | 1 день |
| 9 | Заменить разрозненные глобалы на `AppContext`/registry (`PROGRESS`, `CURRENT_DOC`, `_HOST`, кэши) | 3–5 дней |
| 10 | Покрыть тестами `bootstrap.py`, workers, `updates.py`, kernel I/O failure paths; цель ≥60% overall, ≥85% для `expr.py`/`document.py` | 3–5 дней |

#### P2 — позже (полировка)

| # | Улучшение | Оценка |
|---|---|---|
| 11 | Иерархия исключений (`FeatureError`, `InvalidReference`, `GeometryFailure`), аудит 53 широких `except Exception` в kernel | 4–6 дней |
| 12 | `DocumentBase` для общего save/load/dirty/uid/version у трёх типов документов | 4–6 дней |
| 13 | Удаление совместимых шимов по расписанию + `docs/developer/ARCHITECTURE.md` | 2–3 дня |
| 14 | `ruff`/`black` с baseline в CI | 2–3 дня |
| 15 | Выровнять валидацию в `api.py`, добавить type hints всем функциям | 1–2 дня |
| 16 | Ограничить размер импортируемых блобов в `.fshape` | 1 день |

**Итог по разделу:** FreeShape — функционально богатое, хорошо протестированное десктопное CAD-приложение с здравой слоистой основой и рядом образцовых инженерных решений. Главные обязательства — монолитные модули, нетипизированный/глобально-связанный API, CI без тестов на PR и непинные зависимости. P0-пункты малы и дают немедленное снижение риска; P1 №5 (разбиение kernel) — самая impactful структурная инвестиция.

---

## 2. Рекомендации по библиотеке запасных частей

### 2.1 Резюме

В проекте **уже есть зачатки** библиотеки запчастей:

- `freeshape/stdparts.py` — готовый offline параметрический генератор стандартных деталей (ISO 4762/10642/4017 винты, ISO 4032 гайки, ISO 7089 шайбы, ISO 8734 штифты, подшипники, heat-set inserted) с size-таблицами, кэшем (`_CACHE`, 200 записей) и детерминированными именами/цветом.
- `freeshape/ui/assembly_ui.py` — панель «Standard parts» с combo box family/size/length и quantity.
- `AssemblyDoc` — модель instance/source, где `{"kind": "std", "family", "size", "length"}` уже полноценный portable source, разрешаемый офлайн через `stdparts.build()`, с BOM и embedded-BREP fallback.
- Plugin API, `CommandContext.add_feature`/`add_shape`, import/export воркеры, BREP/STEP packing, home thumbnails, QSettings recents.

**Рекомендация:** не строить с нуля, а **обобщить существующий `std` механизм в first-class каталог** — пакет `freeshape/parts_library/`, добавляющий метаданные, категории, поиск, скоупы (user/project/bundled), версионирование, миниатюры и UI-браузер, используя `stdparts` как встроенный параметрический провайдер и `{"kind": ...}` source как контракт вставки.

### 2.2 Цели и SCOPE

**Должно Provide:**
1. Каталог стандартных и переиспользуемых деталей (крепёж, подшипники, профили, электронная фурнитура, 3D-печатные детали, favorites), starting с 8 семейств `stdparts.FAMILIES`.
2. Богатые метаданные: standard/обозначение, supplier part number, размеры, материал, покрытие, совместимость, теги, URL.
3. Параметрические варианты с поиском/фильтрацией (категория, стандарт, размер, материал, поставщик, free-text).
4. Вставка в Part Studio (undoable `import` feature) и Assembly (instance с library source), обе через drag-and-drop.
5. Offline-first — локальные JSON + BREP/STEP, без аккаунта и сети.
6. Interoperability — экспорт в STEP/STL/BREP и импорт существующих деталей в библиотеку.

**Не входит в начальные версии:** облачная синхронизация, маркетплейс, автоматическая загрузка у поставщиков, изменения семантики sketch/feature, замена mate-солвера (библиотека даёт только connector hints).

### 2.3 Модель данных

**Разделение:** catalog entry (definition, на диске) → part source (ссылка в документе) → placed instance / feature (с geometry-копией, документ открывается без библиотеки).

Пример source:
```json
{"kind": "lib", "lib": "bundled", "id": "iso4762",
 "family": "iso4762", "size": "M5", "length": 16}
```

**Идентичность:** `uid` (стабильный UUID), `key` (`namespace/family`, напр. `iso/4762`), `variant_key` (sha1 канонических параметров), `revision` (документ хранит точную revision для воспроизводимости).

**Иерархия:** плоское `category → entries` + `tags`; поиск плоский с категорией как фильтр-фасетом, без глубокого онтология-дерева.

**Схема `part.json`** (JSON, не YAML — все форматы проекта JSON, не хочется новая зависимость):

```json
{
  "schema": "freeshape-part/1",
  "uid": "0d1e...",
  "key": "iso/4762",
  "revision": 2,
  "name": "Socket head cap screw — ISO 4762",
  "category": "Fasteners",
  "tags": ["bolt", "screw", "metric", "hex-socket"],
  "standard": {"body": "ISO", "code": "4762", "year": 2003},
  "suppliers": [{"name": "Misumi", "sku": "SNSS-M5-16", "url": "..."}],
  "material": {"default": "steel 8.8", "options": ["steel 8.8", "A2", "A4"]},
  "finish": "zinc plated",
  "units": "mm",
  "geometry": {
    "kind": "parametric",
    "provider": "stdparts",
    "family": "iso4762",
    "params": [
      {"key": "size", "label": "Size", "type": "choice",
       "values": ["M2", "M2.5", "..."], "default": "M5"},
      {"key": "length", "label": "Length", "type": "choice",
       "values_from": "lengths_for(size)", "unit": "mm"}
    ],
    "preview_variant": {"size": "M5", "length": 16}
  },
  "connectors": [
    {"name": "head bearing face", "kind": "face",
     "selector": "planar@z=0", "axis": [0,0,1]}
  ],
  "preview": {"thumbnail": "iso4762_M5_16.png"},
  "notes": "Threads are modelled as plain cylinders."
}
```

`geometry.params` использует тот же формат field-схем, что `Api.number/choice/integer` в `plugins.py:140-183` — property editor можно переиспользовать с `FeatureDialog`. `connectors` — selector hints, разрешаемые в индексы через `mate_connectors.candidates()`.

**Parametric vs static:** parametric — recipe (`stdparts.build`, или `.fshape` + configuration row через `Document.from_dict`/`state_for`); static — `.brep` sidecar (точная геометрия), STEP оставляем для interchange; hybrid — parametric + кэшированный BREP для preview/fallback.

**Версионирование:** `schema` с forward-compatible чтением (`d.get(...)`), `revision` на entry, digest-ключи кэша включают revision, fallback на embedded BREP с предупреждением при отсутствии точной revision.

**Миниатюры:** PNG через тот же offscreen render path, что `home.py`; sha1 от `lib_uid + variant_key`; ленивая генерация, `QThreadPool`/`QTimer.singleShot(0, ...)`.

### 2.4 Хранилище

```
<data>/FreeShape/parts_library/
  user/                          # пользовательская библиотека (writable)
    catalog.json
    fasteners/iso4762/part.json, preview.png, geo.brep, source.step
    my-bracket/part.json, geo.brep
  cache/thumbs/<sha1>.png
  cache/variants/<sha1>.brep
  settings.json                  # favorites, recent, включение библиотек

<project>/freeshape_parts/        # проектная библиотека, едет с .fshape/.fasm
<install>/freeshape/library/      # встроенная, read-only (как plugin_examples/)
```

**Скоупы по приоритету:** project → user → bundled.

**Индекс:** `catalog.json` — лёгкий список `{path, uid, name, category, tags, mtime}`; загружается один раз, тяжёлые `part.json`/BREP — по требованию. Атомарные записи по образцу `Document.save` (tmp + fsync + os.replace).

**Дедуп:** контент-адресация BREP по sha1 (`<sha1>.brep`), как в `K.saved_import_key()`/`AssemblyDoc.add_step_blob()`/`K.step_cache_key()`. Переиспользовать `K._STEP_CACHE`/`load_step_disk_cache`.

**Interop:** import — `K.import_step_with_colors` + `K.pack_import`; export — `K.export_step_named`/`export_stl`/`export_brep`. Опционально `.fpart` zip (`part.json + geo.brep + source.step + preview.png`) для обмена одной деталью, каноническая форма — распакованная папка (git-friendly).

### 2.5 Интеграция с FreeShape

**Новый пакет `freeshape/parts_library/`:**
```
__init__.py      # Library, PartEntry, search(), resolve(), insert_into_studio/assembly()
models.py        # PartEntry, Variant, ConnectorHint; валидация схемы
catalog.py       # scan/load/save, три скоупа, Hegel QFileSystemWatcher
providers.py     # StdPartsProvider, StudioConfigProvider (.fshape + config), StaticBrepProvider
resolve.py       # variant_key → shape, LRU-кэш, fallback на embedded BREP
thumbnails.py    # offscreen render → PNG (Qt-only)
indexing.py      # inverted index по name/tags/standard/dimensions; фасеты
insertion.py     # вставка в Studio/Assembly
plugin_api.py    # api.parts (опционально)
```
Пакет Qt-free кроме `thumbnails.py` и UI — тестируется headless.

**Plugin API:** `stdparts` уже ведёт себя как плагин (build(ctx)→shape); параметрические entry можно регистрировать через `Api.add_feature`/`plugins._register_feature_type`, получая rebuild вместе с моделью, выражения `#wall * 2` и dialog schema free. Сохранённые копии (`plugins.saved_copies()`) гарантируют открытие без библиотеки. `api.on_ready` — предогрев индекса, `api.add_command("Browse spare parts…", run)`.

**Формат документа:** Studio — обычный feature dict (`import` type с `params.brep/meta/filename` или `plugin:library:<uid>`), без изменений `.fshape`. Assembly — новый kind `"lib"` в `AssemblyDoc.instances[].source`; расширить `_resolve()` (`assembly.py:454-471`), `_source_key()` (L673-678), `bom()` (L1628-1651), `to_json()` (embedded `_brep` уже покрывает). Миграция: legacy `{"kind":"std"}` остаётся working alias.

**Mate connectors:** храним selector hints, разрешаем в frame индекс через `mate_connectors.candidates()`, автоматически создаём connector при вставке — «бросил болт, заматрил головку» в один клик без changes в солвере.

**Единицы/имена:** каталог хранит мм, отображение через `units.length()`; имена инстансов через `Document.next_name()`, но `part_name` сохраняет «ISO 4762 M5 × 16» для BOM.

### 2.6 UI/UX

- **Browser panel** — dock рядом с `LeftPanel` (`ui/panels.py:752`): scope selector, search line (стиль `HomePage.search`), `QTreeWidget`/`QListView` + `QSortFilterProxyModel`, detail pane с 3D preview, variant controls по образцу `assembly_ui._std_box()`.
- **Drag-and-drop** — `QMimeData` с `application/x-freeshape-part`; в Studio — `CommandContext.add_shape`, в Assembly — `insert_lib(spec, qty)` по образцу `insert_std`. Отдельный mime type + mode flag, чтобы не конфликтовать с `viewport.drag_handler`.
- **Search/filter/favorites/recents** — substring как в `home.py:279` → inverted index при росте; фасеты category/standard/size/material/scope; star в `settings.json`; recents по образцу `mainwindow._recent`; property editor read-only + «Edit a copy» в User library.
- **Детали** — quantity spin box «× N», статус бар «Inserted 4 × ISO 4762 M5 × 16», сообщение «works offline», `QMessageBox` для `KernelError`, error badge на битых `part.json` вместо падения браузера.

### 2.7 Производительность, миграция, риски

- Индекс O(entries), не O(variants); variant geometry — lazy; виртуализованный список; QFileSystemWatcher или rescan по mtime.
- LRU geometry cache (256) по `(uid, revision, variant_key)`; disk cache variant BREP + thumbnails по sha1; fallback при отсутствии провайдера.
- Тяжёлые операции (STEP import, thumbnail) — в фон с hand-back через `QTimer.singleShot(0, ...)` (как предписывает `PLUGINS.md:139-140`).
- Риски и митигации: документы не ломаются при отсутствии библиотеки (embedded BREP), большие каталоги — lazy load + digest, UI не блокируется, параметрические варианты не дрейфуют (revision + тесты размеров), лицензия — только публичные стандарты, SKU — пользовательские, конфликты identity — приоритет скоупов + scope badge.

### 2.8 План внедрения

| Фаза | Содержание | Оценка |
|---|---|---|
| 0 | Схемы `part.json`/`catalog.json`, контракт `kind:"lib"`, тесты миграции | 2–3 дня |
| 1 | Core backend: models/catalog/providers/resolve, LRU + BREP/STEP cache | 5–7 дней |
| 2 | Insertion paths: Studio + Assembly, connector hints → mates | 4–5 дней |
| 3 | Browser UI + DnD (offscreen тесты) | 6–8 дней |
| 4 | Bundled catalog из `stdparts.FAMILIES`, tools-скрипт, 2–3 примера, docs/PARTS_LIBRARY.md | 3–4 дня |
| 5 | Polish: индекс/SQLite experiment, watcher, import/export wizard, 5k-entry performance test | 3–5 дней |

**Итого ≈23–32 dev-days**; MVP (фазы 1–3 с bundled parametric parts) ≈15–20 дней.

**Рекомендуемый первый шаг:** фаза 1 за внутренним флагом + сквозной тест: *browse ISO 4762 → M5×16 → вставить в сборку → сохранить → удалить папку библиотеки → открыть → деталь на месте через embedded BREP*. Этот тест фиксирует главную ценность и все архитектурные ограничения.

---

## 3. Рекомендации по MCP-серверу для Ollama

### 3.1 Актуальное состояние экосистемы (2026)

**Спецификация MCP:** текущая ревизия — **`2026-07-28`** ([Versioning](https://modelcontextprotocol.io/docs/2026-07-28/learn/versioning.md)), сменила `2025-11-25`/`2025-06-18`/`2025-03-26`/`2024-11-05`.

Ключевые изменения 2026-07-28 ([changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog.md)):
1. Убраны `initialize`/`notifications/initialized` и `Mcp-Session-Id`; discovery через `server/discover`, версия в `_meta`. Рассинхрон → `UnsupportedProtocolVersionError` (-32022).
2. Два стандартных транспорта: **stdio** и **Streamable HTTP**; старый HTTP+SSE объявлен Deprecated.
3. Server-initiated requests заменены на Multi Round-Trip Requests (MRTR) / `InputRequiredResult`.
4. Roots, Sampling и protocol Logging deprecated; `ping` удалён; логирование в stderr / OpenTelemetry.
5. Tasks вынесены в официальное extension (`io.modelcontextprotocol/tasks`) — важно для долгих CAD-операций (meshing/simulation).
6. `tools/list` требует детерминированного порядка и cache hints (`ttlMs`/`cacheScope`); JSON Schema 2020-12.

**Транспорты:** stdio — клиент спавнит сервер процессом, общий trust domain, логи только в stderr; Streamable HTTP — отдельный процесс/ASGI, обязателен `Origin` check, рекомендуется local bind + auth ([Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http.md), [Local Server Security](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/local-server-security.md)).

**Python SDK:** официальный Tier 1, **Python 3.11+** ([SDKs](https://modelcontextprotocol.io/docs/2026-07-28/sdk.md)). `pip install "mcp[cli]"` даёт 2.x, говорящий на `2026-07-28` и одновременно обслуживающий legacy-клиентов 2025-эры ([What's new in v2](https://py.sdk.modelcontextprotocol.io/whats-new/)). **Важное переименование:** `FastMCP` → `MCPServer` (`from mcp.server import MCPServer`), декораторы прежние (`@mcp.tool()` и т.д.), импорт `fastmcp` убран. Синхронные `def`-tools в v2 выполняются в worker-потоке, `async def` — в event loop; ошибки через `ToolError`/`MCPError`.

**Ollama:** нативная поддержка **tool calling** на `/api/chat` ([docs](https://docs.ollama.com/capabilities/tool-calling)) — массив `tools`, `message.tool_calls`, multi-turn/parallel/streaming; Python SDK генерирует схему из типизированной функции + docstring. Но **у Ollama нет нативного MCP-клиента** — feature request [issue #7865](https://github.com/ollama/ollama/issues/7865) открыт с ноября 2024. Сторонние мосты (`ollmcp`, `ollama-mcp-bridge`, Open WebUI) делают цикл list→call→loop сами.

**Ключевое различие:**

| | Архитектура A: MCP-сервер оборачивает Ollama | Архитектура B: MCP-сервер открывает FreeShape |
|---|---|---|
| Направление | tools `ollama_chat`, `list_models` | tools CAD-операций FreeShape |
| Ценность | Любой MCP-клиент управляет локальной моделью | Любая модель (в t.ch. Ollama через мост) делает реальную CAD-работу |
| Соответствие FreeShape | Низкое | **Высокое** — есть стабильный api.py/плагины/документы |

**Рекомендация:** сначала **Архитектура B** (уникальная ценность), фаза 3 — добавить in-app **Ollama MCP-клиент/мост** (`mcp.Client` + `ollama.chat(tools=...)`), чтобы GUI предлагал «локального ИИ-ассистента», вызывающего те же tools. Легкий Architecture-A набор (`ollama_list_models`, `ollama_chat`) — вторично и строго local-only.

```
[Ollama model] --tools loop--> [in-app bridge: mcp.Client] --MCP--> [FreeShape MCP server] --api.host--> [open docs]
[Claude / IDE / agent] --------------------- MCP (stdio или HTTP) ------------------------------------^
```

### 3.2 Точки интеграции с кодом FreeShape

- **Plugin host API** — идеальный шов: `Api.on_ready`/`on_shutdown` (`plugins.py:205-215`), `Api.host` (`Host.documents()`, `active_document()`, `new_document()`, `context()`, `open(path, allow=...)` — `plugins.py:605-698`). Жизненный цикл уже привязан к main window: `attach_host`/`load_all` в конструкторе, `QTimer.singleShot(0, self._plugins_ready)` → `host_ready()` (`mainwindow.py:165-194`), `host_shutdown()` при закрытии (L4969-4971), kill-switch `FREESHAPE_NO_PLUGINS` (L167).
- **Геометрия** — `api.py`: `plane`, `box`, `cylinder`, `extrude`, `union`, `fillet`, `volume`, `save_step` и др.; единицы mm/degrees; `KernelError` для плохого ввода.
- **Документы/features** — `document.Document` (`features`, `make_feature`, `add_feature`, `rebuild`, `to_json`, `export`, undo/redo), типы feature в `features.py:25-34`, `CommandContext.add_feature/add_shape` (`plugins.py:514-584`).
- **Headless scripting** — `script.Workspace`/`PartStudio.feature`/`Sketch` (`script.py:35-69, 95-120, 196-324`) + `workspace.save(folder)` → `.fshape/.fasm/.fdwg`. Лучший backend для stateless tools (создать модель во temp, экспортировать STEP, вернуть resource URI) **без Qt-thread** — ключ для безопасной фазы 1.
- **Симуляции** — `simulation.Setup`/`run`/`run_heat` + `Result` (`max_von_mises`, `max_displacement`, `safety_factor`, `summary()`), материалы (`simulation.py:25-105, 346-550`).
- **Kernel/экспорт** — `export_step`, `export_brep`, `shape_to_brep`/`shape_from_brep` (base64), `volume`, `bbox`, `faces`, `edges`.

**Рекомендация по структуре:** MCP-сервер как first-class плагин (`freeshape/mcp_server.py`, `freeshape/mcp_bridge.py`, `freeshape/plugin_examples/mcp_server_plugin.py`), старт в `on_ready`, останов в `on_shutdown`, весь доступ к документам через `api.host`. Console script `freeshape-mcp = "freeshape.mcp_server:main"`.

### 3.3 Конкретные tools / resources / prompts

**Read-only discovery:**

| Имя | Вход | Выход | Backend |
|---|---|---|---|
| `freeshape_ping` | — | `{status, version, protocol, docs}` | plugin host |
| `list_documents` | `kind?` | `[{uid,name,kind,feature_count,dirty,units}]` | `Host.documents()` |
| `get_document_info` | `doc_uid` | `{name, kind, units, features, parts, errors, configs, schema_version}` | `Document.to_json()` |
| `list_feature_types` | — | `[{type,label,description,param_schema?}]` | `FEATURE_LABELS` |
| `list_materials` | — | `[{name,E,nu,density,...}]` | `simulation.MATERIALS` |

**Мутирующие (с подтверждением пользователя):**

| Имя | Вход | Выход |
|---|---|---|
| `create_part` | `name, kind?` | `{doc_uid,name}` |
| `add_sketch` | `doc_uid, plane?, entities[], constraints?` | `{feature_id, entity_count}` |
| `add_feature` | `doc_uid, ftype, params, name?` | `{feature_id, rebuilt, errors?}` |
| `extrude` | `doc_uid, sketch_feature_id, depth_mm, direction?, symmetric?, op?` | `{feature_id, volume_mm3, bbox}` |
| `boolean_op` | `doc_uid, op, tool_part_ids[]` | `{feature_id,...}` |
| `fillet_chamfer` | `doc_uid, feature_id, kind, edge_refs[], size_mm` | `{feature_id,...}` |
| `set_variable` / `set_config` | `doc_uid, name, expression, value` | `{updated:true}` |
| `undo` / `redo` | `doc_uid` | `{ok}` |

**Экспорт/анализ:**

| Имя | Вход | Выход |
|---|---|---|
| `export_step` | `doc_uid, path?, part_ids?, format?` | `{uri:"freeshape://export/<id>.step", mime_type, sha256}` (resource_link) |
| `query_geometry` | `doc_uid, part_id, op` | структурированный JSON |
| `run_simulation` | `doc_uid, part_id, material, supports[], loads[], mesh_size_mm?, kind?` | `{task_id}` или результат |
| `get_simulation_result` | `task_id` | результат + PNG plot resource |
| `ollama_list_models` / `ollama_chat` (фаза 3) | — / `model,prompt,system?,tools?` | список / текст+tool_calls |

**Resources:** `freeshape://documents`, `freeshape://document/{uid}`, `/features`, `/parts`, `freeshape://export/{id}.step` (model/step), `.stl` (model/stl), `.brep`, `freeshape://simulation/{task_id}/result`. Крупные бинарники — **resource_link**, не inline в tool output (иначе context window лопнет).

**Prompts:** `design_bracket(length_mm, width_mm, hole_dia_mm, material)`, `review_model`, `explain_feature`, `simulate_and_report`.

### 3.4 Транспорт, потоки, безопасность

- **По умолчанию stdio** (`python -m freeshape.mcp serve --transport stdio` или console script). Два подрежима: embedded в GUI (живые документы, только доверенный клиент) и standalone/headless (работает с файлами через `script.Workspace`, не трогает Qt).
- **Опционально Streamable HTTP** — только `127.0.0.1`, обязателен `Origin` check, random bearer token в конфиге 0600, никогда `0.0.0.0`. Старый HTTP+SSE не реализовывать.
- **Зависимость:** `mcp>=2,<3` (Python 3.11+). FreeShape declares `>=3.10` (`pyproject.toml:12`) — либо optional extra `freeshape[mcp]`, либо поднять пол до 3.11. `mcp[cli]` — только dev extra.
- **Qt threading — главный риск:** синхронные tools v2 идут в worker-потоке, Qt-объекты thread-affine. Никогда не трогать `Document`/`Host` из MCP-потока; использовать `async def` tools + `QMetaObject.invokeMethod(main, slot, Qt.BlockingQueuedConnection)` или `QTimer.singleShot(0, ...)` + `asyncio.Event`. Event loop stdio — отдельный daemon thread, не внутри Qt loop. Проще и безопаснее для фазы 1 — headless server без Qt.
- **Ошибки:** `ToolError` для CAD-ошибок (модель прочитает и повторит), `MCPError` для протокольных; явный маппинг `KernelError`/`SimulationError`/`ValueError`; повторная валидация входов (сервер обязан). Прогресс/отмена через `ctx.report_progress`/`check_cancellation`; для долгих задач — Tasks extension; таймаут ~120 с.
- **Безопасность:** human-in-the-loop подтверждение для всех мутирующих tools и диалог с аргументами; **не exposing `run_python_script`/`eval`** (`script.py:334-339` прямо предупреждает; `plugins.py:591-598` — arbitrary exec); ограничить пути workspace/temp (использовать `Host.open(allow=...)`, `plugins.py:650-675`); никаких ключей в аргументах tools; pin `mcp==2.x.y` + SBOM. Логи в stderr, ни одного `print()` в stdout при stdio.

### 3.5 План внедрения

| Фаза | Содержание | Оценка |
|---|---|---|
| 0 | Spike: `MCPServer` с 3 tools, `mcp dev` Inspector, проверка Python 3.11+ в `.venv` | 1–2 дня |
| 1 | Headless core server: ping, list/get_document_info, query_geometry, export_step, list_materials; resources; тесты `Client(mcp)` | 8–12 дней |
| 2 | Live GUI plugin: `on_ready`/`on_shutdown`, Qt-thread bridge, мутирующие tools, диалоги подтверждения | 10–15 дней |
| 3 | Simulation + progress/cancel/Tasks, result resources, PNG | 3–5 дней |
| 4 | Ollama bridge: `mcp.Client` + `ollama.chat(tools=...)` конвертация схем, model picker | 5–7 дней |
| 5 | HTTP transport + hardening (token, Origin, allowlist, SBOM, docs) | 3–5 дней |

**Тестирование:** unit-тесты tool-функций (по образцу `tests/test_*.py`), SDK v2 in-memory `Client(mcp)` в modern и legacy режимах, MCP Inspector (`--protocol-era modern/legacy`), GUI-тесты offscreen на отсутствие cross-thread Qt access, security-тесты (path traversal в URI, oversized exports, невалидные параметры, отмена симуляции).

**Риски:** Python 3.11+ vs >=3.10; Qt threading; частая смена протокола (pin `mcp==2.x`, прогон Inspector в двух эрах); у Ollama нет MCP-клиента (нужен свой мост); маленькие локальные модели выдают кривые аргументы — строгая валидация и крупные tools; безопасность (stdio = полное доверие); большая геометрия — только resources.

**Источники:** [MCP Versioning](https://modelcontextprotocol.io/docs/2026-07-28/learn/versioning.md), [Key Changes](https://modelcontextprotocol.io/specification/2026-07-28/changelog.md), [Transports](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports), [Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http.md), [Tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools), [Local Server Security](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/local-server-security.md), [SDKs](https://modelcontextprotocol.io/docs/2026-07-28/sdk.md), [Python SDK](https://github.com/modelcontextprotocol/python-sdk), [What's new in v2](https://py.sdk.modelcontextprotocol.io/whats-new/), [Ollama Tool calling](https://docs.ollama.com/capabilities/tool-calling), [ollama-python](https://github.com/ollama/ollama-python), [issue #7865](https://github.com/ollama/ollama/issues/7865).

---

## 4. Итоговый приоритетный план

| Приоритет | Действие | Источник |
|---|---|---|
| **P0** | CI workflow тестов на PR; pin зависимостей; единый источник версии; документация доверия плагинов | Раздел 1.6 |
| **P0** | Spike MCP SDK 2.x + сквозной тест библиотеки «вставил → удалил библиотеку → файл открылся» | Разделы 2.8, 3.5 |
| **P1** | Разбить `kernel.py` на пакет; выделить controller из mainwindow; типизировать API; AppContext; покрытие bootstrap/workers | Раздел 1.6 |
| **P1** | Core библиотеки запчастей + insertion paths + browser UI (MVP ~15–20 дней) | Раздел 2.8 |
| **P1** | Headless MCP server + live GUI plugin с подтверждениями | Раздел 3.5 |
| **P2** | Иерархия исключений, DocumentBase, ARCHITECTURE.md, ruff/black, лимиты блобов | Раздел 1.6 |
| **P2** | Simulation tools/Tasks, Ollama bridge, HTTP hardening, bundled catalog + tools | Разделы 2.8, 3.5 |

**Общий вывод:** у проекта здоровая основа и несколько образцовых решений (безопасный `expr.py`, инкрементальный rebuild, атомарные сохранения, process isolation OCP, отличная упаковка). Три предлагаемых направления взаимно усиливаються: библиотека запчастей использует уже существующий `stdparts`+assembly source механизм, MCP-сервер — стабильный `api.py`+plugin host, а P0-фиксы (тесты в CI, pinning) создают надёжную базу для обоих новых feature.
