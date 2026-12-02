# Архитектурное решение: временная лента речи Stargrad Voice

## Цель
Хранить каждое произнесённое слово как неизменяемое свидетельство с происхождением, временем внутри исходной записи и абсолютным UTC (только когда Start UTC подтверждён). Любое отображение, группировка в фразы, поиск промокодов и аналитика должны быть перестраиваемыми поверх raw evidence.

## Время
Для каждого слова:
- source_start_ms / source_end_ms — смещение от начала ОРИГИНАЛЬНОГО M4A;
- word_start_utc = recording_started_at_utc + source_start_ms * 1 ms;
- word_end_utc = recording_started_at_utc + source_end_ms * 1 ms.

Пример: Start UTC 15:35:00Z + 236000 ms = 15:38:56Z.
Нельзя считать время из имени файла UTC без подтверждения. Имя rec_YYYYMMDD_HHMMSS может быть локальным wall-clock. В текущем run_asr.py JSON содержит source-relative word timestamps и SHA-256, но не содержит проверенного recording_started_at_utc. Поэтому абсолютное UTC для текущей партии пока не подтверждено. Upload timestamp — отдельное поле, не заменяет recording start.

Решение для Android: в момент начала каждого файла записывать epoch milliseconds (UTC instant), elapsedRealtimeNanos, IANA timezone ID, UTC offset и исходную строку имени; сохранить sidecar manifest. Сравнение wall clock с monotonic clock обнаруживает скачки системного времени.

## Хранение PostgreSQL
Нормализованные сущности:
1. recording — оригинальный файл, SHA-256, device/employee assignment, duration, codec, raw filename, local Start, timezone, UTC offset, verified recording_started_at_utc, time_basis/time_quality, capture clocks, upload_received_at_utc, manifest JSONB.
2. asr_run — каждая попытка распознавания, model/revision/config, VAD, audio variant/gain, input SHA, timestamps.
3. transcript_segment — исходный текст сегмента, relative start/end ms, language, logprob/no_speech/compression, review state.
4. transcript_word — отдельное вхождение слова, token_raw, word_index, relative start/end ms, probability, alignment method/confidence. Unique(segment_id, word_index).
5. transcript_word_annotation — исправления человека отдельными append-only записями (corrected_text, reviewer, reason, created_at, supersedes_id); raw token не перезаписывать.
6. phrase/conversation_episode — вычисляемые группировки, версионируемые и перестраиваемые; ссылаются на исходные word IDs.
7. campaign_version — акция/промо, внешний ID, условия, promo code, valid_from/valid_to как tstzrange, бизнес timezone, source payload/version.
8. speech_promotion_mention — найденное упоминание с word range, timestamp, candidate campaign, type, confidence, extraction version, review state.

PostgreSQL timestamptz хранит абсолютный момент времени; IANA timezone нужно хранить отдельно для бизнес-календаря и отображения. Для времени неизвестного качества показывать только relative offset, не придумывать UTC.

## Акции и продажи
Не приравнивать 100 продаж к 100 произнесённым упоминаниям. Разделять три факта:
- iiko: скидка/акция реально применена к заказу;
- audio: слово/фраза реально прозвучала;
- matching: гипотеза, что упоминание относится к конкретной акции/заказу.

Проверка действия акции: valid_during @> utterance_utc. Сохранять историю версий акции. Связь речи с заказом по одному совпадению времени не подтверждать; у официанта одновременно несколько столов/заказов. Хранить candidate/ambiguous/confirmed, confidence и основание. POS события хранить с event_time и received_at раздельно.

## ASR
Текущий faster-whisper уже выдаёт start/end каждого слова в относительной шкале исходного файла. Forced alignment (например WhisperX) — отдельная последующая версия таймингов, которую нужно сравнить на размеченных русских шумных клипах; не перезаписывать исходные timestamps.

## Критерии
- оригинальный M4A и SHA неизменяемы;
- каждое слово ссылается на recording + ASR run + segment;
- raw hypothesis никогда не затирается исправлениями;
- UTC nullable и имеет явный quality/basis;
- фразы, speaker labels, акции и аналитические связи rebuildable;
- все корреляции между речью и POS имеют evidence и статус уверенности.

Подробный источник-ориентированный research pack добавлен как NOTEBOOKLM_TEMPORAL_SPEECH_RESEARCH.md и исходники проекта/транскрипт загружены в этот NotebookLM.
