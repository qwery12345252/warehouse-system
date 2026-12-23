# Матрица прав доступа и структура БД

## 1. Роли пользователей
1. **admin (Администратор)** — полный доступ к управлению пользователями, ролями, справочниками, складом, отчётами и журналом аудита.
2. **storekeeper (Кладовщик)** — оформление поступлений и списаний, просмотр каталога и остатков, запуск расчёта остатков. Не может изменять цены, удалять товары, управлять пользователями и выгружать финансовые отчёты.
3. **manager (Менеджер)** — управление каталогом (добавление товаров/категорий/поставщиков, изменение цен), просмотр остатков, выявление дефицита, экспорт отчётов в CSV. Не может проводить физические складские операции (приход/списание) и управлять пользователями.

## 2. Матрица полномочий

| Операция / Функция | Администратор (`admin`) | Кладовщик (`storekeeper`) | Менеджер (`manager`) |
|---|:---:|:---:|:---:|
| Регистрация / Вход / Выход / Смена пароля | ✅ | ✅ | ✅ |
| Редактирование своего профиля | ✅ | ✅ | ✅ |
| Просмотр списка и поиск пользователей | ✅ | ❌ | ❌ |
| Смена ролей и блокировка пользователей | ✅ | ❌ | ❌ |
| Просмотр журнала аудита и статистики | ✅ | ❌ | ❌ |
| Просмотр каталога и остатков | ✅ | ✅ | ✅ |
| Добавление категорий, поставщиков, товаров | ✅ | ❌ | ✅ |
| Изменение цены товара и удаление товара | ✅ | ❌ | ✅ |
| Оформление поступления (`register_incoming`) | ✅ | ✅ | ❌ |
| Оформление списания (`register_outgoing`) | ✅ | ✅ | ❌ |
| Просмотр истории движений по товару | ✅ | ✅ (свои операции) | ✅ (все операции) |
| Расчёт остатков и выявление дефицита | ✅ | ✅ | ✅ |
| Экспорт финансового отчёта в CSV | ✅ | ❌ | ✅ |
| Просмотр и отметка своих уведомлений | ✅ | ✅ | ✅ |

## 3. ER-диаграмма базы данных (Mermaid)

```mermaid
erDiagram
    USERS ||--o{ STOCK_MOVEMENTS : creates
    USERS ||--o{ AUDIT_LOGS : performs
    USERS ||--o{ NOTIFICATIONS : receives
    CATEGORIES ||--o{ PRODUCTS : contains
    SUPPLIERS ||--o{ PRODUCTS : supplies
    PRODUCTS ||--o{ STOCK_MOVEMENTS : tracked_in

    USERS {
        int id PK
        string username UK
        string password_hash
        string full_name
        string email
        string role
        int is_active
        string created_at
    }
    CATEGORIES {
        int id PK
        string name
        string description
    }
    SUPPLIERS {
        int id PK
        string name
        string contact_email
        string phone
    }
    PRODUCTS {
        int id PK
        string name
        int category_id FK
        int supplier_id FK
        string price
        int min_stock
        int quantity
        int is_deleted
    }
    STOCK_MOVEMENTS {
        int id PK
        int product_id FK
        int user_id FK
        string movement_type
        int amount
        string timestamp
        string note
    }
    NOTIFICATIONS {
        int id PK
        int user_id FK
        string event_type
        string message
        int is_read
        string created_at
    }
    AUDIT_LOGS {
        int id PK
        int user_id FK
        string action
        string details
        string timestamp
    }
```
