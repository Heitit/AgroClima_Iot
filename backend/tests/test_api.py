import os
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["DEVICE_API_KEY"] = "chave-teste"
import pytest
from app import app, db, seed

KEY = {"X-API-Key": "chave-teste"}
LEIT = {"temperatura": 25, "umidade_ar": 60, "umidade_solo": 50, "luminosidade": 70, "rele": False}


@pytest.fixture
def c():
    app.config["TESTING"] = True
    with app.app_context():
        db.drop_all(); db.create_all(); seed()
    cli = app.test_client()
    assert cli.post("/api/login", json={"email": "admin@agroclima.local", "senha": "admin12345"}).status_code == 200
    return cli


def test_exige_login_e_chave(c):
    anon = app.test_client()
    assert anon.get("/api/estado").status_code == 401
    assert anon.post("/api/leituras", json=LEIT).status_code == 401
    assert anon.post("/api/leituras", json=LEIT, headers={"X-API-Key": "errada"}).status_code == 401


def test_login_invalido():
    assert app.test_client().post("/api/login", json={"email": "x@x", "senha": "y"}).status_code == 401


def test_leitura_persistida_e_validada(c):
    assert c.post("/api/leituras", json=LEIT, headers=KEY).status_code == 201
    assert c.get("/api/leituras/ultima").json["umidade_solo"] == 50
    assert c.post("/api/leituras", json={**LEIT, "umidade_solo": 150}, headers=KEY).status_code == 400
    assert len(c.get("/api/leituras?periodo=hoje").json) == 1


def test_comando_manual_offline_e_online(c):
    assert c.post("/api/comandos", json={"estado": "ligar"}).status_code == 503  # nunca falou
    c.post("/api/leituras", json=LEIT, headers=KEY)
    assert c.post("/api/comandos", json={"estado": "ligar"}).status_code == 201
    r = c.get("/api/comandos/pendente", headers=KEY).json
    assert r["comando"] == "ligar"
    assert c.get("/api/comandos/pendente", headers=KEY).json["comando"] is None  # entregue uma vez
    assert c.get("/api/acionamentos").json[0]["origem"] == "manual"


def test_automacao_com_histerese(c):
    c.put("/api/config", json={"limiar_umidade_solo": 30, "histerese": 15, "modo_automatico": True})
    c.post("/api/leituras", json={**LEIT, "umidade_solo": 20}, headers=KEY)
    assert c.get("/api/comandos/pendente", headers=KEY).json["comando"] == "ligar"
    c.post("/api/leituras", json={**LEIT, "umidade_solo": 35}, headers=KEY)  # ainda na histerese
    assert c.get("/api/comandos/pendente", headers=KEY).json["comando"] is None
    c.post("/api/leituras", json={**LEIT, "umidade_solo": 46}, headers=KEY)
    assert c.get("/api/comandos/pendente", headers=KEY).json["comando"] == "desligar"
    origens = {a["origem"] for a in c.get("/api/acionamentos").json}
    assert origens == {"automatica"}


def test_automacao_desligada_nao_comanda(c):
    c.post("/api/leituras", json={**LEIT, "umidade_solo": 5}, headers=KEY)
    assert c.get("/api/comandos/pendente", headers=KEY).json["comando"] is None


def test_alertas_e_config(c):
    c.post("/api/leituras", json={**LEIT, "temperatura": 40, "umidade_solo": 10}, headers=KEY)
    msgs = " ".join(a["mensagem"] for a in c.get("/api/estado").json["alertas"])
    assert "Temperatura" in msgs and "Solo seco" in msgs
    assert c.put("/api/config", json={"limiar_umidade_solo": 120}).status_code == 400


def test_admin_cria_usuario_e_produtor_nao_administra(c):
    assert c.post("/api/usuarios", json={"nome": "Ana", "email": "ana@x.com", "senha": "senha1234"}).status_code == 201
    prod = app.test_client()
    prod.post("/api/login", json={"email": "ana@x.com", "senha": "senha1234"})
    assert prod.get("/api/estado").status_code == 200
    assert prod.get("/api/usuarios").status_code == 403
