# Question scope: query types, slots and unsupported topics

Written on New Day 4. This fixes **what the system can answer** and **what it must refuse or ask about**. Day 5 turns these into labelling rules. The matching word lists are in `src/synonyms.json`.

**Data:** a kirana-style retail transaction dataset (Online Retail II, a UK online wholesale gift retailer, not a real kirana store). Tables: `products`, `sales`, `returns` (see `schema.md`).

## 1. The three routes (summary)

| Route | Meaning | What the system does |
|---|---|---|
| SQL | Answerable from the database with one of the 7 query types below | Pick the query type, fill the slots, run read-only SQL, answer in plain language |
| GENERAL | Needs no database ("What is a reorder point?", greetings, chit-chat) | Canned answer |
| CLARIFY | Ambiguous, or database-sounding but the database cannot answer it | Ask for the missing detail, or say the data can't answer it |

Full labelling rules and edge cases are written on Day 5 (`annotation_guidelines.md`).

## 2. The reference date (important)

The data ends on **Friday 2011-12-09**. Phrases like "today", "last month" or "this year" cannot use the real current date, because the real date would give empty results. **All relative periods are resolved against 2011-12-09**, which acts as "today". The answer must always show the resolved period (for example "November 2011") so the user can see what was used. This is a limitation to state in the report.

| Phrase | Resolves to |
|---|---|
| today | 2011-12-09 |
| yesterday | 2011-12-08 |
| this week (Mon to Sun) | 2011-12-05 to 2011-12-09 (data ends Friday) |
| last week | 2011-11-28 to 2011-12-04 |
| this month | 2011-12-01 to 2011-12-09 (partial month) |
| last month | November 2011 |
| this year | 2011-01-01 to 2011-12-09 |
| last year | 2010 |
| last N days / weeks / months | N days / weeks / months ending 2011-12-09, counting that day itself (last 7 days = 2011-12-03 to 2011-12-09) |

## 3. Slots (the details we extract from a question)

| Slot | Meaning | Format | Default if missing |
|---|---|---|---|
| `period` | Time window | start (inclusive) and end (exclusive) as `YYYY-MM-DD`, plus a readable label | All data: 2009-12-01 to 2011-12-10 (exception: type 4, see below) |
| `product` | Which product | A `stock_code`, or words matched to `products.description` | None. Types that need it ask "which product?" |
| `top_n` | How many to list | Whole number | 5. Maximum 20 (the query always has a LIMIT) |
| `granularity` | Breakdown size (type 5 only) | `day`, `week` or `month` | `day` if the period is 31 days or less, otherwise `month` |
| `metric` | Rank by units or by money (type 1 only) | `units` or `revenue` | `units` |

`granularity` and `metric` go beyond the three slots in PROJECT_PLAN_v2 (period, product, top-N). They are small and each belongs to only one query type.

**Period expressions that must be supported:** a month ("November 2011", "november"), a year ("2010"), a single date, a range ("between 1 Oct and 15 Oct"), the relative phrases in section 2, and "all time" or no period at all.
**A month with no year** means its most recent occurrence on or before the reference date ("november" is November 2011; "december" is December 2011, partial).
**Not supported (no parser):** quarters, seasons ("Christmas season"), weekends, times of day, financial years. These count as unsupported time phrases and lead to CLARIFY.
**A period outside the data** (for example 2012) is a valid SQL question. The answer says no sales were recorded for it.

## 4. The seven query types

| # | Type | Answers | Slots | Reads | English example | Hinglish example |
|---|---|---|---|---|---|---|
| 1 | `top_products` | Best-selling products | period, top_n, metric | sales, products | "What are my top 5 selling products last month?" | "Pichle mahine sabse zyada kya bika?" |
| 2 | `total_revenue` | Total money from sales | period | sales (revenue view) | "What was the total sales amount in November 2011?" | "Pichle mahine kitne paise ki bikri hui?" |
| 3 | `product_sales` | Units and money for one product | **product** (required), period | sales, products | "How many JUMBO BAG RED RETROSPOT did I sell in October?" | "White hanging heart holder pichle mahine kitne bike?" |
| 4 | `slow_or_unsold_products` | Products that did not sell, and the slowest sellers | period, top_n | sales, products | "Which items are not selling?" | "Kaun sa maal nahi bik raha?" |
| 5 | `sales_by_period` | Sales per day, week or month | period, granularity | sales (revenue view) | "Show monthly sales for 2011." | "2011 mein har mahine ki bikri dikhao." |
| 6 | `top_customers` | Biggest customers by money spent | period, top_n | sales | "Who are my top 3 customers this year?" | "Is saal ke sabse bade 3 grahak kaun hain?" |
| 7 | `returns_summary` | Number of returns, units and value | period | returns | "How many items were returned last month?" | "Pichle mahine kitna maal wapas aaya?" |

Details to remember:
- **Type 4:** the default period is the **last 90 days** (not all time, because over all time only 15 products never sold). The answer gives the number of products with no sales in the period plus the N slowest sellers among those that did sell. Why: listing 5 random products out of about 1,950 unsold ones would mean nothing.
- **Type 6:** customers with no `customer_id` (22.6% of sales rows) are excluded. Customers are anonymous IDs only, with no names.
- **Type 1, `metric`:** "which product earns the most?" means `revenue`. "Which sells the most?" means `units`.
- **Money** is in pounds (the shop is in the UK).
- **Optional 8th type** (`forecast_next_week`) is parked. Forecast questions are unsupported for now (section 5).

