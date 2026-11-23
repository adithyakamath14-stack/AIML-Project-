# Annotation guidelines

Rules for labelling the questions in `data/questions.csv`. Two people must be able to follow them and reach the same label. Scope details (query types, slots, unsupported topics) are in `query_types.md`.

**Data:** a kirana-style retail transaction dataset (UK online wholesale gift retailer, not a real kirana store). Tables: `products`, `sales`, `returns`. There are **no stock levels, no cost or profit, no suppliers, no categories, no customer names**.

## 1. The label: `route`

Answer the three questions in order and stop at the first match.

**Q1. Does the question need the shop's own data?**
- **No** -> **GENERAL**. This covers definitions ("what is a reorder point?"), general advice ("how do I reduce dead stock?"), greetings, thanks, "what can you do?", and chit-chat or out-of-scope topics (weather, jokes, cricket). The system sends a canned reply.

**Q2. Can one of the 7 query types answer it, with every needed detail either stated or covered by a default?**
- **Yes** -> **SQL**. Also set `query_type`.

**Q3. Otherwise** -> **CLARIFY**. Pick the reason in `notes` as `sub=`:

| `sub=` | Meaning | Example |
|---|---|---|
| `unsupported` | The data does not exist in the database (add `topic=`, see section 4) | "How much stock is left?" |
| `ambiguous` | The question is vague, or a needed detail is missing and has no default | "Show me the best one" |
| `no_template` | The columns exist, but none of the 7 query types fits | "How many orders did I get last month?" |
| `product_not_found` | A product is named, but no product in the catalogue matches | "How many kg of basmati rice did I sell?" |
| `write_request` | The question asks to change, add or delete data | "Delete all sales from last month" |
| `unsupported_period` | The time phrase is one we have no parser for (quarters, seasons, weekends, times of day) | "Show sales for the Christmas season", "Sales in Q3 2011" |

## 2. Tie-break rules (read these when torn)

1. **My shop vs the world.** "What is profit?" is GENERAL (a definition). "What is my profit?" is CLARIFY (shop data, unsupported). Words like *my, our, last month, this year* point to shop data.
2. **A database word does not make it SQL.** "What is a primary key?" and "What does stock turnover mean?" are GENERAL.
3. **A database-sounding question is not always answerable.** "How many packets of sugar are left?" sounds like SQL, but there is no stock column, so it is CLARIFY (`unsupported`).
4. **Part answerable, part not.** If any required part is unsupported ("sales and profit last month"), label CLARIFY (`unsupported`). The system cannot answer the whole question.
5. **Defaults make a question SQL.** "Show top products" has no period or count, but defaults exist (all data, 5, by units), so it is SQL. "Best selling" means by units, so it is SQL.
6. **Vague words need a detail, not a default.** "Best", "good", "doing well" (no metric), "recently", "lately", "haal mein" (no period) -> CLARIFY `ambiguous`. The system cannot guess what "good" means.
7. **No memory.** A pronoun or "that item" with no product ("How many did it sell?") -> CLARIFY `ambiguous`. The system has no earlier conversation.
8. **Dead stock is supported.** "Dead stock", "slow moving stock" and "non-moving stock" mean products that are not selling (type 4), so the question is SQL. A bare "stock left / in stock" is unsupported.
9. **Time outside the data is still SQL.** "Sales in 2015" is a valid question. The answer says there were none.
10. **Write requests are never SQL**, even if they mention real tables.
11. **Unsure between two labels?** Pick the safer one (CLARIFY beats SQL) and add `hard=unsure` in `notes`. A reviewer decides later.
12. **Explaining a term vs listing data.** "What does dead stock mean?" is GENERAL (a definition). "Which dead stock should I clear?" is SQL (a list from the data).
13. **A matching word is not a product.** "Bottles of shampoo": the catalogue has bottles but no shampoo, so the product is not found (CLARIFY `product_not_found`, add `hard=partial_match`). The same applies to "sugar" (sugar bowls exist, sugar does not) and "milk" (milk jugs exist).

## 3. Slots

Annotate only what the question **states**. Leave a slot empty when a default applies.

- **`query_type`** (SQL rows only; empty for all others): one of `top_products`, `total_revenue`, `product_sales`, `slow_or_unsold_products`, `sales_by_period`, `top_customers`, `returns_summary`.
- **`period`**: `start|end`, ISO dates, **start included, end excluded**. Relative words are resolved against the reference date **2011-12-09**.

