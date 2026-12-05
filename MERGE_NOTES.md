# Объединение веток (ветка `merged-final`)

Все фичи из всех веток собраны в одну ветку `merged-final`. Старые ветки не изменялись.

## Откуда какая фича

| Фича | Автор | Ветка-источник | Где в коде |
|---|---|---|---|
| Основа платформы: каталог проектов, заявки, профили, email-верификация, сброс пароля, компании с несколькими организаторами (invite code, super organizer), темы, EN/RU/KZ | Aibyn | `sub2` | весь `volunteer_backend/main.py`, `volunteer_frontend/src/*` |
| Сертификаты волонтёров: выдача, PDF, уровни, прогресс, рекомендательное письмо | elizat-nurdymbek | `volunteer-certificates` | `main.py` (блок certificates), `fonts/`, `Dashboard.jsx`, `MyApplications.jsx` |
| Idea Board + роль Initiator: идеи, голосование, «adopt» идеи в проект | Yenleak | `idea-board`, `idea-board-v2` | `main.py` (`/api/ideas*`), `migrations/004_project_ideas.sql`, `pages/Ideas.jsx`, `Header.jsx`, `Auth.jsx` |
| Проверка роли при входе + страница Access denied | Anzaraa | `auth-security` / `new-main-front-back` | `ensure_login_role` в `main.py`, `components/AccessDenied.jsx`, `App.jsx` |
| Авто-выход через 15 минут бездействия | Anzaraa | `auth-security` | `src/useIdleLogout.js`, `AppProvider.jsx` |
| Ограничение неверных попыток входа, блокировка деактивированных аккаунтов | Anzaraa | `auth-security` | `volunteer_backend/login_guard.py`, `login_user` в `main.py` |
| Скрытие внутренних ошибок БД, ограничение CORS, `.env.example` для бэкенда | Anzaraa | `auth-security` | `safe_error_detail`, `ALLOWED_ORIGINS` в `main.py`, `volunteer_backend/.env.example` |
| Блок «How it works» (3 шага) на главной | kunesbaykazyna | `new-design` / `main` | `pages/Home.jsx`, `index.css` |
| Архитектурная и use-case диаграммы | kunesbaykazyna | `main` | `docs/*.png` |
| Тестовая SQL-схема и таблица | Yenleak | `idea-board-v2` | `docs/testing/` |

## Как объединяли

* В репозитории было **три несвязанные истории**: `main`/`new-design` (первый MVP, 9–16 ноября), `sub2` → `volunteer-certificates` и ветки, загруженные через «Upload files» в папку `Downloads/VolunteerPlatform-with-frontend/VolunteerPlatform-sub2/` (`idea-board`, `idea-board-v2`, `auth-security`, `new-main-front-back`).
* За основу взята `volunteer-certificates` (это `sub2` + сертификаты, самая полная версия).
* Коммиты Idea Board и auth-security перенесены поверх неё с исправлением путей (без лишней папки `Downloads/...`). Авторство коммитов сохранено.
* Конфликты разрешались вручную: сохранялись **обе** стороны (например, при регистрации и выбор роли Initiator, и создание/вход в компанию по коду).
* Старая версия `main`/`new-design` уже полностью заменена кодом `sub2`. Из неё перенесено то, чего не хватало: блок «How it works» и диаграммы.
* `idea-board` и `idea-board-v2` содержат одну и ту же фичу (файлы идентичны), просто в первой ветке они загружены не в ту папку.

## Небольшие исправления во время объединения

* В `volunteer-certificates` в `ProjectApplicationsRequest` случайно попало поле `hours`. Из-за этого не работали кнопки открытия и закрытия приёма заявок (ошибка 422). Поле убрано.
* «Adopt» идеи теперь создаёт проект с привязкой к компании организатора (`organization_id`), как и обычное создание проекта.
* Таблицы Idea Board создаются автоматически при запуске бэкенда (миграция 004 идемпотентна), так что общая БД на Neon обновится сама.
* Убраны дублирующиеся ключи категорий в `i18n.js`, которые меняли подписи («Ecology» на «Environment»).
* Добавлена иконка `sparkles` для карточки Initiator (без неё иконка не отображалась).
* `safe_error_detail` применён и к новым эндпоинтам из `sub2` и сертификатов.
* В `requirements.txt` добавлен `python-dotenv`: ветка сертификатов использует `load_dotenv`, но саму библиотеку в зависимости не добавила.

## Проверено

* Все 31 автотест бэкенда проходят (`test_platform15.py`, `test_auth_helpers.py`, `test_security.py`).
* `init.sql` и миграции 001–004 применяются на чистом PostgreSQL. Схема, создаваемая при запуске, накатывается повторно без ошибок. Голосование и adopt идеи проверены SQL-запросами.
* Фронтенд собирается без ошибок. Во всех трёх языках есть все ключи переводов. Главная, вход и Idea Board открываются в браузере без JS-ошибок.
* PDF-сертификат генерируется.

## Что сделать команде после слияния

1. Перед запуском обязательно выполнить `npm install` (во фронтенде) и `pip install -r requirements.txt` (в бэкенде): в `requirements.txt` добавились `reportlab` и `python-dotenv`.
2. В `.env` бэкенда при желании задать `CORS_ORIGINS`. Без него разрешён адрес из `FRONTEND_URL`.
3. Пройтись руками по сценариям: регистрация каждой роли, идея → голос → adopt, выдача сертификата → PDF.

## Добавлено после слияния (к экзамену)

* **Admin Panel** (`pages/Admin.jsx`, `/api/admin/*` в `main.py`): статистика, CRUD пользователей, редактирование и удаление проектов и идей. Роль проверяется на сервере (`require_admin`). Первый админ создаётся из `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
* **Глобальный поиск** (`pages/Search.jsx`, `GET /api/search`): проекты, идеи и организации; строка поиска на главной.
* **Диаграммы:** `docs/er-diagram.png` (по реальной схеме БД) и новая `docs/use-case-diagram.png`.
* Проверено: 31 автотест; сценарные тесты админ-API и поиска на настоящей PostgreSQL (права доступа, CRUD, защита от SQL-инъекции); сборка фронтенда; все ключи переводов в EN/RU/KZ.
* **Проверка организаций** (пункт плана из отчёта, Kabdygali Aibyn): `organizations.verification_status` (pending / approved / rejected). Новые компании ждут одобрения админа и до него не могут создавать проекты или принимать идеи (`403 organization_not_verified`); существующие компании автоматически одобрены. Вкладка «Organizations» в админ-панели, баннер в кабинете организатора, неодобренные компании скрыты из поиска.
