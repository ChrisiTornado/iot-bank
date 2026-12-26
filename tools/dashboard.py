"""Platzhalter, wird im nächsten Schritt gefüllt."""
def ensure(tb, devices, zentrale):
    d = tb.find_in_page("/api/tenant/dashboards", "Bankverbund", key="title")
    return d or tb.post("/api/dashboard", json={"title": "Bankverbund"})
