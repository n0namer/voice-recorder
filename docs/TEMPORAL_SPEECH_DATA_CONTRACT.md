# Stargrad Voice — контракт временных данных речи

Дата: 2026-12-01
Статус: принято для Speech Evidence MVP
Область: аудио, время захвата, версии ASR, фразы и слова. Интеграции с POS/iiko не входят в этот контракт.

## 1. Архитектурное решение

Хранилище речи — самостоятельный источник временных свидетельств. Оно не зависит от iiko, Aika Loader, заказов, столов, скидок или промоакций. Никакая внешняя бизнес-система не является обязательной для приёма аудио или сохранения результата ASR.

В будущем отдельный адаптер/аналитический слой сможет сопоставлять речевые интервалы с любыми внешними событиями по времени и другим доступным признакам. Тип внешней системы, формат событий и способ сопоставления пока не фиксируются. Это не требует изменения или перезаписи исходных речевых данных.

## 2. Время начала записи

Android создаёт имя сегмента в RecordingStore.newSegmentFile() непосредственно при создании нового сегмента, до запуска MediaRecorder. Поля dt, tm, ms и utc относятся к началу сегмента, а не к моменту остановки, финализации, выгрузки или загрузки файла.

Канонический формат имени:

    rec_mid{device}_dt{yyyyMMdd}_tm{HHmmss}{+/-HHmm}_ms{SSS}_utc{epochSeconds}_seq{sequence}.m4a

Android также записывает те же сведения в Google Drive appProperties (включая tm, utc, start_epoch_seconds, segment_tm, segment_utc, seq, mid, recording_id). Это метаданные времени старта записи; Drive upload time хранится отдельно и не заменяет время захвата.

Правила чтения:
- tm + ms + timezone offset — точное локальное время старта с явным смещением; из него строится UTC instant.
- utc — независимая проверка epoch seconds с точностью до секунды. Расхождение с tm/ms на секунду и более — ошибка контракта, а не повод молча выбрать одно значение.
- upload_received_at_utc — отдельное время получения сервером/ingestion.
- Если имя файла не содержит timezone/UTC, проверять встроенный MP4 format.tags.creation_time. На проверенных Android M4A это время завершения контейнера; recording_started_at_utc = creation_time - source_duration_ms. Помечать capture_time_quality=DERIVED_FROM_CONTAINER_END_TIME и capture_time_uncertainty_ms=1000.
- При явном filename UTC он остаётся каноническим; creation_time - duration используется только как cross-check. Расхождение более 1500 ms помечается capture_time_conflict и требует review; явный timestamp не перезаписывается.
- Если нет ни timezone/UTC в имени, ни MP4 creation_time, исходное локальное значение сохраняется, а UTC остаётся NULL/UNKNOWN. Не применять timezone компьютера обработки задним числом.
- Приоритет — явные Android capture fields. Файловые timestamps ОС и время Drive не являются временем начала записи.

## 3. Ось времени

Единица хранения — целые миллисекунды относительно начала оригинального M4A:
- source_start_ms — начало интервала;
- source_end_ms — конец интервала;
- начало включительно, конец исключительно;
- 0 <= start < end <= source_duration_ms.

Абсолютное время:

    event_start_utc = recording_started_at_utc + source_start_ms milliseconds
    event_end_utc = recording_started_at_utc + source_end_ms milliseconds

UTC вычисляется только при известном и проверенном capture instant. Если UTC неизвестен, относительные offsets остаются полностью пригодными, а абсолютное время не подделывается.

Все смещения относятся к исходному M4A. Если ASR работает с обрезанным или нормализованным производным WAV, offset crop должен быть прибавлен обратно до записи в canonical evidence. Нормализация громкости не меняет временную ось.

Для каждого VAD interval (`SPEECH`, `UNCERTAIN`, `NOISE`, `DIGITAL_SILENCE`) JSON также хранит `start_time_utc` и `end_time_utc`, вычисленные из capture start + `start_ms`/`end_ms`. `start_local` и `end_local` содержат ISO-8601 с явным смещением из Android filename. Если UTC start или явное timezone offset отсутствуют, соответствующие абсолютные поля остаются NULL. Относительные миллисекунды всегда сохраняются. Поля VAD добавлены аддитивно; JSON `schema_version` повышен до 1.3, имя контракта `stargrad-speech-time-v1` сохранено.

