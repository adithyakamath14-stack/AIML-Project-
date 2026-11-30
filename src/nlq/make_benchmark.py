"""
make_benchmark.py
-----------------
Writes data/nlq_benchmark.jsonl: the questions, the possible meanings of each one, the correct SQL for every meaning, and
which meaning the (simulated) shop owner has in mind. The intended meaning is picked at random with a fixed seed, so it
does not favour whatever the system tends to assume.

The questions and SQL were drafted by an AI. Your team must check them with review_benchmark.py before any score is
reported. The file is never overwritten.

    python src/nlq/make_benchmark.py
"""

import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sql_validator as sv  # noqa: E402
from nlq import clarify, config  # noqa: E402

SEED = 20261201
PREV_MONTH = ("2011-11-01", "2011-12-01")
LAST_30 = ("2011-11-10", "2011-12-10")
LAST_90 = ("2011-09-11", "2011-12-10")


def between(start, end):
    return f"invoice_date >= '{start}' AND invoice_date < '{end}'"


def year(y):
    return between(f"{y}-01-01", f"{y + 1}-01-01")


def month(y, m):
    return between(f"{y}-{m:02d}-01", f"{y + (m == 12)}-{m % 12 + 1:02d}-01")


def meaning(key, words, sql, columns, **choices):
    return {"key": key, "meaning": words, "sql": " ".join(sql.split()), "columns": sorted(columns.split()), "choices": choices}


def clear(language, question, sql, columns):
    return (language, "clear", question, [meaning("only", question, sql, columns)])


def ambiguous(language, question, *meanings):
    return (language, "ambiguous", question, list(meanings))


def unanswerable(language, question):
    return (language, "unanswerable", question, [])


NAMED = "products AS p JOIN sales_revenue AS s ON s.stock_code = p.stock_code"
UNITS, REVENUE, ORDERS = "SUM(quantity)", "ROUND(SUM(revenue), 2)", "COUNT(DISTINCT invoice)"
DAY, QTY, MONEY, BILL, WHO, WHERE_ = "sales.invoice_date", "sales.quantity", "sales_revenue.revenue", "sales.invoice", "sales.customer_id", "sales.country"
NAME = "products.description"
RDAY, RQTY = "returns.invoice_date", "returns.quantity"


def top_products(measure, where, count):
    return f"SELECT p.description FROM {NAMED} WHERE {where} GROUP BY p.description ORDER BY {measure} DESC LIMIT {count}"


def top_customers(measure, where, count):
    return f"SELECT customer_id FROM sales_revenue WHERE {where} AND customer_id IS NOT NULL GROUP BY customer_id ORDER BY {measure} DESC LIMIT {count}"


def total(measure, where, table="sales_revenue"):
    return f"SELECT {measure} FROM {table} WHERE {where}"