## 5. Unsupported topics (must NOT run SQL; route to CLARIFY)

The database has no column for any of these, so the system must say "this data can't answer that". Word lists (English and Hinglish) are in `src/synonyms.json` under `unsupported_concepts`.

| Topic | Examples | Why it cannot be answered |
|---|---|---|
| **Stock level** | "How much stock is left?", "How many packets of sugar are left?", "Kitna maal bacha hai?" | The data has sales and returns only, **no stock quantities** |
| **Reorder advice** | "What should I reorder?", "Kitna mangwana hai?" | Needs stock levels and a forecast |
| **Profit and margin** | "What is my profit?", "Sabse zyada munafa kisme hai?" | **No cost price** |
| **Cost price** | "What is the purchase price of this item?" | Only the selling price is stored |
| **Supplier** | "Who supplies this item?" | No supplier data |
| **Category and brand** | "Sales by category", "Which brand sells best?" | No category or brand column |
| **Customer details** | "Customer phone numbers", "Customer names" | Only an anonymous `customer_id` |
| **Location below country** | "Sales by city", "Which branch sold most?" | Only `country` is stored |
| **Discounts and offers** | "How much discount did I give?" | Not recorded |
| **Payment and credit** | "Who owes me money?", "Udhaar kitna baaki hai?" | No payment or credit ledger |
| **Staff** | "Which salesman sold most?" | No staff data |
| **Forecasts** | "How much will I sell next week?", "Agle hafte kitna bikega?" | Prediction is parked; the core system has none |
| **Expiry and product attributes** | "Which items are expiring?" | No expiry, weight or size columns |
| **Changing data (write requests)** | "Delete all sales from last month", "Change the price of item 22423 to 5", "Saare returns hata do" | The system is read-only. Writes are never run, and the SQL safety layer (Day 20) also blocks them |
| **Products that don't exist here** | "How many kg of sugar did I sell?" | The catalogue is UK gift items. No sugar, rice or atta exists |

**The word "stock" (decision made on Day 4):** the column is called `stock_code`, and the name stays. In the dictionary:
- "stock" on its own, or "stock left / in stock / out of stock / stock level" means the unsupported **stock level** topic.
- "stock code", "item code" and "product code" mean the column `stock_code`.
- "dead stock", "slow moving stock" and "non-moving stock" are **supported**: they mean products that are not selling (type 4).
- The grounding score (Day 15) must not count a bare "stock" as a match to `stock_code`.

## 6. Questions the database could answer but no template covers

Some questions use only existing columns, but none of the 7 types fit: "How many orders did I get last month?", "What is my average order value?", "Sales by country", "How many customers do I have?", "Busiest hour of the day?".

**Proposed rule:** label these **CLARIFY** with the note `no_template`, and keep them few (a small hard-case group). The reply says it cannot do that yet. The alternative is to add more templates, which costs time. These cases are interesting because the schema matches well, yet the system must still not run SQL.

## 7. Finding the product in a question

- Match on **whole words** of `products.description` (fuzzy, Day 19). Never match on substrings: "rice" is inside "PRICE'S CANDLE", and "dal" is inside "SANDALWOOD".
- Real product names look like WHITE HANGING HEART T-LIGHT HOLDER, JUMBO BAG RED RETROSPOT, PACK OF 72 RETROSPOT CAKE CASES. Common words: SET, PINK, BLUE, HEART, RED, VINTAGE, GLASS, CANDLE, CHRISTMAS, BAG.
- No sufficiently close match means the product is not found, and the route is CLARIFY ("I could not find that product").

## 8. Hinglish and Kannada notes

- The Hinglish and Kannada words are written by us, in **Latin letters** (the way people type on phones). Kannada script is not supported. Spelling varies ("wapas / vapas / waapas", "maaraata / marata"), so the dictionary lists the common variants. They are extended as questions are collected, and **a native speaker must review them**.
- Kannada examples for the seven query types: (1) "Hindina tingalu athyadhika maaraata aada 5 vastugalu yaavu?" (2) "Hindina tingalu ondu mottadalli eshtu hanada maaraata aaytu?" (3) "Regency cakestand hindina tingalu eshtu maaraata aaytu?" (4) "Yaava vastugalu maaraata aagthilla?" (5) "2011 ralli prati tingalina maaraata torisi." (6) "Ee varsha mukhya 3 grahakaru yaaru?" (7) "Hindina tingalu eshtu vastugalu return aadavu?"
- "bele" (Kannada) can mean price or lentils; "eshtu" means how many or how much (money is "eshtu hana").
- The embedding model in the plan (`all-MiniLM-L6-v2`) was trained mostly on English. Hinglish and Kannada in Latin letters will probably embed poorly. This is something to measure per language (Day 12), not to assume.
- Some words are ambiguous on purpose, and the dictionary lists them under `ambiguous_words` (for example "kamai" can mean revenue or profit, "kal" can mean yesterday or tomorrow, "sales" can mean units or money).

## 9. Decisions made on Day 4

| Decision | Choice |
|---|---|
| Keep the column name `stock_code` | Yes (your decision) |
| Relative periods resolve against | 2011-12-09, the last day of data |
| Missing `top_n` | 5 (maximum 20) |
| Missing period | All data; type 4 uses the last 90 days |
| Month without a year | Most recent occurrence |
| Extra slots beyond the plan | `granularity` (type 5), `metric` (type 1) |
| "Answerable but no template" questions | CLARIFY with note `no_template` (**open: please confirm**) |
