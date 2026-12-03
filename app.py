import re
from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(page_title="BankBot Assistant", page_icon="🏦")
folder = Path(__file__).parent


# Other header spellings that are accepted for each column
COLUMNS = {
    "customers.csv": {
        "CustomerID": ["customerid", "custid", "id"],
        "Name": ["name", "customername"],
        "Phone": ["phone", "phonenumber", "mobile"],
        "AccountType": ["accounttype", "account"],
        "City": ["city", "location"],
    },
    "employees.csv": {
        "EmployeeID": ["employeeid", "empid", "officerid", "id"],
        "Officer": ["officer", "officername", "employeename", "name"],
        "Department": ["department", "dept"],
        "Day": ["day", "date", "availableday", "availabledate"],
        "Time": ["time", "timeslot", "slot", "availabletime"],
        "Available": ["available", "availability", "isavailable"],
    },
}


def load(name):
    path = folder / name
    if not path.exists():
        st.error(f"{name} not found in {folder}")
        st.stop()
    df = pd.read_csv(path, dtype=str, skipinitialspace=True,
                     encoding="utf-8-sig", encoding_errors="replace").fillna("")
    found = list(df.columns)
    clean = {re.sub(r"[^a-z]", "", c.lower()): c for c in found}
    rename = {}
    for standard, options in COLUMNS[name].items():
        for option in options:
            if option in clean:
                rename[clean[option]] = standard
                break
    df = df.rename(columns=rename).apply(lambda col: col.str.strip())

    id_col = "CustomerID" if name == "customers.csv" else "EmployeeID"
    if id_col not in df.columns:
        df.insert(0, id_col, [f"{id_col[0]}{n:03d}" for n in range(1, len(df) + 1)])
    needed = ["Name"] if name == "customers.csv" else ["Officer", "Department", "Day", "Time"]
    missing = [c for c in needed if c not in df.columns]
    if missing:
        st.error(f"{name} is missing columns: {', '.join(missing)}")
        st.write("Headers found in your file:", found)
        st.stop()
    for c in ["Phone", "AccountType", "City"] if name == "customers.csv" else []:
        if c not in df.columns:
            df[c] = ""
    return df


customers = load("customers.csv")
employees = load("employees.csv")

if "Available" in employees.columns:
    available = employees[employees["Available"].str.lower() == "yes"]
else:
    available = employees

if "booked" not in st.session_state:
    st.session_state.booked = {}  # EmployeeID -> confirmation text
if "messages" not in st.session_state:
    st.session_state.messages = [{
        "role": "assistant",
        "content": "Hello! Ask me to **look up a customer** (by name, ID, or account), "
                   "**list available officers**, or **book an appointment** on a specific day.",
    }]


def slot_text(r):
    return f"{r['Officer']} — {r['Department']} ({r['Day']}, {r['Time']})"


def free_slots():
    return available[~available["EmployeeID"].isin(list(st.session_state.booked))]


def book(officer, customer):
    msg = (f"Booked {slot_text(officer)} for "
           f"{customer['Name']} ({customer['CustomerID']}).")
    st.session_state.booked[officer["EmployeeID"]] = msg
    st.session_state.last = msg


def has(text, value):
    """True if value appears in text as a whole word or phrase."""
    return bool(value) and re.search(rf"(?<!\w){re.escape(value.lower())}(?!\w)", text) is not None


def find_customers(text):
    found = []
    for i, r in customers.iterrows():
        first = r["Name"].split()[0] if r["Name"] else ""
        if any(has(text, v) for v in (r["CustomerID"], r["Name"], first, r["Phone"])):
            found.append(i)
    if not found:
        for i, r in customers.iterrows():
            if has(text, r["AccountType"]) or has(text, r["City"]):
                found.append(i)
    return customers.loc[found]


def officer_list(df):
    return "\n".join(f"- {slot_text(r)}" for _, r in df.iterrows())


def reply(prompt):
    text = prompt.lower()
    slots = free_slots()

    days = [d for d in employees["Day"].unique() if has(text, d) or has(text, d[:6])]
    number = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?[ -]?dec", text)
    if number:
        days = [d for d in employees["Day"].unique() if d.startswith(number[1].zfill(2))]
    if days or number:
        slots = slots[slots["Day"].isin(days)]

    named = [i for i, r in slots.iterrows()
             if has(text, r["Officer"]) or has(text, r["Officer"].split()[0])
             or has(text, r["Department"])]
    if named:
        slots = slots.loc[named]

    if re.search(r"\b(book|appointment)", text):
        people = find_customers(text)
        if len(people) != 1:
            return "Please include one customer name or ID, e.g. *book 08-Dec for " \
                   f"{customers.iloc[0]['CustomerID']}*."
        if slots.empty:
            return "No free slot matches that request."
        if not (days or named):
            return "Which day or officer?\n\n" + officer_list(slots)
        book(slots.iloc[0], people.iloc[0])
        return "✅ " + st.session_state.last

    if re.search(r"\b(officers?|available|availability|slots?)\b", text) or named or days:
        if slots.empty:
            return "No officers are available for that request."
        return "**Available officers:**\n\n" + officer_list(slots)

    people = find_customers(text)
    if not people.empty:
        return "\n\n".join(
            "\n".join(f"- **{c}:** {r[c]}" for c in customers.columns)
            for _, r in people.iterrows())

    if re.search(r"\bcustomers?\b", text):
        return "**Customers:**\n\n" + "\n".join(
            f"- {r['CustomerID']}: {r['Name']}" for _, r in customers.iterrows())

    return "Try: *list available officers*, *show C001*, or *book 08-Dec for C001*."


# Chat input is handled first so the sidebar shows the latest bookings
if prompt := st.chat_input("Type your message..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    st.session_state.messages.append({"role": "assistant", "content": reply(prompt)})

with st.sidebar:
    st.header("📅 Appointment Booking")
    slots = free_slots()
    if slots.empty:
        st.info("No free slots.")
    else:
        i = st.selectbox("Select slot", slots.index,
                         format_func=lambda i: slot_text(slots.loc[i]))
        c = st.selectbox("Select customer", customers.index,
                         format_func=lambda c: f"{customers.loc[c, 'Name']} ({customers.loc[c, 'CustomerID']})")
        st.button("Book Appointment", on_click=book,
                  args=(slots.loc[i], customers.loc[c]))
    if "last" in st.session_state:
        st.success(st.session_state.last)

st.title("🏦 BankBot Assistant")
st.write("Look up customer accounts or check officer availability.")

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