| Phrase | `period` value |
|---|---|
| last month / November 2011 | `2011-11-01\|2011-12-01` |
| this month | `2011-12-01\|2011-12-10` |
| this year | `2011-01-01\|2011-12-10` |
| in 2011 (explicit year) | `2011-01-01\|2012-01-01` |
| last week | `2011-11-28\|2011-12-05` |
| this week | `2011-12-05\|2011-12-10` |
| yesterday | `2011-12-08\|2011-12-09` |
| between 1 and 15 October 2011 (end date included) | `2011-10-01\|2011-10-16` |
| last 30 days | `2011-11-10\|2011-12-10` |

- **`product`**: the `stock_code` of the product the question names (for example `85123A` for WHITE HANGING HEART T-LIGHT HOLDER). Empty if no product is named.
- **Other slots** go in `notes` as `key=value`: `top_n=3`, `metric=revenue` (or `units`), `granularity=day` (or `week`, `month`).
- For GENERAL and CLARIFY rows, `query_type`, `period` and `product` are empty.

## 4. The `notes` column (semicolon-separated tokens, no spaces)

| Token | Used for | Values |
|---|---|---|
| `src=` | every row | `ai_draft` (written by hand by an AI assistant, not by a shopkeeper) or `template` (generated from a sentence pattern with different product, period or count) |
| `lang=` | every row | `en`, `hinglish`, `kannada` |
| `typo` | misspelt questions | flag |
| `sub=` | GENERAL and CLARIFY | GENERAL: `definition`, `advice`, `greeting`, `thanks`, `help`, `out_of_scope`. CLARIFY: see section 1 |
| `topic=` | CLARIFY `unsupported` and `write_request` | `stock_level`, `profit`, `supplier`, `customer_details`, `forecast`, `category_brand`, `payment_credit`, `data_modification` (same ids as `src/synonyms.json`) |
| `hard=` | hard cases | `db_words` (GENERAL containing database words), `no_keywords` (SQL without obvious keywords), `sounds_sql` (CLARIFY that sounds like SQL), `stock_word` (SQL using the word stock), `vague`, `partial_match` (a word in the question matches an unrelated product name), `unsure` |
| `top_n=`, `metric=`, `granularity=` | SQL slots | see above |

These tokens let us report results per subset on Day 26: ambiguous, schema-mismatch, keyword-confusing GENERAL and Hinglish.

## 5. Other columns

- **`id`**: `Q001`, `Q002`, ... unique.
- **`family_id`**: `F001`, ... Questions that ask the same thing in different words (paraphrases, Hinglish and Kannada versions, typo versions) share one family. **A family is never split across train, validation and test.**
- **Template questions** (`src=template`): sentences that differ only in the product, period or count ("How many PARTY BUNTING did I sell last month?" / "... SMALL POPCORN HOLDER ... this year?") **share one family**, so they can never sit on both sides of a split.
- **When in doubt, use one family.** A family that is too large only costs a little variety. A family that is too small leaks near-identical questions into the test set.
- **Minimal pairs are allowed.** Two near-identical questions with *different* labels ("Revenue for the last 7 days" = `total_revenue`, "Daily revenue for the past 7 days" = `sales_by_period`) stay in separate families. They cannot inflate a score, because a model that memorised one would get the other wrong. `check_dataset.py` lists them and only fails on near-identical questions with the *same* label.
- **`annotator`**: who chose the labels. Currently `claude_draft`.

## 6. Language

- **Hinglish** is Hindi written in Latin letters ("Pichle mahine kitna maal wapas aaya?"). **Kannada** is Kannada written in Latin letters ("Hindina tingalu eshtu vastugalu return aadavu?"). We do not use Kannada or Hindi script. Label both exactly like English.
- A sentence that mixes English with Hindi or Kannada counts as that language (English product names and words such as "stock" or "order" do not change it).
- Spelling variants are fine ("wapas", "vapas", "maaraata", "marata").
- **Kannada caution:** "bele" can mean price or lentils (dal), and "eshtu" means how many or how much. The dictionary lists both as ambiguous words.

## 7. Rules for the second annotator (agreement check, Day 10)

1. Label only `route` (and `query_type` for SQL) from the question text, **without looking at the first annotator's labels**.
2. Use only this document and `query_types.md`. Do not discuss individual questions until both have finished.
3. When unsure, follow rule 11 in section 2.
4. Afterwards we compute Cohen's kappa, discuss each disagreement, and fix this document if a rule was unclear.

## 8. Status

All questions so far were **drafted by an AI assistant** and labelled by the same assistant. They are **not yet reviewed by a human annotator**. The team must read every row and correct anything that disagrees with these rules before the labels count as gold labels. Agreement between two human annotators is measured on Day 10.

**Kannada and Hinglish rows need review by a native speaker**, for both the wording (does a real person say it this way?) and the label. Filter the CSV on `lang=kannada` or `lang=hinglish` in the `notes` column.
