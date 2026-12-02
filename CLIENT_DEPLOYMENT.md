# VOS: модель продукта и клиентские развёртывания

## Принцип

VOS — общий продукт, а не приложение, зашитое под одного заказчика. Код записи, локального хранения, очереди, повторных загрузок и интерфейс составляют общий продуктовый слой. Название клиента, Android applicationId, OAuth/Google Cloud project, Drive destination и политика хранения — параметры конкретного развёртывания.

## Правило: один клиент — один проект

Для каждого клиента создаётся отдельный deployment и отдельный Google Cloud project:

- отдельный Google Cloud project с включённым Drive API;
- отдельный Android OAuth client для package ID и SHA-1 именно этой сборки;
- собственные пользователи/test users и consent configuration;
- отдельный Drive destination и папка клиента;
- отдельные app signing/release credentials и выпуск APK/AAB;
- отдельный набор конфигурации и эксплуатационных данных.

Не переиспользовать OAuth credentials, Drive folders, сервисные аккаунты или пользовательские данные между клиентами. Не помещать секреты и client-specific IDs в общий исходный код.

## Текущий deployment

- Product/display name: `Stargrad Voice`
- Android applicationId: `com.stargrad.voice`
- Kotlin namespace: `com.stargrad.voice`
- Google Cloud project: проект Stargrad (ID/название задаётся в Console, не хранится в приложении)
- Android OAuth registration: `com.stargrad.voice` + SHA-1 установленного сертификата
- Drive destination: My Drive / `Stargrad Voice`

## Новый клиент

1. Создать отдельную клиентскую конфигурацию/deployment из общего исходного кода.
2. Задать display name, Android applicationId (уникальный для отдельной установки), имя Drive-папки и допустимые политики.
3. Создать отдельный Google Cloud project клиента, включить Drive API, настроить consent screen и test users.
4. Зарегистрировать Android OAuth client с package ID из этой сборки и SHA-1 её сертификата.
5. Собрать и проверить APK/AAB на тестовом устройстве: авторизация, запись, upload, retry без дублей и readback файла в клиентском Drive.
6. Хранить конфигурацию и release credentials отдельно от общего кода; передавать клиенту только его сборку и инструкции.

## Важное различие

Один общий кодовый продукт не означает одну общую клиентскую среду. Для изоляции «один клиент — один проект» клиентские значения задаются конфигурацией сборки/развёртывания. Общий код не должен содержать проверок вида `if (client == Stargrad)` в логике записи или загрузки.
