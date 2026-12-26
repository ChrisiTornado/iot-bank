"""Rule Chain "Bankverbund" als Code (TBEL-Skripte).

Wichtig: "save attributes" nimmt metadata.scope vor der Node-Einstellung (Activity-Events
bringen SERVER_SCOPE mit). Darum setzt jedes Verteil-Skript metadata.scope = SHARED_SCOPE.

Datenfluss:
  Telemetrie von bankN  -> speichern (Zeitreihe)
                        -> Verteilung: Shared Attribute bN = {Zustand} auf bank1..3
                        -> Alarme Gasangriff / Einbruch / Überfall anlegen oder aufheben
                        -> nach Ende eines Überfalls: freigabe=false am eigenen Gerät
  Inactivity/Activity   -> Shared Attribute onN = false/true auf bank1..3, Alarm "Ausfall"
  Attribut alleHoechste am Asset "Zentrale" geändert -> Shared Attribute alleHoechste auf bank1..3
"""
from __future__ import annotations

NAME = "Bankverbund"
P = "org.thingsboard.rule.engine."

FANOUT_TBEL = """
var n = metadata.deviceName.replace('bank', '');
var keys = ['geld', 'gas', 'einbruch', 'ueberfall', 'ueberfallId', 'ack1', 'ack2', 'ack3'];
var s = {};
for (var i = 0; i < keys.length; i++) {
    var k = keys[i];
    if (msg[k] != null) { s[k] = msg[k]; }
}
var out = {};
out['b' + n] = s;
metadata.scope = 'SHARED_SCOPE';
return {msg: out, metadata: metadata, msgType: 'POST_ATTRIBUTES_REQUEST'};
"""

IS_STATE_TBEL = "return msg.ueberfallId != null && metadata.deviceName != null;"

ALARM_SWITCH_TBEL = """
var g = 'gas_aus';
if (msg.gas == true) { g = 'gas_an'; }
var e = 'einbruch_aus';
if (msg.einbruch == true) { e = 'einbruch_an'; }
var u = 'ueberfall_aus';
if (msg.ueberfall == true) { u = 'ueberfall_an'; }
var r = [];
r.add(g);
r.add(e);
r.add(u);
return r;
"""

ONLINE_TBEL = """
var n = metadata.deviceName.replace('bank', '');
var out = {};
out['on' + n] = (msgType == 'ACTIVITY_EVENT');
metadata.scope = 'SHARED_SCOPE';
return {msg: out, metadata: metadata, msgType: 'POST_ATTRIBUTES_REQUEST'};
"""

RELEASE_RESET_TBEL = """
metadata.scope = 'SHARED_SCOPE';
return {msg: {freigabe: false}, metadata: metadata, msgType: 'POST_ATTRIBUTES_REQUEST'};
"""

IS_ALLMAX_TBEL = "return msg.alleHoechste != null;"

ALLMAX_TBEL = """
metadata.scope = 'SHARED_SCOPE';
return {msg: {alleHoechste: msg.alleHoechste == true}, metadata: metadata,
        msgType: 'POST_ATTRIBUTES_REQUEST'};
"""

DETAILS_TBEL = """
var details = {filiale: metadata.deviceName};
if (msg.ueberfallId != null) { details.ueberfallId = msg.ueberfallId; }
return details;
"""

CLEAR_DETAILS_TBEL = """
var details = {};
if (metadata.prevAlarmDetails != null) {
    details = JSON.parse(metadata.prevAlarmDetails);
    metadata.remove('prevAlarmDetails');
}
details.beendet = true;
return details;
"""


def _script(name, tbel):
    return (name, P + "transform.TbTransformMsgNode",
            {"scriptLang": "TBEL", "jsScript": "", "tbelScript": tbel})


def _filter(name, tbel):
    return (name, P + "filter.TbJsFilterNode",
            {"scriptLang": "TBEL", "jsScript": "", "tbelScript": tbel})


def _origin(bank):
    return (f"Zu {bank}", P + "transform.TbChangeOriginatorNode",
            {"originatorSource": "ENTITY", "entityType": "DEVICE", "entityNamePattern": bank,
             "relationsQuery": {"direction": "FROM", "maxLevel": 1, "filters": [],
                                "fetchLastLevelOnly": False}})


def _create(alarm_type, severity):
    return (f"Alarm {alarm_type}", P + "action.TbCreateAlarmNode",
            {"alarmType": alarm_type, "severity": severity, "scriptLang": "TBEL",
             "alarmDetailsBuildJs": "", "alarmDetailsBuildTbel": DETAILS_TBEL,
             "propagate": False, "propagateToOwner": False, "propagateToTenant": False,
             "useMessageAlarmData": False, "overwriteAlarmDetails": True,
             "dynamicSeverity": False, "relationTypes": []})


