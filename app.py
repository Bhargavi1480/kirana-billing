import re
import sqlite3
import subprocess
import sys
from datetime import datetime
from urllib.parse import quote

import streamlit as st

try:
    from fpdf import FPDF
except ModuleNotFoundError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "fpdf2"])
    from fpdf import FPDF
# ------------------------------------------------------------------
# STORE DETAILS - change these to your shop's details
# ------------------------------------------------------------------
STORE_NAME = "Ganesh kirana Genaral Store"
STORE_ADDRESS = "Devarakonda, Telangana - 508248"
STORE_PHONE = "9010098152"
STORE_GSTIN = ""  # optional, leave empty if not registered
FOOTER_NOTE = "Thank you! Visit again."

# Fixed category list (users can only pick from these)
CATEGORIES = [
    "Grocery", "Snacks", "Beverages", "Dairy", "Oil & Ghee",
    "Spices", "Personal Care", "Household", "Stationery", "Other",
]

st.set_page_config(page_title=STORE_NAME, page_icon="🛒")

# ------------------------------------------------------------------
# DATABASE
# ------------------------------------------------------------------
conn = sqlite3.connect("kirana.db", check_same_thread=False)
c = conn.cursor()
c.executescript("""
CREATE TABLE IF NOT EXISTS products(
  product_id INTEGER PRIMARY KEY, name TEXT, category TEXT, price REAL, stock INTEGER);
CREATE TABLE IF NOT EXISTS customers(
  customer_id INTEGER PRIMARY KEY, name TEXT, mobile TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS bills(
  bill_id INTEGER PRIMARY KEY, customer_id INTEGER, date_time TEXT, total REAL, payment_mode TEXT);
CREATE TABLE IF NOT EXISTS bill_items(
  id INTEGER PRIMARY KEY, bill_id INTEGER, product_id INTEGER, qty INTEGER, price REAL);
""")


# ------------------------------------------------------------------
# VALIDATION HELPERS
# ------------------------------------------------------------------
def valid_mobile(m: str) -> bool:
    """Indian mobile: exactly 10 digits, starting with 6, 7, 8 or 9."""
    return bool(re.fullmatch(r"[6-9]\d{9}", m))


def valid_person_name(n: str) -> bool:
    """Letters and spaces only, 2-40 characters."""
    return bool(re.fullmatch(r"[A-Za-z ]{2,40}", n))


def valid_product_name(n: str) -> bool:
    """Letters, numbers, spaces and . & - ( ) only, 2-40 characters."""
    return bool(re.fullmatch(r"[A-Za-z0-9 .&\-()]{2,40}", n))


# ------------------------------------------------------------------
# BILL BUILDERS
# ------------------------------------------------------------------
def whatsapp_text(bill_id, dt, cname, items, total, pay):
    line = "-" * 28
    parts = [f"*{STORE_NAME.upper()}*", STORE_ADDRESS, f"Ph: {STORE_PHONE}"]
    if STORE_GSTIN:
        parts.append(f"GSTIN: {STORE_GSTIN}")
    parts += [
        line,
        f"Bill No: {bill_id}",
        f"Date: {dt}",
        f"Customer: {cname}",
        line,
    ]
    for i, (name, qty, rate) in enumerate(items, 1):
        parts.append(f"{i}. {name}\n    {qty} x ₹{rate:.2f} = ₹{qty * rate:.2f}")
    parts += [
        line,
        f"*TOTAL: ₹{total:.2f}*",
        f"Payment: {pay}",
        line,
        FOOTER_NOTE,
    ]
    return "\n".join(parts)


