# Database schema (`db/kirana.db`)

Built by `db/build_db.py` from the cleaned Online Retail II data.

**Important:** the source is a UK online *wholesale* gift retailer. We call it a "kirana-style retail transaction dataset". It is not data from a real kirana store.

## Tables

| Table | Columns | Rows |
|---|---|---:|
| `products` | `stock_code` (primary key), `description` | 4,888 |
| `sales` | `invoice`, `stock_code`, `quantity`, `unit_price`, `invoice_date`, `customer_id`, `country` | 1,002,069 |
| `returns` | same columns as `sales` | 16,842 |
| view `sales_revenue` | all `sales` columns + `revenue` (= `quantity * unit_price`) | 1,002,069 |

Row counts are from the actual build.

## Column notes
- `invoice_date` is text in the form `YYYY-MM-DD HH:MM:SS`, so it sorts and filters correctly. Data runs from 2009-12-01 to 2011-12-09.
- `quantity` is always positive. In `returns` it means units returned.
- `customer_id` is empty (NULL) in 226,546 sales rows (guest checkouts). It is kept as NULL.
- `unit_price` is in pounds (the shop is in the UK).
- One invoice has many rows, one per product line, so `invoice` is not unique.

## What is NOT in the database
- **No stock levels.** The dataset has none, so "how much sugar is left?" cannot be answered. Such questions must route to CLARIFY.
- **No cost price, so no profit.**
- No suppliers, and no product categories.

## How `sales` and `returns` were made
Both come from `src/clean_data.py` (row counts for every step are in `docs/cleaning_log.md`; reasons are in `docs/decisions.md`).
- `sales` (`dataset/online_retail_cleaned.csv`): no duplicates, no cancellations, positive quantity and price, real products only, and orders cancelled within 1 hour removed.
- `returns` (`dataset/returns.csv`): cancelled invoices and negative quantities, de-duplicated, real products only, price > 0. The same "cancelled within 1 hour" pairs removed from `sales` are also removed here (1,072 rows), so no return refers to a sale that is missing.

## Known limitations
- A return is not linked to the original sale (the data has no such link).
- Returns that have no sale in the dataset can exist, for example a return of an order placed before Dec 2009.
- Only one schema, a fixed time span, and one (UK-centred) business.

## Indexes and speed
- `idx_sales_product_date` on `sales(stock_code, invoice_date)`: makes "was this product sold in this period?" fast. Without it, the "slow or unsold products" example query took 6-11 seconds; with it, about 50 ms. Same answer either way (checked).
- `idx_sales_date`, `idx_sales_cust`, `idx_returns_product`, `idx_returns_date`.
- Database file size: about 154 MB. Re-check with `python db/sanity_checks.py` (every example query must finish in under 1 second).

## Heads-up for schema grounding (Day 15)
The column `stock_code` contains the word **"stock"**. A question like "how much stock is left?" would partly match this column, so a naive grounding score would rate it as well grounded, when the database has no stock *levels*. The synonym dictionary (Day 4) must handle this explicitly, for example by treating "stock" alone as an unsupported concept and matching `stock_code` only for "stock code" or "item code".
