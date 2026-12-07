"""Simula o ESP32 sem Wokwi: envia leituras, consulta comandos e reage à bomba.
Uso: python tools/simulador.py [URL] [CHAVE]   (padrão: http://localhost:5000, agroclima-dev-key)
"""
import json, random, sys, time, urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5000").rstrip("/")
KEY = sys.argv[2] if len(sys.argv) > 2 else "agroclima-dev-key"


def chamar(metodo, rota, corpo=None):
    req = urllib.request.Request(BASE + rota, method=metodo, headers={"Content-Type": "application/json", "X-API-Key": KEY},
                                 data=json.dumps(corpo).encode() if corpo is not None else None)
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read())


solo, bomba, intervalo, t0 = 60.0, False, 5, 0.0
print("Simulando ESP32 (Ctrl+C para parar)")
while True:
    cmd = chamar("GET", "/api/comandos/pendente")
    intervalo = cmd.get("intervalo_s", 5)
    if cmd["comando"]:
        bomba = cmd["comando"] == "ligar"
        print("comando recebido ->", cmd["comando"])
    if time.time() - t0 >= intervalo:
        t0 = time.time()
        solo = max(0.0, min(100.0, solo + (4.0 if bomba else -1.5) + random.uniform(-0.3, 0.3)))
        leitura = {"temperatura": round(random.uniform(22, 31), 1), "umidade_ar": round(random.uniform(55, 80), 1),
                   "umidade_solo": round(solo, 1), "luminosidade": round(random.uniform(40, 90), 1), "rele": bomba}
        print("leitura ->", chamar("POST", "/api/leituras", leitura), leitura)
    time.sleep(1)
