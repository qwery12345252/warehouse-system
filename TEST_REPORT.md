# Отчёт о тестировании (TEST_REPORT)

Тестирование выполнено с помощью фреймворка `pytest` (`py -m pytest -v`). Всего реализовано **38 автоматизированных тестов**, покрывающих бизнес-логику, валидацию, права доступа, архивирование, импорт, массовые операции, резервное копирование и веб-интерфейс Flask.

| № | Тестовый сценарий | Проверяемый модуль / функционал | Ожидаемый результат | Статус |
|---|---|---|---|---|
| 01 | `test_01_login_success_and_password_hashed` | `AuthService` (вход и хеширование) | Успешный вход, пароль хранится в виде PBKDF2-хеша | PASSED |
| 02 | `test_02_login_invalid_password` | `AuthService` (неверный пароль) | Исключение `ValueError` | PASSED |
| 03 | `test_03_blocked_user_cannot_login` | `AuthService` (блокировка) | Заблокированный пользователь получает `PermissionDeniedError` | PASSED |
| 04 | `test_04_duplicate_username_rejected` | `AuthService` (уникальность логина) | Дубликат логина отклоняется с `ValueError` | PASSED |
| 05 | `test_05_change_password_and_relogin` | `AuthService` (смена пароля) | Старый пароль не подходит, вход по новому успешен | PASSED |
| 06 | `test_06_storekeeper_can_move_stock_but_cannot_change_price` | RBAC (`storekeeper`) | Приход разрешён, изменение цены запрещено (`PermissionDeniedError`) | PASSED |
| 07 | `test_07_manager_can_edit_catalog_but_cannot_move_stock` | RBAC (`manager`) | Смена цены разрешена, приход запрещён (`PermissionDeniedError`) | PASSED |
| 08 | `test_08_non_admin_cannot_access_admin_panel` | RBAC (админ-панель) | Менеджер не может просматривать список пользователей | PASSED |
| 09 | `test_09_storekeeper_sees_only_own_movements` | Персонализация данных | Кладовщик видит только свои операции, менеджер — все | PASSED |
| 10 | `test_10_cannot_edit_other_user_profile_or_read_notifications` | Персонализация данных | Запрет доступа к чужому профилю и уведомлениям | PASSED |
| 11 | `test_11_admin_changes_role_and_notifies_user` | Админ-панель + уведомления | Роль изменена, пользователю создано уведомление | PASSED |
| 12 | `test_12_cannot_block_or_demote_last_active_admin` | Админ-панель (защита) | Запрет блокировки/понижения последнего активного админа | PASSED |
| 13 | `test_13_low_stock_triggers_manager_notification` | `StockService` + `NotificationService` | При остатке ниже `min_stock` менеджеру приходит уведомление | PASSED |
| 14 | `test_14_mark_all_notifications_read` | `NotificationService` | Массовая отметка уведомлений как прочитанных | PASSED |
| 15 | `test_15_persistence_after_app_restart` | `Database` (SQLite) | Данные и остатки сохраняются после пересоздания сервисов | PASSED |
| 16 | `test_16_admin_audit_logs_and_stats` | Журнал аудита и статистика | Корректный подсчёт статистики и записей аудита | PASSED |
| 17 | `test_17_update_product_full_and_invalid_relation` | `CatalogService` (редактирование) | Обновление карточки товара и проверка внешних ключей | PASSED |
| 18 | `test_18_reproduce_bug_edit_product_empty_name_or_negative_min_stock` | Регрессионный тест | Запрет пустого имени и отрицательного порога при редактировании | PASSED |
| 19 | `test_19_end_to_end_scenario_create_receive_ship_and_analytics` | Сквозной сценарий + `AnalyticsService` | Создание -> приход -> списание -> пересчёт аналитики | PASSED |
| 20 | `test_20_web_app_login_and_catalog_render` | Веб-интерфейс `Flask` | Авторизация через HTTP POST и рендер каталога | PASSED |
| 21 | `test_21_import_valid_csv_success` | `ImportService` (корректный CSV) | Предпросмотр и успешная загрузка товара в БД | PASSED |
| 22 | `test_22_import_invalid_format_rejected` | `ImportService` (формат файла) | Файл `.txt` отклонён с `ValueError` | PASSED |
| 23 | `test_23_import_missing_required_fields` | `ImportService` (структура) | Отсутствие обязательных столбцов вызывает `ValueError` | PASSED |
| 24 | `test_24_import_duplicate_file_rejected` | `ImportService` (повторный импорт) | Повторная загрузка выявляет дубликат и не добавляет его в БД | PASSED |
| 25 | `test_25_import_business_rule_violation_negative_price_and_nonzero_qty` | `ImportService` (бизнес-правила) | Отрицательная цена и ненулевой остаток отклоняются | PASSED |
| 26 | `test_26_bulk_incoming_success` | `BulkService` (массовый приход) | Остатки увеличены по всем выбранным товарам | PASSED |
| 27 | `test_27_bulk_operation_invalid_data` | `BulkService` (валидация) | Пустой список или отрицательное количество отклоняются | PASSED |
| 28 | `test_28_bulk_operation_permission_denied` | `BulkService` (полномочия) | Кладовщику запрещена массовая смена категорий | PASSED |
| 29 | `test_29_backup_creation_and_listing` | `BackupService` (создание копии) | Создание файла резервной копии и отображение в списке | PASSED |
| 30 | `test_30_backup_restore_and_pre_restore_safety_copy` | `BackupService` (восстановление) | Создание `pre_restore` копии и точный откат состояния БД | PASSED |
| 31 | `test_31_archive_product_success_and_saves_date` | `CatalogService` (архивирование) | Товар переведён в архив, сохранена дата, скрыт из активных | PASSED |
| 32 | `test_32_restore_product_from_archive_success` | `CatalogService` (восстановление) | Товар возвращён в активный каталог, `archived_at` очищено | PASSED |
| 33 | `test_33_cannot_archive_product_with_positive_stock` | Бизнес-ограничения архива | Запрет архивирования товара с ненулевым остатком | PASSED |
| 34 | `test_34_cannot_archive_already_archived_product` | Бизнес-ограничения архива | Повторное архивирование отклонено (`RuntimeError`) | PASSED |
| 35 | `test_35_restore_conflict_when_active_duplicate_name_exists` | Проверка конфликтов | Восстановление отклонено при наличии активного дубликата | PASSED |
| 36 | `test_36_archived_state_persists_after_restart` | `Database` (SQLite) | Архивный статус и дата сохраняются после перезапуска | PASSED |
| 37 | `test_37_archived_product_blocks_new_operations_but_preserves_history` | Интеграция со складом | Новые операции запрещены, история движений сохранена | PASSED |
| 38 | `test_38_storekeeper_cannot_archive_or_restore` | RBAC (разграничение прав) | Кладовщик получает `PermissionDeniedError` | PASSED |
