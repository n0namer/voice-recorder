# Stargrad Voice — branch consolidation receipt

Дата: 2026-12-01

## Целевая ветка и ancestry

Каноническая рабочая ветка для этой интеграции: `fix/upload-active-segment-guard`.

| Ветка / источник | SHA на момент сверки | Отношение к целевой ветке | Решение |
|---|---|---|---|
| `fix/upload-active-segment-guard` | `802645e60b83b205a54acbef51a7130ce5ea7553` | целевой remote HEAD | база интеграции |
| `feature/drive-sync-hardening` | `350cd017be259528e8ab9ba41f5258c84e72adc4` | на 23 коммита позади; уникальных коммитов нет | не merge-ить повторно |
| `main` | `e7b87c020017fed2d24e9c9af782b301a1fa46c2` | на 27 коммитов позади; уникальных коммитов относительно target нет | не менять до принятия интеграции |
| WDA local checkout | `b851ac76dcab00d7507daddb424c099d9c6933ff` | на 2 коммита позади target | изменения документов сохранены; checkout не перезаписывался |
| VP49 local checkout | `802645e60b83b205a54acbef51a7130ce5ea7553` | совпадал с target; имел незакоммиченные Drive changes | изменения перенесены в отдельный integration worktree |

## Что интегрировано

- VP49 Drive upload integrity: потоковый MD5, сравнение размера и MD5 из Google Drive readback для create и update/retry; при отсутствии или несовпадении checksum загрузка завершается ошибкой, локальный статус не должен стать uploaded.
- Kotlin tests: точное совпадение, несовпадение размера, отсутствующий/несовпадающий MD5.
- Python source regression tests для create/update paths.
- WDA business context: подтверждённые сведения о friendly service, трёх уровнях обратной связи, QR-обучении и двухнедельных аттестациях; документ явно отмечает, что первичный waiter SOP и формальная шкала оценки пока не получены.
- `BUSINESS_REQUIREMENTS.md` и `PROJECT_PLAN.md` обновлены; нумерация секций согласована.

Не включались аудиофайлы, локальные ASR-экспорты, секреты, настройки машин и SQL DDL. Базовое Speech Evidence остаётся независимым от iiko/POS.

## Интеграционный результат

- Branch: `integration/stargrad-voice-20261201`
- Commit: `054ef6b7e0a485e758a6c75a0dee42a249df9129`
- PR: https://github.com/n0namer/voice-recorder/pull/2
- PR открыт как Draft против `fix/upload-active-segment-guard`; target branch не передвигалась.
- Этот же SHA присутствует в отдельном QA worktree на WDA. Исходные грязные checkout на VP49 и WDA сохранены без reset/clean/stash.

## Проверки

| Проверка | Результат |
|---|---|
| Speech Evidence tests на VP49 | 18/18 PASS |
| Android/setup source tests на VP49 | 22/22 PASS |
| Независимый WDA прогон того же commit: Speech Evidence | 18/18 PASS |
| Независимый WDA прогон того же commit: Android/setup source tests | 22/22 PASS |
| Python compileall и git diff --check на обеих машинах | PASS |
| Kotlin main + unit-test compilation на VP49 | PASS |
| Android debug APK assemble на VP49 | PASS; SHA-256 `27DB4828285C6F822E01F824C500A8917FED5685D6223593BAC87300AB3309AC` |
| Direct Kotlin JUnitCore | локальный VP49 receipt фиксирует 33/33 PASS, включая 3 новых integrity tests |
| Standard Gradle testDebugUnitTest в этой проверке | BLOCKED: Gradle Test Executor не запускает worker (`worker.org.gradle.process.internal.worker.GradleWorkerMain` not found); assertions через Gradle runner не выполнены |
| GitHub Actions | workflow runs отсутствуют; commit statuses не настроены |

Локальный receipt `reports/device-setup/20261201-drive-upload-integrity.md` намеренно не коммитится: он содержит device/session state.

## Не принято / остаётся открытым

1. PR #2 остаётся Draft до устранения Gradle worker startup failure либо успешного независимого Kotlin JUnit run.
2. Устройство не обновлялось: на последней проверке S55 был активный MIC client и текущий `.part` сегмент. Установка отложена, чтобы не оборвать запись.
3. Не подтверждён реальный Drive create/update checksum readback на новом сегменте.
4. Не выполнены акустический RMS/signal test и process-death/reboot recovery E2E.
5. Четыре старых `.part` файла не трогались; нужна проверка штатным recovery path.
6. Speech event classifier, diarization, speaker identity, evidence-review UI, KPI и POS correlation не заявляются реализованными.
7. SQL DDL не применялся к базе.

## Следующий безопасный шаг

Устранить локальную причину Gradle worker startup, получить независимый Kotlin test result, затем провести контролируемую установку только после безопасного завершения активной записи и проверить Drive checksum readback на новом тестовом сегменте. До этого PR не переводить в ready/merge.
