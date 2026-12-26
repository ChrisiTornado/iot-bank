# Bankverbund: kurze Befehle für den Alltag. "make hilfe" zeigt alles.
SHELL := /bin/bash
PY    := .venv/bin/python
FW    := firmware/bank
PORT  ?= $(shell ls /dev/cu.usbserial-* 2>/dev/null | head -1)
BANKS ?= 1 2
COMPOSE := docker compose -f thingsboard/docker-compose.yml

.PHONY: hilfe setup venv tb-start tb-stopp tb-setup secrets native kompilieren flashen monitor sim test

hilfe:
	@echo "make setup        venv + ThingsBoard + Provisionierung + secrets.h (einmalig)"
	@echo "make tb-start     ThingsBoard starten (installiert beim ersten Mal die Datenbank)"
	@echo "make tb-stopp     ThingsBoard stoppen (Daten bleiben erhalten)"
	@echo "make tb-setup     Geräte, Rule Chain, Dashboard anlegen/aktualisieren"
	@echo "make secrets      Tokens + Mac-IP aus .env nach firmware/bank/secrets.h"
	@echo "make kompilieren  Firmware bauen"
	@echo "make flashen      Firmware auf das Haus laden (PORT=$(PORT))"
	@echo "make monitor      Seriellen Monitor öffnen (115200 Baud)"
	@echo "make sim BANKS='1 2'  fehlende Filialen simulieren"
	@echo "make test         Unit-Tests der Firmware-Logik (nativ)"

setup: venv tb-start tb-setup secrets native

venv:
	test -d .venv || python3 -m venv .venv
	.venv/bin/pip install -q -r requirements.txt
	test -f .env || (cp .env.example .env && echo ">>> .env angelegt: TB_ADMIN_PASSWORD eintragen, dann 'make setup' erneut" && exit 1)

tb-start:
	@if ! docker volume inspect iot-bank_postgres-data >/dev/null 2>&1; then \
	  echo "Erstinstallation der ThingsBoard-Datenbank ..."; \
	  $(COMPOSE) run --rm -e INSTALL_TB=true thingsboard-ce; fi
	$(COMPOSE) up -d
	@echo "Warte auf http://localhost:8080 ..."; \
	for i in $$(seq 1 90); do curl -sf -o /dev/null http://localhost:8080/login && break; sleep 2; done; \
	echo "ThingsBoard läuft: http://localhost:8080"

tb-stopp:
	$(COMPOSE) stop

tb-setup:
	cd tools && ../$(PY) tb_setup.py

secrets:
	cd tools && ../$(PY) secrets_aus_env.py --host

native:
	$(MAKE) -C native

kompilieren:
	arduino-cli compile --profile ks5009 $(FW)

flashen:
	@test -n "$(PORT)" || (echo "Kein /dev/cu.usbserial-* gefunden. Haus per USB anschließen oder PORT=... angeben" && exit 1)
	arduino-cli compile --profile ks5009 $(FW)
	arduino-cli upload --profile ks5009 -p $(PORT) $(FW)

monitor:
	arduino-cli monitor -p $(PORT) -c baudrate=115200

sim: native
	$(PY) sim/simulator.py $(BANKS)

test: native
	$(PY) -m pytest tests -q