def _clear(alarm_type):
    return (f"Ende {alarm_type}", P + "action.TbClearAlarmNode",
            {"alarmType": alarm_type, "scriptLang": "TBEL", "alarmDetailsBuildJs": "",
             "alarmDetailsBuildTbel": CLEAR_DETAILS_TBEL})


def _save_attr(name, scope, notify):
    return (name, P + "telemetry.TbMsgAttributesNode",
            {"processingSettings": {"type": "ON_EVERY_MESSAGE"}, "scope": scope,
             "notifyDevice": notify, "sendAttributesUpdatedNotification": False,
             "updateAttributesOnlyOnValueChange": True})


# Knotenliste (Index = Position)
NODES = [
    ("Nachrichtentyp", P + "filter.TbMsgTypeSwitchNode", {"version": 0}),           # 0
    ("Zeitreihe speichern", P + "telemetry.TbMsgTimeseriesNode",
     {"defaultTTL": 0, "useServerTs": False, "processingSettings": {"type": "ON_EVERY_MESSAGE"}}),  # 1
    _save_attr("Client-Attribute speichern", "CLIENT_SCOPE", False),               # 2
    _filter("Ist Zustandsmeldung?", IS_STATE_TBEL),                                # 3
    _script("Zustand verteilen", FANOUT_TBEL),                                     # 4
    _origin("bank1"),                                                              # 5
    _origin("bank2"),                                                              # 6
    _origin("bank3"),                                                              # 7
    _save_attr("Shared speichern + an Gerät", "SHARED_SCOPE", True),               # 8
    ("Alarmart", P + "filter.TbJsSwitchNode",
     {"scriptLang": "TBEL", "jsScript": "", "tbelScript": ALARM_SWITCH_TBEL}),     # 9
    _create("Gasangriff", "MAJOR"),                                                # 10
    _clear("Gasangriff"),                                                          # 11
    _create("Einbruch", "MAJOR"),                                                  # 12
    _clear("Einbruch"),                                                            # 13
    _create("Überfall", "CRITICAL"),                                               # 14
    _clear("Überfall"),                                                            # 15
    _script("Freigabe zurücksetzen", RELEASE_RESET_TBEL),                          # 16
    _script("Online-Status verteilen", ONLINE_TBEL),                               # 17
    _create("Ausfall", "WARNING"),                                                 # 18
    _clear("Ausfall"),                                                             # 19
    _filter("alleHoechste geändert?", IS_ALLMAX_TBEL),                             # 20
    _script("alleHoechste verteilen", ALLMAX_TBEL),                                # 21
]

CONNECTIONS = [
    (0, 1, "Post telemetry"),
    (0, 2, "Post attributes"),
    (0, 3, "Post telemetry"),
    (3, 4, "True"),
    (4, 5, "Success"), (4, 6, "Success"), (4, 7, "Success"),
    (5, 8, "Success"), (6, 8, "Success"), (7, 8, "Success"),
    (3, 9, "True"),
    (9, 10, "gas_an"), (9, 11, "gas_aus"),
    (9, 12, "einbruch_an"), (9, 13, "einbruch_aus"),
    (9, 14, "ueberfall_an"), (9, 15, "ueberfall_aus"),
    (9, 16, "ueberfall_aus"),
    (16, 8, "Success"),
    (0, 17, "Activity Event"), (0, 17, "Inactivity Event"),
    (17, 5, "Success"), (17, 6, "Success"), (17, 7, "Success"),
    (0, 18, "Inactivity Event"), (0, 19, "Activity Event"),
    (0, 20, "Attributes Updated"),
    (20, 21, "True"),
    (21, 5, "Success"), (21, 6, "Success"), (21, 7, "Success"),
]


def metadata(rule_chain_id: dict, versions: dict | None = None, debug_until: int = 0) -> dict:
    """debug_until: Zeitstempel (ms) bis zu dem alle Nodes Debug-Events schreiben, 0 = aus."""
    versions = versions or {}
    dbg = ({"failuresEnabled": True, "allEnabled": True, "allEnabledUntil": debug_until}
           if debug_until else {"failuresEnabled": True, "allEnabled": False, "allEnabledUntil": 0})
    nodes = []
    for i, (name, clazz, cfg) in enumerate(NODES):
        nodes.append({
            "name": name, "type": clazz, "debugSettings": dbg,
            "configurationVersion": versions.get(clazz, 0),
            "configuration": cfg,
            "additionalInfo": {"layoutX": 300 + (i % 4) * 280, "layoutY": 150 + (i // 4) * 120},
        })
    return {
        "ruleChainId": rule_chain_id,
        "firstNodeIndex": 0,
        "nodes": nodes,
        "connections": [{"fromIndex": a, "toIndex": b, "type": t} for a, b, t in CONNECTIONS],
        "ruleChainConnections": None,
    }
