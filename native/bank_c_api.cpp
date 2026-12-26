// C-Schnittstelle zu BankCore für Python (ctypes): Unit-Tests und Simulator
// nutzen damit exakt dieselbe Logik wie die Firmware.
#include "../firmware/bank/src/core/BankCore.h"

using namespace bank;

extern "C" {
BankCore* bc_neu(uint8_t nr) { return new BankCore(nr); }
BankCore* bc_neu_konfig(uint8_t nr, uint32_t aufwaermMs, uint32_t gasFreiMs, uint32_t pirSperreMs) {
  Konfig k;
  k.aufwaermMs = aufwaermMs;
  k.gasFreiMs = gasFreiMs;
  k.pirSperreMs = pirSperreMs;
  k.pirAufwaermMs = aufwaermMs;  // Tests: gleiche Aufwärmzeit wie Gas
  return new BankCore(nr, k);
}
void bc_frei(BankCore* b) { delete b; }
void bc_set_filiale(BankCore* b, uint8_t n, const Filiale* f) { b->setFiliale(n, *f); }
void bc_set_online(BankCore* b, uint8_t n, bool on) { b->setOnline(n, on); }
void bc_set_alle_hoechste(BankCore* b, bool on) { b->setAlleHoechste(on); }
void bc_set_freigabe(BankCore* b, bool on) { b->setFreigabe(on); }
void bc_set_geld(BankCore* b, uint8_t g) { b->setGeld(g); }
void bc_schritt(BankCore* b, const Eingaben* e) { b->schritt(*e); }
void bc_ausgaben(BankCore* b, Ausgaben* a) { *a = b->aus(); }
void bc_eigene(BankCore* b, Filiale* f) { *f = b->eigene(); }
bool bc_geaendert(BankCore* b) { return b->geaendertAbholen(); }
const char* bc_ereignis(BankCore* b) { return b->ereignisAbholen(); }
void bc_sichern(BankCore* b, Persist* p) { *p = b->sichern(); }
bool bc_laden(BankCore* b, const Persist* p) { return b->laden(*p); }
size_t bc_groessen(int welche) {
  switch (welche) {
    case 0: return sizeof(Filiale);
    case 1: return sizeof(Eingaben);
    case 2: return sizeof(Ausgaben);
    default: return sizeof(Persist);
  }
}
}
