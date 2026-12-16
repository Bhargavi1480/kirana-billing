import io
import re
import sqlite3
from datetime import datetime
from urllib.parse import quote

import streamlit as st
from PIL import Image, ImageDraw, ImageFont

# ------------------------------------------------------------------
# STORE DETAILS - change these to your shop's details
# ------------------------------------------------------------------
STORE_NAME = "Sri Lakshmi Kirana Store"
STORE_ADDRESS = "Main Road, Hyderabad, Telangana - 500001"
STORE_PHONE = "9876543210"
STORE_GSTIN = ""  # optional, leave empty if not registered
FOOTER_NOTE = "Thank you! Visit again."

# Fixed category list (users can only pick from these)
CATEGORIES = [
    "Grocery", "Snacks", "Beverages", "Dairy", "Oil & Ghee",
    "Spices", "Personal Care", "Household", "Stationery", "Other",
]

st.set_page_config(page_title=STORE_NAME, page_icon="🛒")

# Optional login: active only if APP_PASSWORD is set in Streamlit Secrets
try:
    _APP_PASSWORD = st.secrets["APP_PASSWORD"]
except Exception:
    _APP_PASSWORD = None

if _APP_PASSWORD:
    if "auth" not in st.session_state:
        st.session_state.auth = False
    if not st.session_state.auth:
        st.title(f"🔒 {STORE_NAME}")
        pw = st.text_input("Enter password", type="password")
        if st.button("Login"):
            if pw == _APP_PASSWORD:
                st.session_state.auth = True
                st.rerun()
            else:
                st.error("Wrong password")
        st.stop()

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
    """Draws the bill as an image with Pillow and saves it as a PDF."""
    W, row_h = 800, 40
    H = 540 + row_h * len(items) + (30 if STORE_GSTIN else 0)
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f_title = ImageFont.load_default(size=40)
    f_b = ImageFont.load_default(size=24)
    f = ImageFont.load_default(size=22)
    f_s = ImageFont.load_default(size=20)

    def centered(text, y, font):
        w = d.textlength(text, font=font)
        d.text(((W - w) / 2, y), text, font=font, fill="black")

    def right(text, x, y, font):
        w = d.textlength(text, font=font)
        d.text((x - w, y), text, font=font, fill="black")

    # Header
    y = 30
    centered(STORE_NAME, y, f_title); y += 60
    centered(STORE_ADDRESS, y, f_s); y += 30
    centered(f"Phone: {STORE_PHONE}", y, f_s); y += 30
    if STORE_GSTIN:
        centered(f"GSTIN: {STORE_GSTIN}", y, f_s); y += 30
    y += 10
    d.line([(40, y), (W - 40, y)], fill="black", width=2)
    y += 20

    # Bill info
    d.text((40, y), f"Bill No: {bill_id}", font=f_b, fill="black")
    right(f"Date: {dt}", W - 40, y, f); y += 36
    d.text((40, y), f"Customer: {cname}", font=f, fill="black")
    right(f"Mobile: {mobile}", W - 40, y, f); y += 50

    # Table header
    d.rectangle([40, y, W - 40, y + row_h], fill=(230, 230, 230), outline="black")
    d.text((50, y + 8), "#", font=f_b, fill="black")
    d.text((90, y + 8), "Item", font=f_b, fill="black")
    right("Qty", 500, y + 8, f_b)
    right("Rate", 640, y + 8, f_b)
    right("Amount", W - 50, y + 8, f_b)
    y += row_h

    # Table rows
    for i, (name, qty, rate) in enumerate(items, 1):
        d.rectangle([40, y, W - 40, y + row_h], outline="black")
        d.text((50, y + 8), str(i), font=f, fill="black")
        d.text((90, y + 8), name[:26], font=f, fill="black")
        right(str(qty), 500, y + 8, f)
        right(f"{rate:.2f}", 640, y + 8, f)
        right(f"{qty * rate:.2f}", W - 50, y + 8, f)
        y += row_h

    # Total
    d.rectangle([40, y, W - 40, y + 46], outline="black", width=2)
    d.text((50, y + 10), "TOTAL (Rs.)", font=f_b, fill="black")
    right(f"{total:.2f}", W - 50, y + 10, f_b)
    y += 66
    d.text((40, y), f"Payment Mode: {pay}", font=f, fill="black")
    y += 70
    centered(FOOTER_NOTE, y, f_b)

    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=120.0)
    return buf.getvalue()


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

    st.subheader("Restock / Update Existing Product")
    all_products = c.execute(
        "SELECT product_id, name, price, stock FROM products ORDER BY name").fetchall()
    if all_products:
        info = {p[0]: p for p in all_products}
        sel_id = st.selectbox(
            "Select product", list(info.keys()), key="upd_sel",
            format_func=lambda i: f"{info[i][1]} (price ₹{info[i][2]:.2f}, stock {info[i][3]})",
        )
        _, sel_name, sel_price, sel_stock = info[sel_id]
        # keys include the current stock/price so the boxes reset after an update
        add_stock = st.number_input("Add stock (units received)", min_value=0, value=0,
                                    step=1, key=f"addstk_{sel_id}_{sel_stock}")
        new_price = st.number_input("Price (₹)", min_value=0.5, value=float(sel_price),
                                    step=0.5, key=f"newpr_{sel_id}_{sel_price}")
        if st.button("Update product"):
            c.execute("UPDATE products SET stock = stock + ?, price = ? WHERE product_id=?",
                      (int(add_stock), float(new_price), sel_id))
            conn.commit()
            st.success(f"Updated {sel_name}: stock {sel_stock} → {sel_stock + int(add_stock)}, "
                       f"price ₹{float(new_price):.2f}")
    else:
        st.caption("Add a product first to use this section.")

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
