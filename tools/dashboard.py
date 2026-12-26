"""Dashboard "Bankverbund" als Code.

Widgets bauen auf der defaultConfig des jeweiligen System-Widgettyps auf (aus ThingsBoard
gelesen), damit sie zur installierten Version passen.
"""
from __future__ import annotations

import copy
import json
import uuid

TITEL = "Bankverbund"

ONLINE_ZELLE = ("return value === true || value === 'true' ? "
                "'<span style=\"color:#2e7d32;font-weight:600\">online</span>' : "
                "'<span style=\"color:#c62828;font-weight:600\">OFFLINE</span>';")
JA_NEIN_ALARM = ("return value === true || value === 'true' ? "
                 "'<span style=\"color:#c62828;font-weight:600\">ALARM</span>' : '–';")
AUF_ZU = "return value === true || value === 'true' ? 'auf' : 'zu';"


def _key(name, typ, label, zelle=None, color="#2196f3"):
    k = {"name": name, "type": typ, "label": label, "color": color, "settings": {},
         "_hash": uuid.uuid4().int % 10**8 / 10**8}
    if zelle:
        k["settings"] = {"useCellContentFunction": True, "cellContentFunction": zelle,
                         "useCellStyleFunction": False, "cellStyleFunction": ""}
    return k


def _typ(tb, fqn):
    w = tb.get("/api/widgetType", params={"fqn": "system." + fqn})
    d = w["descriptor"]
    return d["type"], json.loads(d["defaultConfig"])