def make_pdf(bill_id, dt, cname, mobile, items, total, pay) -> bytes:
    pdf = FPDF(format="A5")
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    nl = {"new_x": "LMARGIN", "new_y": "NEXT"}

    # Header
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 9, STORE_NAME, align="C", **nl)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, STORE_ADDRESS, align="C", **nl)
    pdf.cell(0, 5, f"Phone: {STORE_PHONE}", align="C", **nl)
    if STORE_GSTIN:
        pdf.cell(0, 5, f"GSTIN: {STORE_GSTIN}", align="C", **nl)
    pdf.ln(2)
    pdf.line(10, pdf.get_y(), 138, pdf.get_y())
    pdf.ln(3)

    # Bill info
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(64, 6, f"Bill No: {bill_id}")
    pdf.cell(64, 6, f"Date: {dt}", align="R", **nl)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(64, 6, f"Customer: {cname}")
    pdf.cell(64, 6, f"Mobile: {mobile}", align="R", **nl)
    pdf.ln(2)

    # Table header
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(230, 230, 230)
    for w, t, a in [(10, "#", "C"), (58, "Item", "L"), (15, "Qty", "C"),
                    (20, "Rate", "R"), (25, "Amount", "R")]:
        pdf.cell(w, 7, t, border=1, align=a, fill=True)
    pdf.ln()

    # Table rows
    pdf.set_font("Helvetica", "", 10)
    for i, (name, qty, rate) in enumerate(items, 1):
        pdf.cell(10, 7, str(i), border=1, align="C")
        pdf.cell(58, 7, name[:30], border=1)
        pdf.cell(15, 7, str(qty), border=1, align="C")
        pdf.cell(20, 7, f"{rate:.2f}", border=1, align="R")
        pdf.cell(25, 7, f"{qty * rate:.2f}", border=1, align="R")
        pdf.ln()

    # Total
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(103, 8, "TOTAL (Rs.)", border=1, align="R")
    pdf.cell(25, 8, f"{total:.2f}", border=1, align="R", **nl)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 7, f"Payment Mode: {pay}", **nl)

    # Footer
    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 10)
    pdf.cell(0, 6, FOOTER_NOTE, align="C", **nl)
    return bytes(pdf.output())


# ------------------------------------------------------------------
# UI
# ------------------------------------------------------------------
st.markdown(f"<h2 style='text-align:center;margin-bottom:0'>🛒 {STORE_NAME}</h2>",
            unsafe_allow_html=True)
st.markdown(f"<p style='text-align:center;color:gray'>{STORE_ADDRESS} | Ph: {STORE_PHONE}</p>",
            unsafe_allow_html=True)

if "cart" not in st.session_state:
    st.session_state.cart = []  # each: [product_id, name, qty, price, stock]
if "last_bill" not in st.session_state:
    st.session_state.last_bill = None

tab_bill, tab_products = st.tabs(["🧾 New Bill", "📦 Products"])

# ------------------------- PRODUCTS TAB -------------------------
with tab_products:
    st.subheader("Add Product")
    pn = st.text_input("Product name", max_chars=40, key="pn")
    cat = st.selectbox("Category", CATEGORIES, key="cat")
    pr = st.number_input("Price (₹)", min_value=0.5, value=1.0, step=0.5, key="pr")
    stk = st.number_input("Stock (units)", min_value=0, value=0, step=1, key="stk")

    if st.button("Save product"):
        pn_clean = " ".join(pn.split())
        exists = c.execute("SELECT 1 FROM products WHERE LOWER(name)=LOWER(?)",
                           (pn_clean,)).fetchone()
        if not valid_product_name(pn_clean):
            st.error("Product name must be 2-40 characters: letters, numbers, spaces and . & - ( ) only.")
        elif exists:
            st.error("This product already exists.")
        else:
            c.execute("INSERT INTO products(name, category, price, stock) VALUES(?,?,?,?)",
                      (pn_clean.title(), cat, float(pr), int(stk)))
            conn.commit()
            st.success(f"Saved: {pn_clean.title()}")

    st.subheader("Current Products")
    rows = c.execute("SELECT name, category, price, stock FROM products ORDER BY name").fetchall()
    if rows:
        st.dataframe(
            [{"Product": r[0], "Category": r[1], "Price (₹)": r[2], "Stock": r[3]} for r in rows],
            use_container_width=True,
        )
    else:
        st.info("No products yet. Add your first product above.")