def questions():
    items = [
        clear("en", "What was the total revenue in March 2010?", total(REVENUE, month(2010, 3)), f"{MONEY} {DAY}"),
        clear("en", "How many units were sold in July 2010?", total(UNITS, month(2010, 7)), f"{QTY} {DAY}"),
        clear("en", "How many orders did we get in January 2011?", total(ORDERS, month(2011, 1)), f"{BILL} {DAY}"),
        clear("en", "How many units were returned in June 2011?", total(UNITS, month(2011, 6), "returns"), f"{RQTY} {RDAY}"),
        clear("en", "Which 3 products sold the most units in August 2011?", top_products("SUM(s.quantity)", month(2011, 8), 3), f"{NAME} {QTY} {DAY}"),
        clear("en", "Show the top 5 countries by revenue in 2011.",
              f"SELECT country FROM sales_revenue WHERE {year(2011)} GROUP BY country ORDER BY SUM(revenue) DESC LIMIT 5", f"{WHERE_} {MONEY} {DAY}"),
        clear("en", "What was the total money earned from the Netherlands in 2010?",
              total(REVENUE, f"country = 'Netherlands' AND {year(2010)}"), f"{MONEY} {WHERE_} {DAY}"),
        clear("en", "How many different customers ordered in April 2011?", total("COUNT(DISTINCT customer_id)", month(2011, 4)), f"{WHO} {DAY}"),
        clear("en", "What was the largest quantity sold on a single line in 2011?", total("MAX(quantity)", year(2011)), f"{QTY} {DAY}"),
        clear("en", "Give the revenue for 1 December 2011.", total(REVENUE, between("2011-12-01", "2011-12-02")), f"{MONEY} {DAY}"),
        clear("en", "Which customer spent the most money in 2010?", top_customers("SUM(revenue)", year(2010), 1), f"{WHO} {MONEY} {DAY}"),
        clear("en", "What was the total value of goods returned in 2011?", total("ROUND(SUM(quantity * unit_price), 2)", year(2011), "returns"),
              f"{RQTY} returns.unit_price {RDAY}"),
        clear("en", "How many units of WHITE HANGING HEART T-LIGHT HOLDER were sold in 2011?",
              f"SELECT SUM(s.quantity) FROM {NAMED} WHERE p.description = 'WHITE HANGING HEART T-LIGHT HOLDER' AND {year(2011)}", f"{NAME} {QTY} {DAY}"),
        clear("en", "What was the revenue from PARTY BUNTING in October 2011?",
              f"SELECT ROUND(SUM(s.revenue), 2) FROM {NAMED} WHERE p.description = 'PARTY BUNTING' AND {month(2011, 10)}", f"{NAME} {MONEY} {DAY}"),
        clear("en", "Which country returned the most units in 2011?",
              f"SELECT country FROM returns WHERE {year(2011)} GROUP BY country ORDER BY SUM(quantity) DESC LIMIT 1", f"returns.country {RQTY} {RDAY}"),
        clear("en", "How many invoices came from EIRE in 2011?", total(ORDERS, f"country = 'EIRE' AND {year(2011)}"), f"{BILL} {WHERE_} {DAY}"),
        clear("en", "Show revenue for each month from January to June 2011.",
              f"SELECT ROUND(SUM(revenue), 2) FROM sales_revenue WHERE {between('2011-01-01', '2011-07-01')} GROUP BY strftime('%Y-%m', invoice_date)", f"{MONEY} {DAY}"),
        clear("en", "What was the highest unit price of anything sold in June 2010?", total("MAX(unit_price)", month(2010, 6)), f"sales.unit_price {DAY}"),
        clear("en", "Which 5 products earned the most revenue in September 2011?", top_products("SUM(s.revenue)", month(2011, 9), 5), f"{NAME} {MONEY} {DAY}"),
        clear("en", "How many return invoices were raised in November 2011?", total(ORDERS, month(2011, 11), "returns"), f"returns.invoice {RDAY}"),
        clear("en", "On which day of October 2011 did we sell the most units?",
              f"SELECT date(invoice_date) AS day FROM sales WHERE {month(2011, 10)} GROUP BY date(invoice_date) ORDER BY SUM(quantity) DESC LIMIT 1", f"{QTY} {DAY}"),
        clear("en", "How much revenue did we make between 1 and 15 May 2011?", total(REVENUE, between("2011-05-01", "2011-05-16")), f"{MONEY} {DAY}"),
        clear("en", "How many customers from France bought something in 2011?",
              total("COUNT(DISTINCT customer_id)", f"country = 'France' AND {year(2011)}"), f"{WHO} {WHERE_} {DAY}"),
        clear("en", "What quantity of JUMBO BAG RED RETROSPOT was returned in 2011?",
              f"SELECT SUM(r.quantity) FROM products AS p JOIN returns AS r ON r.stock_code = p.stock_code WHERE p.description = 'JUMBO BAG RED RETROSPOT' AND {year(2011)}",
              f"{NAME} {RQTY} {RDAY}"),
        clear("en", "How much revenue came from outside the United Kingdom in 2010?",
              total(REVENUE, f"country <> 'United Kingdom' AND {year(2010)}"), f"{MONEY} {WHERE_} {DAY}"),
        clear("hinglish", "March 2011 mein total kitne rupaye ki bikri hui?", total(REVENUE, month(2011, 3)), f"{MONEY} {DAY}"),
        clear("hinglish", "June 2011 mein kitne units wapas aaye?", total(UNITS, month(2011, 6), "returns"), f"{RQTY} {RDAY}"),
        clear("hinglish", "2011 mein kis desh ne sabse zyada paise ka saman kharida?",
              f"SELECT country FROM sales_revenue WHERE {year(2011)} GROUP BY country ORDER BY SUM(revenue) DESC LIMIT 1", f"{WHERE_} {MONEY} {DAY}"),
        clear("hinglish", "September 2011 mein kitne invoice bane?", total(ORDERS, month(2011, 9)), f"{BILL} {DAY}"),
        clear("hinglish", "October 2011 mein kitne alag grahak aaye?", total("COUNT(DISTINCT customer_id)", month(2011, 10)), f"{WHO} {DAY}"),

        ambiguous("en", "What are the top 5 products in October 2011?",
                  meaning("units", "The five products with the most units sold in October 2011.", top_products("SUM(s.quantity)", month(2011, 10), 5), f"{NAME} {QTY} {DAY}", best="units"),
                  meaning("revenue", "The five products with the most revenue in October 2011.", top_products("SUM(s.revenue)", month(2011, 10), 5), f"{NAME} {MONEY} {DAY}", best="revenue")),
        ambiguous("en", "Which product was most popular in 2010?",
                  meaning("units", "The product with the most units sold in 2010.", top_products("SUM(s.quantity)", year(2010), 1), f"{NAME} {QTY} {DAY}", best="units"),
                  meaning("orders", "The product found on the most different invoices in 2010.", top_products("COUNT(DISTINCT s.invoice)", year(2010), 1), f"{NAME} {BILL} {DAY}", best="orders"),
                  meaning("revenue", "The product with the most revenue in 2010.", top_products("SUM(s.revenue)", year(2010), 1), f"{NAME} {MONEY} {DAY}", best="revenue")),
        ambiguous("en", "Show total sales for August 2011.",
                  meaning("revenue", "Total revenue in August 2011.", total(REVENUE, month(2011, 8)), f"{MONEY} {DAY}", sales="revenue"),
                  meaning("units", "Total units sold in August 2011.", total(UNITS, month(2011, 8)), f"{QTY} {DAY}", sales="units")),
        ambiguous("en", "Show monthly sales for the first quarter of 2011.",
                  meaning("revenue", "Revenue of each month from January to March 2011.",
                          f"SELECT ROUND(SUM(revenue), 2) FROM sales_revenue WHERE {between('2011-01-01', '2011-04-01')} GROUP BY strftime('%Y-%m', invoice_date)", f"{MONEY} {DAY}", sales="revenue"),
                  meaning("units", "Units sold in each month from January to March 2011.",
                          f"SELECT SUM(quantity) FROM sales WHERE {between('2011-01-01', '2011-04-01')} GROUP BY strftime('%Y-%m', invoice_date)", f"{QTY} {DAY}", sales="units")),
        ambiguous("en", "How many units did we sell last month?",
                  meaning("calendar", "Units sold in November 2011.", total(UNITS, between(*PREV_MONTH)), f"{QTY} {DAY}", last_month="calendar"),
                  meaning("30days", "Units sold from 10 November to 9 December 2011.", total(UNITS, between(*LAST_30)), f"{QTY} {DAY}", last_month="30days")),
        ambiguous("en", "What was the revenue last month?",
                  meaning("calendar", "Revenue in November 2011.", total(REVENUE, between(*PREV_MONTH)), f"{MONEY} {DAY}", last_month="calendar"),
                  meaning("30days", "Revenue from 10 November to 9 December 2011.", total(REVENUE, between(*LAST_30)), f"{MONEY} {DAY}", last_month="30days")),
        ambiguous("en", "Who was our best customer in December 2009?",
                  meaning("spend", "The customer who spent the most money in December 2009.", top_customers("SUM(revenue)", month(2009, 12), 1), f"{WHO} {MONEY} {DAY}", best_customer="spend"),
                  meaning("orders", "The customer with the most invoices in December 2009.", top_customers(ORDERS, month(2009, 12), 1), f"{WHO} {BILL} {DAY}", best_customer="orders"),
                  meaning("visits", "The customer who bought on the most different days in December 2009.", top_customers("COUNT(DISTINCT date(invoice_date))", month(2009, 12), 1), f"{WHO} {DAY}", best_customer="visits")),
        ambiguous("en", "Who are our top 3 customers in November 2011?",
                  meaning("spend", "The three customers who spent the most money in November 2011.", top_customers("SUM(revenue)", month(2011, 11), 3), f"{WHO} {MONEY} {DAY}", best_customer="spend"),
                  meaning("orders", "The three customers with the most invoices in November 2011.", top_customers(ORDERS, month(2011, 11), 3), f"{WHO} {BILL} {DAY}", best_customer="orders")),
        ambiguous("en", "How many units have we sold recently?",
                  meaning("30days", "Units sold from 10 November to 9 December 2011.", total(UNITS, between(*LAST_30)), f"{QTY} {DAY}", recently="30days"),
                  meaning("90days", "Units sold from 11 September to 9 December 2011.", total(UNITS, between(*LAST_90)), f"{QTY} {DAY}", recently="90days")),
        ambiguous("en", "How many products are slow-moving?",
                  meaning("none", "The number of products with no sales from 11 September to 9 December 2011.",
                          f"SELECT COUNT(1) FROM products WHERE stock_code NOT IN (SELECT stock_code FROM sales WHERE {between(*LAST_90)})", DAY, slow_moving="none"),
                  meaning("under10", "The number of products with fewer than 10 units sold (including none) from 11 September to 9 December 2011.",
                          f"SELECT COUNT(1) FROM products WHERE stock_code NOT IN (SELECT stock_code FROM sales WHERE {between(*LAST_90)} GROUP BY stock_code HAVING SUM(quantity) >= 10)",
                          f"{QTY} {DAY}", slow_moving="under10")),
        ambiguous("en", "List the fast-moving products.",
                  meaning("units", "The 10 products with the most units sold from 11 September to 9 December 2011.", top_products("SUM(s.quantity)", between(*LAST_90), 10), f"{NAME} {QTY} {DAY}", fast_moving="units"),
                  meaning("days", "The 10 products sold on the most different days from 11 September to 9 December 2011.",
                          top_products("COUNT(DISTINCT date(s.invoice_date))", between(*LAST_90), 10), f"{NAME} {DAY}", fast_moving="days")),
    ]
    for question, word, measure, column, period in (("How many candles were sold in 2011?", "CANDLE", "SUM(s.quantity)", QTY, year(2011)),
                                                     ("What was the revenue from bunting in September 2011?", "BUNTING", "ROUND(SUM(s.revenue), 2)", MONEY, month(2011, 9))):
        hit = clarify.product_hit(question, sv.DB_PATH)
        one = hit.options[0].label
        quoted = one.replace("'", "''")
        items.append(ambiguous("en", question,
                               meaning("all", f"All products with '{word.lower()}' in the name, added together.",
                                       f"SELECT {measure} FROM {NAMED} WHERE p.description LIKE '%{word}%' AND {period}", f"{NAME} {column} {DAY}", product="all"),
                               meaning("one", f"Only the product {one}.", f"SELECT {measure} FROM {NAMED} WHERE p.description = '{quoted}' AND {period}", f"{NAME} {column} {DAY}", product=one)))
    items += [
        ambiguous("en", "Outside the United Kingdom, which country was our biggest market in 2011?",
                  meaning("revenue", "The country other than the United Kingdom with the most revenue in 2011.", f"SELECT country FROM sales_revenue WHERE {year(2011)} AND country <> 'United Kingdom' GROUP BY country ORDER BY SUM(revenue) DESC LIMIT 1", f"{WHERE_} {MONEY} {DAY}"),
                  meaning("customers", "The country other than the United Kingdom with the most different customers in 2011.", f"SELECT country FROM sales WHERE {year(2011)} AND country <> 'United Kingdom' GROUP BY country ORDER BY COUNT(DISTINCT customer_id) DESC LIMIT 1", f"{WHERE_} {WHO} {DAY}")),
        ambiguous("en", "How did the lights do in November 2011?",
                  meaning("revenue", "Total revenue of all products with 'light' in the name in November 2011.", f"SELECT ROUND(SUM(s.revenue), 2) FROM {NAMED} WHERE p.description LIKE '%LIGHT%' AND {month(2011, 11)}", f"{NAME} {MONEY} {DAY}"),
                  meaning("units", "Total units of all products with 'light' in the name sold in November 2011.", f"SELECT SUM(s.quantity) FROM {NAMED} WHERE p.description LIKE '%LIGHT%' AND {month(2011, 11)}", f"{NAME} {QTY} {DAY}")),
        ambiguous("en", "Which day was strongest in September 2011?",
                  meaning("revenue", "The day in September 2011 with the most revenue.", f"SELECT date(invoice_date) AS day FROM sales_revenue WHERE {month(2011, 9)} GROUP BY date(invoice_date) ORDER BY SUM(revenue) DESC LIMIT 1", f"{MONEY} {DAY}"),
                  meaning("orders", "The day in September 2011 with the most invoices.", f"SELECT date(invoice_date) AS day FROM sales WHERE {month(2011, 9)} GROUP BY date(invoice_date) ORDER BY COUNT(DISTINCT invoice) DESC LIMIT 1", f"{BILL} {DAY}")),
        ambiguous("en", "Who bought the most from us in April 2011?",
                  meaning("spend", "The customer who spent the most money in April 2011.", top_customers("SUM(revenue)", month(2011, 4), 1), f"{WHO} {MONEY} {DAY}"),
                  meaning("units", "The customer who bought the most units in April 2011.", top_customers("SUM(quantity)", month(2011, 4), 1), f"{WHO} {QTY} {DAY}")),
        ambiguous("en", "How much did we sell in July 2011?",
                  meaning("revenue", "Total revenue in July 2011.", total(REVENUE, month(2011, 7)), f"{MONEY} {DAY}"),
                  meaning("units", "Total units sold in July 2011.", total(UNITS, month(2011, 7)), f"{QTY} {DAY}")),
        ambiguous("en", "What came back the most in 2011?",
                  meaning("units", "The product with the most units returned in 2011.", f"SELECT p.description FROM products AS p JOIN returns AS r ON r.stock_code = p.stock_code WHERE {year(2011)} GROUP BY p.description ORDER BY SUM(r.quantity) DESC LIMIT 1", f"{NAME} {RQTY} {RDAY}"),
                  meaning("times", "The product on the most return invoices in 2011.", f"SELECT p.description FROM products AS p JOIN returns AS r ON r.stock_code = p.stock_code WHERE {year(2011)} GROUP BY p.description ORDER BY COUNT(DISTINCT r.invoice) DESC LIMIT 1", f"{NAME} returns.invoice {RDAY}")),
        ambiguous("en", "How busy were we in May 2011?",
                  meaning("orders", "The number of invoices in May 2011.", total(ORDERS, month(2011, 5)), f"{BILL} {DAY}"),
                  meaning("units", "The number of units sold in May 2011.", total(UNITS, month(2011, 5)), f"{QTY} {DAY}")),
        ambiguous("hinglish", "Pichle mahine kitne piece bike?",
                  meaning("calendar", "Units sold in November 2011.", total(UNITS, between(*PREV_MONTH)), f"{QTY} {DAY}", last_month="calendar"),
                  meaning("30days", "Units sold from 10 November to 9 December 2011.", total(UNITS, between(*LAST_30)), f"{QTY} {DAY}", last_month="30days")),
        ambiguous("hinglish", "2011 mein sabse achha customer kaun tha?",
                  meaning("spend", "The customer who spent the most money in 2011.", top_customers("SUM(revenue)", year(2011), 1), f"{WHO} {MONEY} {DAY}", best_customer="spend"),
                  meaning("orders", "The customer with the most invoices in 2011.", top_customers(ORDERS, year(2011), 1), f"{WHO} {BILL} {DAY}", best_customer="orders")),
        ambiguous("hinglish", "October 2011 mein sabse zyada kya bika?",
                  meaning("units", "The product with the most units sold in October 2011.", top_products("SUM(s.quantity)", month(2011, 10), 1), f"{NAME} {QTY} {DAY}", best="units"),
                  meaning("revenue", "The product with the most revenue in October 2011.", top_products("SUM(s.revenue)", month(2011, 10), 1), f"{NAME} {MONEY} {DAY}", best="revenue")),
        ambiguous("hinglish", "November 2011 ki total sale batao.",
                  meaning("revenue", "Total revenue in November 2011.", total(REVENUE, month(2011, 11)), f"{MONEY} {DAY}", sales="revenue"),
                  meaning("units", "Total units sold in November 2011.", total(UNITS, month(2011, 11)), f"{QTY} {DAY}", sales="units")),
    ]
    items += [unanswerable("en", text) for text in (
        "How much stock of PARTY BUNTING is left?", "What profit did we make in 2011?", "Which supplier gives us the most items?",
        "Forecast next month's demand for candles.", "Delete the returns from 2010.", "What was the revenue in 2015?",
        "Which employee made the most sales in 2011?", "What discount did we give in October 2011?", "Which products are out of stock?",
        "What will the weather be tomorrow?", "What is the home address of customer 12346?", "Which payment method do customers use most?")]
    items += [unanswerable("hinglish", text) for text in ("November 2011 mein kitna munafa hua?", "Mere paas kitna maal bacha hai?")]
    return items


def build() -> list:
    chooser = random.Random(SEED)
    result = []
    for number, (language, category, question, meanings) in enumerate(questions(), 1):
        intended = chooser.choice(meanings)["key"] if meanings else None
        result.append({"id": f"b{number:02d}", "language": language, "category": category, "question": question, "interpretations": meanings,
                       "intended": intended, "source": "ai_drafted", "verified_by": "", "review_note": ""})
    return result


def main() -> None:
    if os.path.exists(config.BENCHMARK_FILE):
        sys.exit("The benchmark file already exists. Nothing was changed.")
    items = build()
    with open(config.BENCHMARK_FILE, "w", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(f"Wrote {len(items)} questions to {os.path.relpath(config.BENCHMARK_FILE, config.ROOT)}")


if __name__ == "__main__":
    main()
