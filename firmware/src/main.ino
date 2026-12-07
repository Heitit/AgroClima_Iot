// AgroClima IoT - firmware ESP32 (Wokwi). Entrega 2.
// Lê DHT22, umidade do solo e LDR; envia por HTTP POST (JSON); consulta comando pendente
// e aciona o relé da bomba. Bibliotecas: DHT sensor library, ArduinoJson (libraries.txt).
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <DHT.h>

// ---- CONFIGURE ----
const char* WIFI_SSID = "Wokwi-GUEST";
const char* WIFI_PASS = "";
// URL pública do servidor (ex.: túnel ngrok https://xxxx.ngrok-free.app). O Wokwi não enxerga "localhost".
const String BASE_URL = "https://SEU-TUNEL.ngrok-free.app";
const char* API_KEY = "agroclima-dev-key";  // mesma chave do dispositivo no servidor
// -------------------

#define PIN_DHT 15
#define PIN_SOLO 34   // simulado por potenciômetro (0 = seco, 4095 = encharcado)
#define PIN_LDR 35    // módulo LDR (saída analógica)
#define PIN_RELE 26
const bool RELE_ATIVO_ALTO = true;
const unsigned long INTERVALO_COMANDO_MS = 3000;

DHT dht(PIN_DHT, DHT22);
unsigned long intervaloLeituraMs = 10000;  // atualizado pelo servidor (intervalo_s)
unsigned long tLeitura = 0, tComando = 0;
bool releLigado = false;

void aplicarRele(bool ligar) {
  releLigado = ligar;
  digitalWrite(PIN_RELE, (ligar == RELE_ATIVO_ALTO) ? HIGH : LOW);
  Serial.printf("Bomba %s\n", ligar ? "LIGADA" : "desligada");
}

int requisicao(const char* metodo, const String& rota, const String& corpo, String& resposta) {
  WiFiClientSecure seguro;
  WiFiClient simples;
  HTTPClient http;
  String url = BASE_URL + rota;
  if (url.startsWith("https")) { seguro.setInsecure(); http.begin(seguro, url); }  // projeto acadêmico: sem validar certificado
  else { http.begin(simples, url); }
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-API-Key", API_KEY);
  http.setTimeout(8000);
  int codigo = (strcmp(metodo, "GET") == 0) ? http.GET() : http.POST(corpo);
  resposta = codigo > 0 ? http.getString() : "";
  http.end();
  return codigo;
}

void conectarWifi() {
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Conectando ao Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) { delay(300); Serial.print("."); }
  Serial.println(" ok");
}

void enviarLeitura() {
  float t = dht.readTemperature();
  float u = dht.readHumidity();
  if (isnan(t) || isnan(u)) { Serial.println("Falha no DHT22"); return; }
  float solo = analogRead(PIN_SOLO) * 100.0 / 4095.0;  // sensor real capacitivo: calibrar/inverter
  float luz = analogRead(PIN_LDR) * 100.0 / 4095.0;     // se o módulo for invertido, usar 100 - luz

  JsonDocument doc;
  doc["temperatura"] = t;
  doc["umidade_ar"] = u;
  doc["umidade_solo"] = solo;
  doc["luminosidade"] = luz;
  doc["rele"] = releLigado;
  String corpo, resp;
  serializeJson(doc, corpo);
  int codigo = requisicao("POST", "/api/leituras", corpo, resp);
  Serial.printf("POST /api/leituras -> %d | %s\n", codigo, corpo.c_str());
}

void consultarComando() {
  String resp;
  int codigo = requisicao("GET", "/api/comandos/pendente", "", resp);
  if (codigo != 200) { Serial.printf("GET comando -> %d\n", codigo); return; }
  JsonDocument doc;
  if (deserializeJson(doc, resp)) return;
  int intervalo = doc["intervalo_s"] | 10;
  intervaloLeituraMs = (unsigned long)intervalo * 1000UL;
  const char* cmd = doc["comando"] | "";
  if (strcmp(cmd, "ligar") == 0) aplicarRele(true);
  else if (strcmp(cmd, "desligar") == 0) aplicarRele(false);
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_RELE, OUTPUT);
  aplicarRele(false);
  dht.begin();
  conectarWifi();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) conectarWifi();
  unsigned long agora = millis();
  if (agora - tComando >= INTERVALO_COMANDO_MS) { tComando = agora; consultarComando(); }
  if (agora - tLeitura >= intervaloLeituraMs) { tLeitura = agora; enviarLeitura(); }
}