# --------------------------- BILL TAB ---------------------------
with tab_bill:
    cname_in = st.text_input("Customer name (optional)", max_chars=40)
    mobile = st.text_input("Customer mobile (10 digits)", max_chars=10)
    if mobile and not valid_mobile(mobile):
        st.warning("Enter a valid 10-digit mobile number starting with 6, 7, 8 or 9.")

    products = c.execute(
        "SELECT product_id, name, price, stock FROM products WHERE stock > 0 ORDER BY name"
    ).fetchall()

    if not products:
        st.warning("No products in stock. Add products in the 'Products' tab.")
    else:
        choice = st.selectbox(
            "Product", products,
            format_func=lambda p: f"{p[1]} - ₹{p[2]:.2f} (stock: {p[3]})",
        )
        in_cart = sum(i[2] for i in st.session_state.cart if i[0] == choice[0])
        available = choice[3] - in_cart
        if available <= 0:
            st.info("All available stock of this item is already in the bill.")
        else:
            qty = st.number_input("Quantity", min_value=1, max_value=int(available),
                                  value=1, step=1)
            if st.button("Add to bill"):
                for item in st.session_state.cart:
                    if item[0] == choice[0]:
                        item[2] += int(qty)
                        break
                else:
                    st.session_state.cart.append(
                        [choice[0], choice[1], int(qty), choice[2], choice[3]])
                st.rerun()

    # Cart
    total = 0.0
    if st.session_state.cart:
        st.markdown("**Items in this bill**")
        for idx, (pid, pname, q, price, _) in enumerate(st.session_state.cart):
            col1, col2 = st.columns([5, 1])
            col1.write(f"{pname} × {q} = ₹{q * price:.2f}")
            if col2.button("❌", key=f"rm{idx}"):
                st.session_state.cart.pop(idx)
                st.rerun()
            total += q * price
        st.subheader(f"Total: ₹{total:.2f}")

    pay = st.radio("Payment", ["Cash", "UPI", "Udhar"], horizontal=True)

    if st.button("Generate Bill", type="primary"):
        cname = " ".join(cname_in.split()).title() if cname_in.strip() else "Customer"
        if not st.session_state.cart:
            st.error("Add at least one product to the bill.")
        elif not valid_mobile(mobile):
            st.error("Enter a valid 10-digit mobile number (starts with 6-9).")
        elif cname_in.strip() and not valid_person_name(" ".join(cname_in.split())):
            st.error("Customer name should contain only letters and spaces.")
        else:
            c.execute("INSERT OR IGNORE INTO customers(name, mobile) VALUES(?,?)", (cname, mobile))
            cid = c.execute("SELECT customer_id FROM customers WHERE mobile=?",
                            (mobile,)).fetchone()[0]
            dt = datetime.now().strftime("%d-%m-%Y %H:%M")
            c.execute("INSERT INTO bills(customer_id, date_time, total, payment_mode) VALUES(?,?,?,?)",
                      (cid, datetime.now().isoformat(sep=" ", timespec="seconds"), total, pay))
            bill_id = c.lastrowid
            items = []
            for pid, pname, q, price, _ in st.session_state.cart:
                c.execute("INSERT INTO bill_items(bill_id, product_id, qty, price) VALUES(?,?,?,?)",
                          (bill_id, pid, q, price))
                c.execute("UPDATE products SET stock = stock - ? WHERE product_id=?", (q, pid))
                items.append((pname, q, price))
            conn.commit()

            msg = whatsapp_text(bill_id, dt, cname, items, total, pay)
            st.session_state.last_bill = {
                "id": bill_id,
                "link": f"https://wa.me/91{mobile}?text={quote(msg)}",
                "pdf": make_pdf(bill_id, dt, cname, mobile, items, total, pay),
            }
            st.session_state.cart = []
            st.rerun()

    # Show the last generated bill (stays visible after download click)
    if st.session_state.last_bill:
        lb = st.session_state.last_bill
        st.success(f"Bill #{lb['id']} saved!")
        st.link_button("📲 Send bill on WhatsApp", lb["link"])
        st.download_button("📄 Download PDF bill", lb["pdf"],
                           file_name=f"bill_{lb['id']}.pdf", mime="application/pdf")