## 4. Слои и сущности Speech MVP

1. Recording — один оригинальный M4A, SHA-256, имя, длительность, технические свойства, Android capture fields, отдельное время ingestion.
2. Recording time assertion — неизменяемые утверждения о времени старта, если позднее потребуется уточнение; исходное значение не переписывается.
3. ASR run — одна попытка распознавания с моделью, runtime, конфигурацией, режимом VAD, вариантом аудио и hash результата.
4. Transcript segment — фраза/сегмент, выданный конкретной попыткой ASR, source offsets, исходный текст и confidence.
5. Transcript word — отдельное вхождение слова, исходный токен, source offsets, probability и способ выравнивания.
6. Word annotation — исправление/нормализованное отображение отдельной записи; не заменяет исходный токен.
7. Derived phrase/view — группировка слов для интерфейса и аналитики; пересобирается и версионируется отдельно.

Одна запись может иметь несколько ASR runs. Повторный запуск получает новый asr_run_id и номер версии; перед заменой совместимого latest JSON/TXT предыдущие файлы копируются в C:\\StargradVoiceData\\transcripts\\versions/<recording>/. Старые гипотезы не теряются. TRANSCRIBED_REVIEW — гипотеза, не подтверждённая человеком фраза.

## 5. Raw token и отображение

token_raw хранит токен так, как его вернул ASR, включая регистр и пунктуацию, если они присутствуют в ответе модели. Не выполнять stemming, lowercasing, исправление орфографии или нормализацию в raw поле.

Отображаемый текст строится отдельным слоем:
- raw token/phrase;
- при наличии — принятая человеком annotation;
- правила пунктуации/капитализации/нормализации с явной версией.

Это позволяет менять UI, поисковую нормализацию и бизнес-правила без потери первичного результата модели.

## 6. Минимальная схема PostgreSQL

SQL DDL находится в processing/sql/001_speech_evidence.sql. Она создаёт только сущности речи и времени. В ней намеренно нет таблиц, колонок и внешних ключей для iiko, Aika Loader, orders, tables, employees, promotions или discounts.

Схема использует UUID, timestamptz для абсолютных instants, целочисленные миллисекунды для source offsets и JSONB для исходного capture manifest/config. Уникальность исходника задаётся SHA-256. Внешние корреляции при необходимости добавляются отдельным адаптером/схемой после отдельного решения.

## 7. Проверки и ограничения

- SHA-256 оригинала проверяется до ASR; оригинал никогда не модифицируется.
- Android filename fields tm/ms/offset сверяются с utc epoch seconds; Drive appProperties дублируют capture fields и могут быть сверены при ingestion; upload time хранится отдельно.
- Canonical filename: timezone-aware UTC conversion и cross-check epoch seconds.
- Filename без timezone: UTC выводится из M4A creation_time минус source_duration_ms, если metadata доступна; иначе UTC остаётся UNKNOWN.
- Segment/word offsets валидируются относительно длительности исходника.
- Повторный ASR не перезаписывает предыдущую попытку.
- Неоднозначные или низкокачественные гипотезы не становятся принятыми только из-за наличия текста.
- Связь с внешним событием по времени в будущем будет кандидатом, а не подтверждённым фактом.

## 8. Текущие границы

В Android-коде capture timestamp формируется в момент создания сегмента и записывается в имя и Drive appProperties. Новый ASR JSON schema 1.3 добавляет распознанные Android capture fields, asr_run_id/номер запуска, millisecond offsets для слов/фраз и абсолютные UTC/local границы каждого VAD-интервала. При повторном запуске прежний latest JSON/TXT архивируется в transcripts/versions до замены. Ранее созданные JSON не переписываются автоматически. Для новых ASR runs UTC берётся из явных Android capture fields либо, при их отсутствии, выводится из проверенного M4A creation_time минус длительность; качество и неопределённость сохраняются в JSON.


### Проверка M4A time anchor (2026-12-02)

На пяти реальных WDA M4A сравнили явное имя/UTC начала с MP4 creation_time минус длительность. Расхождение составило от -350 до +520 ms; creation_time имеет секундную точность. Поэтому он используется как fallback с uncertainty=1000 ms, а явный filename UTC остаётся приоритетным.