def ensure(tb, devices: dict, zentrale: dict) -> dict:
    aliases, widgets, layout = {}, {}, {}

    def alias(name, flt):
        aid = str(uuid.uuid5(uuid.NAMESPACE_DNS, "bank-alias-" + name))
        aliases[aid] = {"id": aid, "alias": name, "filter": flt}
        return aid

    a_filialen = alias("Filialen", {"type": "deviceType", "resolveMultiple": True,
                                    "deviceTypes": ["Bank"], "deviceNameFilter": ""})
    a_bank = {n: alias(f"Filiale {n[-1]}", {"type": "singleEntity", "resolveMultiple": False,
                                            "singleEntity": devices[n]["id"]})
              for n in ("bank1", "bank2", "bank3")}
    a_zentrale = alias("Zentrale", {"type": "singleEntity", "resolveMultiple": False,
                                    "singleEntity": zentrale["id"]})

    def widget(fqn, titel, row, col, sx, sy, anpassen):
        typ, cfg = _typ(tb, fqn)
        cfg = copy.deepcopy(cfg)
        cfg["title"] = titel
        cfg["showTitle"] = True
        anpassen(cfg)
        wid = str(uuid.uuid5(uuid.NAMESPACE_DNS, "bank-widget-" + titel))
        widgets[wid] = {"id": wid, "typeFullFqn": "system." + fqn, "type": typ,
                        "sizeX": sx, "sizeY": sy, "row": row, "col": col, "config": cfg}
        layout[wid] = {"sizeX": sx, "sizeY": sy, "row": row, "col": col}

    # --- Übersicht je Filiale ---
    def tabelle(cfg):
        cfg["settings"]["entitiesTitle"] = "Filialen"
        cfg["settings"]["displayEntityName"] = True
        cfg["settings"]["entityNameColumnTitle"] = "Filiale"
        cfg["settings"]["displayEntityLabel"] = True
        cfg["settings"]["entityLabelColumnTitle"] = "Name"
        cfg["settings"]["defaultSortOrder"] = "entityName"
        cfg["datasources"] = [{"type": "entity", "name": None, "entityAliasId": a_filialen,
                               "filterId": None, "dataKeys": [
                                   _key("active", "attribute", "Status", ONLINE_ZELLE),
                                   _key("geld", "timeseries", "Geld %"),
                                   _key("stufeText", "timeseries", "Sicherheitsstufe"),
                                   _key("gas", "timeseries", "Gas", JA_NEIN_ALARM),
                                   _key("einbruch", "timeseries", "Einbruch", JA_NEIN_ALARM),
                                   _key("ueberfall", "timeseries", "Überfall", JA_NEIN_ALARM),
                                   _key("tuerAuf", "timeseries", "Tür", AUF_ZU),
                                   _key("fensterAuf", "timeseries", "Fenster", AUF_ZU),
                                   _key("luefter", "timeseries", "Lüfter"),
                                   _key("allesVoll", "timeseries", "Alle voll"),
                                   _key("quelle", "timeseries", "Quelle"),
                               ]}]
    widget("cards.entities_table", "Filialen", 0, 0, 24, 5, tabelle)

    # --- Alarme ---
    def alarme(status, titel):
        def f(cfg):
            cfg["alarmSource"]["type"] = "entity"
            cfg["alarmSource"]["entityAliasId"] = a_filialen
            cfg["alarmSource"]["name"] = None
            cfg["alarmSearchStatus"] = status
            cfg["alarmStatusList"] = ["ACTIVE"] if status == "ACTIVE" else []
            cfg["settings"]["alarmsTitle"] = titel
            cfg["timewindow"] = {"realtime": {"realtimeType": 0, "timewindowMs": 7 * 86400000},
                                 "selectedTab": 0}
            cfg["useDashboardTimewindow"] = False
            for k in cfg["alarmSource"]["dataKeys"]:
                k["label"] = {"createdTime": "Zeit", "originatorDisplayName": "Filiale",
                              "type": "Alarmart", "severity": "Stufe", "status": "Status",
                              "assignee": "Zugewiesen"}.get(k["name"], k["label"])
        return f
    widget("alarm_widgets.alarms_table", "Aktive Alarme", 5, 0, 12, 6, alarme("ACTIVE", "Aktive Alarme"))
    widget("alarm_widgets.alarms_table", "Alarmverlauf (7 Tage)", 5, 12, 12, 6,
           alarme("ANY", "Alarmverlauf"))

    # --- Bedienung je Filiale: Geldstand und Ersatzfreigabe ---
    for i, n in enumerate(("bank1", "bank2", "bank3")):
        nr = n[-1]

        def geld(cfg, aid=a_bank[n]):
            cfg["datasources"] = [{"type": "entity", "entityAliasId": aid, "filterId": None,
                                   "dataKeys": [_key("geld", "attribute", "Geldstand %")]}]
        widget("input_widgets.update_shared_integer_attribute", f"Geldstand Filiale {nr} (%)",
               11, i * 8, 8, 3, geld)

        def freigabe(cfg, aid=a_bank[n]):
            cfg["datasources"] = [{"type": "entity", "entityAliasId": aid, "filterId": None,
                                   "dataKeys": [_key("freigabe", "attribute", "Ersatzfreigabe")]}]
        widget("input_widgets.update_shared_boolean_attribute",
               f"Ersatzfreigabe Überfall Filiale {nr}", 14, i * 8, 8, 3, freigabe)

    def alle(cfg):
        cfg["datasources"] = [{"type": "entity", "entityAliasId": a_zentrale, "filterId": None,
                               "dataKeys": [_key("alleHoechste", "attribute",
                                                 "Alle Filialen auf höchste Stufe")]}]
    widget("input_widgets.update_server_boolean_attribute", "Zentrale: alle auf höchste Stufe",
           17, 0, 12, 3, alle)

    def hilfe(cfg):
        cfg["settings"]["cardHtml"] = (
            "<div style='padding:8px;font-size:13px;line-height:1.4'>"
            "<b>Bedienung</b><br>Geldstand: Wert eingeben und bestätigen, die Filiale übernimmt ihn sofort."
            "<br>Ersatzfreigabe: nur wirksam, wenn bei einem Überfall eine der anderen Filialen "
            "<b>offline</b> ist. Die verbleibende Filiale muss trotzdem mit ihrer Karte bestätigen. "
            "Wird nach Ende des Überfalls automatisch zurückgesetzt.<br>"
            "Offline: nach 15 s ohne Lebenszeichen.</div>")
    widget("cards.html_card", "Hinweise", 17, 12, 12, 3, hilfe)

    conf = {
        "description": "Zentrale des Bankverbunds (3 Filialen)",
        "widgets": widgets,
        "entityAliases": aliases,
        "filters": {},
        "states": {"default": {"name": TITEL, "root": True, "layouts": {"main": {
            "widgets": layout,
            "gridSettings": {"backgroundColor": "#eeeeee", "columns": 24, "margin": 10,
                             "outerMargin": True, "backgroundSizeMode": "100%"}}}}},
        "timewindow": {"displayValue": "", "selectedTab": 0,
                       "realtime": {"realtimeType": 1, "interval": 1000, "timewindowMs": 60000}},
        "settings": {"stateControllerId": "entity", "showTitle": True, "showDashboardsSelect": True,
                     "showEntitiesSelect": True, "showDashboardTimewindow": True,
                     "showDashboardExport": True, "toolbarAlwaysOpen": True},
    }
    d = tb.find_in_page("/api/tenant/dashboards", TITEL, key="title")
    body = tb.get(f"/api/dashboard/{d['id']['id']}") if d else {"title": TITEL}
    body["configuration"] = conf
    return tb.post("/api/dashboard", json=body)
