# Baut die Firmware-Logik (BankCore) als native Bibliothek für Tests und Simulator.
CXX ?= clang++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -Werror -fPIC
SRC = ../firmware/bank/src/core/BankCore.cpp bank_c_api.cpp
OUT = build/libbankcore.dylib

$(OUT): $(SRC) ../firmware/bank/src/core/BankCore.h
	mkdir -p build
	$(CXX) $(CXXFLAGS) -shared -o $@ $(SRC)

clean:
	rm -rf build
.PHONY: clean
